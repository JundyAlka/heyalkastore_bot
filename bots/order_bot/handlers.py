"""
Order Bot Handlers — Customer-facing Telegram bot.
Designed to match DigitalCore screenshots with Indonesian default and English support.
"""
import asyncio
import logging
import html
import re
from typing import Optional
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, ChatMemberUpdated, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command, CommandStart
from aiogram.filters.chat_member_updated import ChatMemberUpdatedFilter, IS_ADMIN
from aiogram.enums import ParseMode
from core.channel_gate import (
    DEFAULT_CHANNEL_TITLE,
    build_admin_deep_link,
    build_force_join_prompt,
    check_channel_membership,
    clear_verification_cache,
    ensure_channel_invite_link,
    get_bot_username,
    get_channel_gate_config,
    get_promo_cta_flags,
    invalidate_user_verification,
    mark_user_verified_in_db,
    peek_pending_start_payload,
    pop_pending_start_payload,
    save_pending_start_payload,
)

from core.database import Database
from core.engine import OrderEngine
from core.orchestrator import Orchestrator
from core.models import OrderStatus, Customer, Order, Product
from bots.order_bot.keyboards import (
    main_menu_keyboard, products_keyboard,
    product_detail_keyboard, payment_keyboard,
    order_history_keyboard, single_order_keyboard,
    language_selection_keyboard, reseller_api_keyboard,
    balance_keyboard, payment_methods_keyboard,
    payment_confirm_keyboard, support_keyboard,
    notifications_keyboard, notification_guide_keyboard, topup_nominal_keyboard,
    topup_methods_keyboard, canva_promo_claim_keyboard, capcut_promo_claim_keyboard,
)
from bots.common.formatters import (
    format_welcome_message, format_product_detail, format_product_button,
    format_order_history_header, format_order_item_card,
    format_order_detail_view, format_admin_order_notification,
    format_payment_selection_message, format_payment_details_instruction,
)
from core.payment import inject_dynamic_qris_amount, get_qris_qr_image_url, usd_to_idr
from core.currency import get_usd_to_idr_rate
from bots.common.i18n import t
from config.settings import ADMIN_USER_ID, get_wib_now

logger = logging.getLogger("dropship.order_bot")

router = Router()

db: Database = None
engine: OrderEngine = None
orchestrator: Orchestrator = None
stock_bot: Bot = None

# Track active sessions: {user_id: product_id / dict}
user_custom_qty_sessions: dict[int, int] = {}
user_topup_sessions: dict[int, dict] = {}
user_active_order_pages: dict[int, list[int]] = {}


def setup(database: Database, order_engine: OrderEngine,
          orch: Orchestrator, s_bot: Bot = None):
    """Inject dependencies."""
    global db, engine, orchestrator, stock_bot
    db = database
    engine = order_engine
    orchestrator = orch
    stock_bot = s_bot


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_USER_ID


_LANG_CACHE: dict[int, str] = {}


async def get_lang(user_id: int) -> str:
    """Helper to get user's active language with in-memory caching."""
    if user_id in _LANG_CACHE:
        return _LANG_CACHE[user_id]
    if db:
        lang = await db.get_customer_language(user_id)
        _LANG_CACHE[user_id] = lang
        return lang
    return "en"


_NOTIFIED_PENDING_ORDERS: set[int] = set()


async def notify_admin_pending_order(
    order,
    product=None,
    user_info=None,
    bot_fallback: Optional[Bot] = None,
    payment_method: Optional[str] = None
):
    """
    Kirim notifikasi ringkas ke bot admin Telegram saat ada order baru
    yang dibuat dan berstatus Menunggu Bayar (Pending Payment).
    """
    if not order or not getattr(order, "id", None):
        return
    if order.id in _NOTIFIED_PENDING_ORDERS:
        return
    _NOTIFIED_PENDING_ORDERS.add(order.id)

    if not ADMIN_USER_ID:
        return

    try:
        usd_rate = await get_usd_to_idr_rate(db) if db else 16300
        price_idr = int(round(order.our_price * usd_rate))
        if order.notes and "topup_idr:" in order.notes:
            try:
                price_idr = int(order.notes.split("topup_idr:")[1].split(":")[0].split("|")[0])
            except Exception:
                pass
        price_idr_formatted = f"Rp {price_idr:,}".replace(",", ".")
        now_str = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")

        u_name = getattr(user_info, "username", "") or order.customer_username or ""
        u_id = getattr(user_info, "id", None) or order.customer_id or 0
        u_fullname = getattr(user_info, "full_name", "") or getattr(user_info, "first_name", "") or ""

        if u_name:
            buyer_str = f"@{u_name} (<code>ID:{u_id}</code>)"
        elif u_fullname:
            buyer_str = f"{html.escape(u_fullname)} (<code>ID:{u_id}</code>)"
        else:
            buyer_str = f"<code>ID:{u_id}</code>"

        if getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0:
            order_label = f"#TOPUP-{order.id:06d}"
            prod_name = f"💳 Top-Up Saldo Dompet ({price_idr_formatted})"
        else:
            order_label = f"#ORD-{order.id:06d}"
            prod_name = product.display_name() if (product and hasattr(product, "display_name")) else (product.name if product else f"Produk #{order.product_id}")

        qty = getattr(order, "quantity", 1) or 1
        qty_str = f" ×{qty}" if qty > 1 else ""

        method_str = payment_method or getattr(order, "payment_method", "") or "Belum Pilih"
        method_display = {
            "qris": "QRIS (Barcode)",
            "dana": "E-Wallet DANA",
            "bank": "Transfer Bank",
            "balance": "Saldo Akun",
            "manual": "Menunggu Dipilih",
        }.get(method_str.lower(), method_str.upper())

        text = (
            f"🟡 <b>ADA PESANAN BARU (MENUNGGU BAYAR)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>ID:</b> <code>{order_label}</code>\n"
            f"👤 <b>Pembeli:</b> {buyer_str}\n"
            f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>{qty_str}\n"
            f"💰 <b>Total Tagihan:</b> <code>{price_idr_formatted}</code> (<code>${order.our_price:.2f} USD</code>)\n"
            f"💳 <b>Metode:</b> <code>{html.escape(method_display)}</code>\n"
            f"🕒 <b>Waktu:</b> {now_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⏳ <i>Status: Pelanggan telah checkout & belum melakukan pembayaran.</i>"
        )

        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        buttons = [
            [
                InlineKeyboardButton(text="⏳ Antrian Pesanan", callback_data="adm:orders_pending"),
                InlineKeyboardButton(text="📊 Web Dashboard", url="http://101.32.245.240/"),
            ]
        ]
        reply_markup = InlineKeyboardMarkup(inline_keyboard=buttons)

        # Kirim HANYA via stock_bot (Bot Utama @heyalk_bot), jangan pernah kirim notif admin ke Bot Store
        if stock_bot:
            try:
                await stock_bot.send_message(
                    ADMIN_USER_ID,
                    text,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                )
                logger.info(f"Notif pending order {order_label} berhasil dikirim ke admin via Bot Utama")
            except Exception as e:
                logger.warning(f"Gagal kirim notif pending order via Bot Utama: {e}")
    except Exception as err:
        logger.error(f"Error pada notify_admin_pending_order: {err}", exc_info=True)

async def notify_admin_promo_claim(
    promo_name: str,
    user_id: int,
    username: str = "",
    first_name: str = "",
    bot_main: Optional[Bot] = None,
    bot_stock: Optional[Bot] = None,
):
    """
    Kirim notifikasi instan ke Bot Utama (@heyalkstore_bot) dan Bot Admin (@HeyalkDropshipStock_bot)
    ketika ada member baru/user yang mengklaim promo (Canva Pro / CapCut Pro).
    """
    if not ADMIN_USER_ID:
        return

    try:
        now_str = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")
        u_name = f"@{username}" if username else "<i>(Tidak ada @username)</i>"
        name_display = html.escape(first_name or "Member")

        text = (
            f"🎁 <b>MEMBER BARU KLAIM PROMO!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Member:</b> <a href=\"tg://user?id={user_id}\">{name_display}</a> (<code>ID:{user_id}</code>)\n"
            f"📱 <b>Username:</b> {u_name}\n"
            f"🎯 <b>Promo:</b> <b>{html.escape(promo_name)}</b>\n"
            f"🕒 <b>Waktu:</b> {now_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📈 <i>Lead Magnet Berhasil! Calon pembeli baru telah aktif dan otomatis tercatat di sistem interaksi toko.</i>"
        )

        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        buttons = [
            [
                InlineKeyboardButton(text="💬 Chat Member", url=f"tg://user?id={user_id}"),
                InlineKeyboardButton(text="📊 Web Interaksi Live", url="http://101.32.245.240/"),
            ]
        ]
        reply_markup = InlineKeyboardMarkup(inline_keyboard=buttons)

        # Kirim HANYA ke Bot Utama (stock_bot @heyalk_bot) milik ADMIN_USER_ID — jangan kirim ke Bot Store!
        if bot_stock:
            try:
                await bot_stock.send_message(
                    ADMIN_USER_ID,
                    text,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                )
                logger.info(f"Notif klaim promo {promo_name} terkirim via Bot Utama ke admin {ADMIN_USER_ID}")
            except Exception as e:
                logger.warning(f"Gagal kirim notif klaim promo via Bot Utama: {e}")
    except Exception as err:
        logger.error(f"Error pada notify_admin_promo_claim: {err}", exc_info=True)


async def notify_admin_new_channel_member(
    user,
    chat,
    bot_stock: Optional[Bot] = None,
):
    """Kirim notifikasi instan ke Bot Utama (stock_bot) saat ada member baru bergabung ke Channel Toko."""
    if not ADMIN_USER_ID or not bot_stock or not user:
        return
    try:
        uid = getattr(user, "id", None)
        if not uid:
            return
        username = getattr(user, "username", "") or ""
        first_name = getattr(user, "first_name", "") or "Member"
        now_str = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")
        u_name = f"@{username}" if username else "<i>(Tidak ada @username)</i>"
        name_display = html.escape(first_name)
        chat_title = html.escape(getattr(chat, "title", "") or "Channel Toko")

        text = (
            f"👋 <b>MEMBER BARU GABUNG CHANNEL!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Member:</b> <a href=\"tg://user?id={uid}\">{name_display}</a> (<code>ID:{uid}</code>)\n"
            f"📱 <b>Username:</b> {u_name}\n"
            f"📢 <b>Channel:</b> {chat_title}\n"
            f"🕒 <b>Waktu:</b> {now_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✨ <i>Calon pembeli baru telah bergabung ke channel.</i>"
        )

        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        reply_markup = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="💬 Chat Member", url=f"tg://user?id={uid}"),
        ]])

        await bot_stock.send_message(
            ADMIN_USER_ID,
            text,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML,
        )
        logger.info(f"Notif member baru gabung channel ({uid}) terkirim via Bot Utama ke admin {ADMIN_USER_ID}")
    except Exception as err:
        logger.warning(f"Gagal kirim notif member baru gabung channel: {err}")


@router.callback_query.outer_middleware()
async def fast_callback_ack_middleware(handler, event: CallbackQuery, data):
    """
    Instantly acknowledge callback query to Telegram server within 10ms.
    Eliminates the "updating" lag header and loading spinner on Telegram mobile/desktop.
    """
    # Do not auto-ack callbacks that deliver custom alert text modals
    if not (
        event.data
        and (
            event.data.startswith("topup:")
            or event.data.startswith("set_lang:")
            or event.data.startswith("fjoin:")
        )
    ):
        try:
            await event.answer()
        except Exception:
            pass
    return await handler(event, data)


_PAYMENT_SAFE_CALLBACK_PREFIXES = (
    "fjoin:",
    "set_lang:",
    "menu:lang",
    "midtrans_check:",
    "tripay_check:",
    "dana_check:",
    "paid:",
    "order_cancel:",
    "cancel:",
    "noop",
)


@router.message.outer_middleware()
async def force_join_message_middleware(handler, event: Message, data):
    """Enforce mandatory Channel Stok & Promo Informasi membership on private messages."""
    if not db or not event.from_user or not event.chat or event.chat.type != "private":
        return await handler(event, data)

    uid = event.from_user.id
    if is_admin(uid):
        return await handler(event, data)

    text_val = (event.text or "").strip()
    if text_val.startswith("/start"):
        parts = text_val.split(maxsplit=1)
        if len(parts) > 1 and parts[1].strip():
            save_pending_start_payload(uid, parts[1].strip())
        # Ensure new arrivals are tracked in CRM even before finishing channel verification
        try:
            lang_now = await get_lang(uid)
            await db.upsert_customer(Customer(
                id=uid,
                username=event.from_user.username or "",
                first_name=event.from_user.first_name or "",
                lang=lang_now,
            ))
        except Exception:
            pass

    # Always verify live channel membership when user (new or returning) clicks /start or /menu
    force_live_check = text_val.startswith("/start") or text_val.startswith("/menu")
    allowed, _, cfg = await check_channel_membership(
        uid,
        db,
        order_bot=event.bot,
        stock_bot=stock_bot,
        bypass_cache=force_live_check,
        admin_user_id=ADMIN_USER_ID,
    )
    if allowed:
        return await handler(event, data)

    try:
        from core.interaction_tracker import tracker
        asyncio.create_task(tracker.record(
            user_id=uid,
            username=event.from_user.username or "",
            first_name=event.from_user.first_name or "",
            event_type="callback",
            raw="fjoin:gate",
        ))
    except Exception:
        pass

    lang = await get_lang(uid)
    payload = peek_pending_start_payload(uid)
    first_name = event.from_user.first_name or event.from_user.full_name or "Sobat"
    promo_flags = await get_promo_cta_flags(db)
    gate_text, gate_kb = build_force_join_prompt(
        cfg, first_name=first_name, lang=lang, payload=payload, promo_flags=promo_flags
    )
    await event.answer(gate_text, reply_markup=gate_kb, parse_mode=ParseMode.HTML)
    return None


@router.callback_query.outer_middleware()
async def force_join_callback_middleware(handler, event: CallbackQuery, data):
    """Enforce mandatory Channel Stok & Promo Informasi membership on returning users' callbacks."""
    if not db or not event.from_user:
        return await handler(event, data)
    if event.message and event.message.chat and event.message.chat.type != "private":
        return await handler(event, data)

    uid = event.from_user.id
    if is_admin(uid):
        return await handler(event, data)

    cb_data = (event.data or "").strip()
    if cb_data.startswith(_PAYMENT_SAFE_CALLBACK_PREFIXES):
        return await handler(event, data)

    allowed, _, cfg = await check_channel_membership(
        uid,
        db,
        order_bot=event.bot,
        stock_bot=stock_bot,
        bypass_cache=False,
        admin_user_id=ADMIN_USER_ID,
    )
    if allowed:
        return await handler(event, data)

    try:
        from core.interaction_tracker import tracker
        asyncio.create_task(tracker.record(
            user_id=uid,
            username=event.from_user.username or "",
            first_name=event.from_user.first_name or "",
            event_type="callback",
            raw="fjoin:gate",
        ))
    except Exception:
        pass

    lang = await get_lang(uid)
    payload = peek_pending_start_payload(uid)
    first_name = event.from_user.first_name or event.from_user.full_name or "Sobat"
    promo_flags = await get_promo_cta_flags(db)
    gate_text, gate_kb = build_force_join_prompt(
        cfg, first_name=first_name, lang=lang, payload=payload, promo_flags=promo_flags
    )
    try:
        await event.answer("🔒 Silakan gabung ke Channel Store terlebih dahulu!", show_alert=False)
    except Exception:
        pass
    if event.message:
        await event.message.answer(gate_text, reply_markup=gate_kb, parse_mode=ParseMode.HTML)
    return None


async def get_user_balance(user_id: int) -> float:
    """Helper to get user's current wallet balance."""
    if db:
        return await db.get_customer_balance(user_id)
    return 0.0


async def get_user_main_menu_keyboard(user_id: int, lang: str = "en", balance: float = 0.0, usd_rate: float = 16300.0) -> InlineKeyboardMarkup:
    """Get main menu keyboard customized with Canva & CapCut Pro claim status for user."""
    try:
        canva_cfg = await db.get_canva_promo_settings()
        has_claimed = await db.has_user_claimed_promo(user_id, "canva_pro")
        has_ignored = await db.has_user_ignored_promo(user_id, "canva_pro")
        canva_enabled = canva_cfg.get("enabled", "1") == "1"
        hide_after = canva_cfg.get("hide_after_claim", "0") == "1"
        btn_text = canva_cfg.get("btn_text", "")

        capcut_cfg = await db.get_capcut_promo_settings()
        has_claimed_cc = await db.has_user_claimed_promo(user_id, "capcut_pro")
        has_ignored_cc = await db.has_user_ignored_promo(user_id, "capcut_pro")
        capcut_enabled = capcut_cfg.get("enabled", "1") == "1"
        hide_after_cc = capcut_cfg.get("hide_after_claim", "0") == "1"
        btn_text_cc = capcut_cfg.get("btn_text", "")

        return main_menu_keyboard(
            lang=lang,
            balance=balance,
            usd_rate=usd_rate,
            has_claimed_canva=has_claimed,
            canva_enabled=canva_enabled,
            hide_after_claim=hide_after,
            custom_btn_text=btn_text,
            has_ignored_canva=has_ignored,
            has_claimed_capcut=has_claimed_cc,
            capcut_enabled=capcut_enabled,
            hide_after_claim_capcut=hide_after_cc,
            custom_btn_text_capcut=btn_text_cc,
            has_ignored_capcut=has_ignored_cc,
        )
    except Exception as e:
        logger.warning(f"Error building user main menu keyboard: {e}")
        return main_menu_keyboard(lang=lang, balance=balance, usd_rate=usd_rate)


def format_new_member_welcome_message(name: str = "", username: str = "", lang: str = "en") -> str:
    """Special welcoming banner message for new members before claiming free Canva Pro."""
    if lang == "en":
        return (
            f"👋 <b>WELCOME NEW MEMBER!</b> 🎉\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Hello <b>{html.escape(name)}</b>! Welcome to <b>HeyAlk Store</b>. ✨\n\n"
            f"🎁 <b>SPECIAL NEW MEMBER WELCOME GIFT:</b>\n"
            f"As a warm greeting, you are eligible to claim <b>Free Canva Pro (Official Team Access)</b>! 🚀\n\n"
            f"<blockquote>🎨 <b>Canva Pro Features:</b>\n"
            f"• 100M+ Pro photos, videos, and graphics\n"
            f"• Instant background remover &amp; magic resize\n"
            f"• High quality export without watermarks</blockquote>\n\n"
            f"👇 <i>Click the button below to claim your free Canva Pro access right away!</i>"
        )
    return (
        f"👋 <b>SELAMAT DATANG MEMBER BARU!</b> 🎉\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Halo <b>{html.escape(name)}</b>! Senang sekali kamu bergabung di <b>HeyAlk Store</b>. ✨\n\n"
        f"🎁 <b>BONUS SPESIAL KHUSUS MEMBER BARU:</b>\n"
        f"Sebagai hadiah sambutan hangat, kamu berhak mendapatkan akses <b>Canva Pro (Tim Resmi) 100% GRATIS</b>! 🚀\n\n"
        f"<blockquote>🎨 <b>Fitur Canva Pro yang Kamu Dapatkan:</b>\n"
        f"• 100+ Juta foto, video, audio &amp; elemen Pro tanpa batas\n"
        f"• Hapus background foto otomatis (Background Remover)\n"
        f"• Magic Resizer &amp; download PNG transparan kualitas HD\n"
        f"• Ribuan template premium resmi tanpa watermark</blockquote>\n\n"
        f"👇 <i>Silakan klik tombol di bawah untuk mengklaim jatah Canva Pro kamu sekarang juga:</i>"
    )


async def render_canva_claim_view(user_id: int, user_first_name: str, lang: str = "en", username: str = "", bot: Optional[Bot] = None) -> tuple[str, InlineKeyboardMarkup]:
    """Build text and keyboard for Canva Pro claim view."""
    cfg = await db.get_canva_promo_settings()
    is_enabled = cfg.get("enabled", "1") == "1"
    invite_url = cfg.get("link", "").strip()
    custom_guide = cfg.get("guide", "").strip()

    has_claimed = await db.has_user_claimed_promo(user_id, "canva_pro")

    if not is_enabled:
        text = (
            "⚠️ <b>CANVA PRO PROMO HAS ENDED</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "We are sorry, the free Canva Pro promo is currently deactivated by admin.\n\n"
            "Please check our other premium digital products in the catalog!"
        ) if lang == "en" else (
            "⚠️ <b>PROMO CANVA PRO SEDANG BERAKHIR</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Mohon maaf, jatah promosi Canva Pro gratis untuk saat ini sedang dinonaktifkan oleh admin.\n\n"
            "Silakan cek produk premium kami lainnya di katalog!"
        )
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        b_cat = "🛍️ Open Catalog" if lang == "en" else "🛍️ Buka Katalog"
        b_main = "↩️ Main Menu" if lang == "en" else "↩️ Menu Utama"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=b_cat, callback_data="menu:browse", style="primary")],
            [InlineKeyboardButton(text=b_main, callback_data="menu:main", style="success")],
        ])
        return text, kb

    if not has_claimed:
        # User is claiming now!
        await db.claim_promo(user_id, "canva_pro", extra_info="claimed_via_bot")
        logger.info(f"User {user_id} ({user_first_name}) successfully claimed Canva Pro promo!")

        if not username:
            try:
                cust = await db.get_customer(user_id)
                if cust and cust.username:
                    username = cust.username
            except Exception:
                pass

        # 1. Catat ke sistem interaksi pembeli
        from core.interaction_tracker import tracker
        asyncio.create_task(tracker.record(
            user_id=user_id,
            username=username or "",
            first_name=user_first_name or "",
            event_type="callback",
            raw="promo:claim_canva",
        ))

        # 2. Notif instan ke bot utama admin
        asyncio.create_task(notify_admin_promo_claim(
            promo_name="Canva Pro Tim (Gratis)",
            user_id=user_id,
            username=username or "",
            first_name=user_first_name or "",
            bot_main=bot,
            bot_stock=stock_bot,
        ))

        # 3. Notif live social-proof ke Channel Stok & Promo Informasi
        from core.channel_gate import broadcast_promo_claim_to_channel
        asyncio.create_task(broadcast_promo_claim_to_channel(
            db,
            promo_name="Canva Pro Gratis",
            user_id=user_id,
            first_name=user_first_name or "",
            username=username or "",
            promo_slug="canva",
            order_bot=bot,
            stock_bot=stock_bot,
        ))

        if lang == "en":
            default_guide = (
                "📋 <b>HOW TO ACTIVATE (FAST &amp; EASY):</b>\n"
                "1️⃣ Click the <b>🔗 Open Canva Pro Invite Link</b> button below\n"
                "2️⃣ Log in to your Canva account (existing or new account)\n"
                "3️⃣ Click <b>Join Team</b>\n"
                "4️⃣ Done! Enjoy all <b>Official Canva Pro</b> features watermark-free!"
            )
            guide_section = custom_guide if custom_guide else default_guide

            text = (
                "🎉 <b>CONGRATULATIONS! CANVA PRO CLAIMED</b> 🎉\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Hello <b>{html.escape(user_first_name)}</b>, your <b>Free Canva Pro Team Access</b> is now active! 🚀\n\n"
                "<blockquote>✨ <b>Canva Pro Benefits:</b>\n"
                "• 🎨 100M+ Pro photos, videos, elements &amp; graphics\n"
                "• 🪄 Magic Resizer (resize designs in 1-click)\n"
                "• ✂️ Instant Background Remover\n"
                "• 💾 Highest quality export &amp; transparent background\n"
                "• 💎 Unlimited access to thousands of premium templates</blockquote>\n\n"
                f"{guide_section}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🔗 <b>Your Team Invitation Link:</b>\n"
                f"👉 <code>{invite_url}</code>\n\n"
                "⚠️ <i>Note: 1x claim limit per Telegram account. Save the link above to log in on other devices.</i>\n\n"
                "💡 <i>Don't miss our other premium apps (ChatGPT Plus, Claude Pro, YouTube Premium) in the catalog!</i>"
            )
        else:
            default_guide = (
                "📋 <b>CARA AKTIVASI (MUDAH &amp; CEPAT):</b>\n"
                "1️⃣ Klik tombol <b>🔗 Buka Link Invite Canva Pro</b> di bawah\n"
                "2️⃣ Login ke akun Canva Anda (bisa email akun lama / baru)\n"
                "3️⃣ Klik <b>Gabung Tim</b> (Join Team)\n"
                "4️⃣ Selesai! Nikmati seluruh fitur <b>Canva Pro Resmi</b> tanpa watermark!"
            )
            guide_section = custom_guide if custom_guide else default_guide

            text = (
                "🎉 <b>SELAMAT! KLAIM CANVA PRO BERHASIL</b> 🎉\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Halo <b>{html.escape(user_first_name)}</b>, jatah akses <b>Canva Pro Tim Gratis</b> Anda telah aktif! 🚀\n\n"
                "<blockquote>✨ <b>Benefit Canva Pro yang Anda Dapatkan:</b>\n"
                "• 🎨 100+ Juta foto, video, elemen & grafis Pro\n"
                "• 🪄 Magic Resizer (ubah ukuran desain 1-klik)\n"
                "• ✂️ Penghapus latar belakang (Background Remover) instan\n"
                "• 💾 Ekspor kualitas tertinggi & background transparan\n"
                "• 💎 Akses ribuan template premium tanpa batas</blockquote>\n\n"
                f"{guide_section}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🔗 <b>Tautan Undangan Tim Anda:</b>\n"
                f"👉 <code>{invite_url}</code>\n\n"
                "⚠️ <i>Catatan: Kuota 1x klaim berlaku per akun Telegram. Simpan tautan di atas jika ingin login di perangkat lain.</i>\n\n"
                "💡 <i>Jangan lewatkan juga aplikasi premium lainnya (ChatGPT Plus, Claude Pro, YouTube Premium) di katalog kami!</i>"
            )
        kb = canva_promo_claim_keyboard(invite_url, already_claimed=False, lang=lang)
        return text, kb
    else:
        # User has already claimed before
        claim = await db.get_user_promo_claim(user_id, "canva_pro")
        claimed_date = claim.get("claimed_at", "") if claim else ""
        if claimed_date and len(claimed_date) >= 16:
            date_display = claimed_date[:16].replace("T", " ")
        else:
            date_display = claimed_date or ("Earlier" if lang == "en" else "Sebelumnya")

        if lang == "en":
            text = (
                "✅ <b>STATUS: CANVA PRO ALREADY CLAIMED</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Hello <b>{html.escape(user_first_name)}</b>! You have already claimed your free Canva Pro bonus on <b>{date_display}</b>.\n\n"
                "<blockquote>⚠️ <b>Terms:</b>\n"
                "Each Telegram account is entitled to <b>1x free access</b> so all members get a quota.</blockquote>\n\n"
                "🔗 <b>Your Canva Pro Team Link (If not joined yet):</b>\n"
                f"👉 <code>{invite_url}</code>\n\n"
                "<i>(Click the button below to open Canva and enter your team)</i>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "🛍️ <i>Need other digital tools &amp; premium accounts with instant delivery? Check our catalog:</i>"
            )
        else:
            text = (
                "✅ <b>STATUS: CANVA PRO TELAH DIKLAIM</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Halo <b>{html.escape(user_first_name)}</b>! Anda sudah pernah mengklaim bonus Canva Pro gratis pada tanggal <b>{date_display}</b>.\n\n"
                "<blockquote>⚠️ <b>Ketentuan:</b>\n"
                "Setiap akun Telegram hanya berhak mengklaim <b>1x akses gratis</b> agar seluruh member kebagian kuota.</blockquote>\n\n"
                "🔗 <b>Tautan Tim Canva Pro Anda (Jika Belum Sempat Gabung):</b>\n"
                f"👉 <code>{invite_url}</code>\n\n"
                "<i>(Klik tombol di bawah untuk langsung membuka Canva dan masuk ke tim Anda)</i>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "🛍️ <i>Butuh tools digital & akun premium lainnya dengan pengiriman instan? Yuk lihat katalog kami:</i>"
            )
        kb = canva_promo_claim_keyboard(invite_url, already_claimed=True, lang=lang)
        return text, kb


async def render_capcut_claim_view(user_id: int, user_first_name: str, lang: str = "en", username: str = "", bot: Optional[Bot] = None) -> tuple[str, InlineKeyboardMarkup]:
    """Build text and keyboard for Slot-2 Promo (CapCut Pro or Custom Promo) claim view."""
    cfg = await db.get_capcut_promo_settings()
    is_enabled = cfg.get("enabled", "1") == "1"
    promo_title = (cfg.get("title") or "CapCut Pro").strip() or "CapCut Pro"
    promo_title_esc = html.escape(promo_title)
    promo_subtitle = (cfg.get("subtitle") or "Akses Editing Pro Gratis").strip()
    raw_creds = cfg.get("credentials", "").strip() or cfg.get("link", "").strip()
    if not raw_creds:
        raw_creds = "tidyfalconma41@capcutz.id|masuk123"
    custom_action_url = (cfg.get("action_url") or "").strip()
    if raw_creds.startswith("http") and (not custom_action_url or custom_action_url == "https://www.capcut.com/"):
        target_action_url = raw_creds
    else:
        target_action_url = custom_action_url or "https://www.capcut.com/"
    custom_guide = cfg.get("guide", "").strip()

    has_claimed = await db.has_user_claimed_promo(user_id, "capcut_pro")

    if not is_enabled:
        text = (
            f"⚠️ <b>{promo_title_esc.upper()} PROMO HAS ENDED</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"We are sorry, the free {promo_title_esc} promo is currently deactivated by admin.\n\n"
            "Please check our other premium digital products in the catalog!"
        ) if lang == "en" else (
            f"⚠️ <b>PROMO {promo_title_esc.upper()} SEDANG BERAKHIR</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"Mohon maaf, jatah promosi {promo_title_esc} gratis untuk saat ini sedang dinonaktifkan oleh admin.\n\n"
            "Silakan cek produk premium kami lainnya di katalog!"
        )
        b_cat = "🛍️ Open Catalog" if lang == "en" else "🛍️ Buka Katalog"
        b_main = "↩️ Main Menu" if lang == "en" else "↩️ Menu Utama"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=b_cat, callback_data="menu:browse", style="primary")],
            [InlineKeyboardButton(text=b_main, callback_data="menu:main", style="success")],
        ])
        return text, kb

    # Format credentials or invite link display
    if raw_creds.startswith("http://") or raw_creds.startswith("https://"):
        creds_title = f"🔗 <b>{promo_title_esc.upper()} ACCESS LINK:</b>" if lang == "en" else f"🔗 <b>TAUTAN AKSES {promo_title_esc.upper()}:</b>"
        creds_display = f"{creds_title}\n👉 <a href=\"{html.escape(raw_creds)}\">{html.escape(raw_creds)}</a>"
    elif "|" in raw_creds:
        c_parts = raw_creds.split("|", 1)
        email = c_parts[0].strip()
        pwd = c_parts[1].strip()
        creds_title = f"🔑 <b>{promo_title_esc.upper()} LOGIN DETAILS:</b>" if lang == "en" else f"🔑 <b>DETAIL AKUN {promo_title_esc.upper()}:</b>"
        tap_copy = "<i>(tap to copy)</i>" if lang == "en" else "<i>(tap untuk salin)</i>"
        creds_display = (
            f"{creds_title}\n"
            f"📧 <b>Email:</b> <code>{html.escape(email)}</code> {tap_copy}\n"
            f"🔒 <b>Password:</b> <code>{html.escape(pwd)}</code> {tap_copy}"
        )
    elif ":" in raw_creds:
        c_parts = raw_creds.split(":", 1)
        email = c_parts[0].strip()
        pwd = c_parts[1].strip()
        creds_title = f"🔑 <b>{promo_title_esc.upper()} LOGIN DETAILS:</b>" if lang == "en" else f"🔑 <b>DETAIL AKUN {promo_title_esc.upper()}:</b>"
        tap_copy = "<i>(tap to copy)</i>" if lang == "en" else "<i>(tap untuk salin)</i>"
        creds_display = (
            f"{creds_title}\n"
            f"📧 <b>Email:</b> <code>{html.escape(email)}</code> {tap_copy}\n"
            f"🔒 <b>Password:</b> <code>{html.escape(pwd)}</code> {tap_copy}"
        )
    else:
        creds_title = f"🔑 <b>{promo_title_esc.upper()} CREDENTIALS:</b>" if lang == "en" else f"🔑 <b>KREDENSIAL {promo_title_esc.upper()}:</b>"
        creds_display = (
            f"{creds_title}\n"
            f"👉 <code>{html.escape(raw_creds)}</code>"
        )

    if not has_claimed:
        await db.claim_promo(user_id, "capcut_pro", extra_info="claimed_via_bot")
        logger.info(f"User {user_id} ({user_first_name}) successfully claimed {promo_title} promo!")

        if not username:
            try:
                cust = await db.get_customer(user_id)
                if cust and cust.username:
                    username = cust.username
            except Exception:
                pass

        from core.interaction_tracker import tracker
        asyncio.create_task(tracker.record(
            user_id=user_id,
            username=username or "",
            first_name=user_first_name or "",
            event_type="callback",
            raw="promo:claim_capcut",
        ))

        asyncio.create_task(notify_admin_promo_claim(
            promo_name=f"{promo_title} (Gratis)",
            user_id=user_id,
            username=username or "",
            first_name=user_first_name or "",
            bot_main=bot,
            bot_stock=stock_bot,
        ))

        from core.channel_gate import broadcast_promo_claim_to_channel
        asyncio.create_task(broadcast_promo_claim_to_channel(
            db,
            promo_name=f"{promo_title} Gratis",
            user_id=user_id,
            first_name=user_first_name or "",
            username=username or "",
            promo_slug="capcut",
            order_bot=bot,
            stock_bot=stock_bot,
        ))

        is_capcut_default = "capcut" in promo_title.lower()
        if lang == "en":
            if custom_guide:
                guide_section = safe_telegram_html(custom_guide)
            elif is_capcut_default:
                guide_section = (
                    "📋 <b>HOW TO LOGIN IN CAPCUT APP:</b>\n"
                    "1️⃣ Open <b>CapCut</b> app on mobile (Android/iOS) or PC / Web\n"
                    "2️⃣ Select <b>Sign In</b> with <b>Email</b>\n"
                    "3️⃣ Enter the Email &amp; Password shown above\n"
                    "4️⃣ Done! Enjoy <b>CapCut Pro</b> (4K 60FPS export, no watermark &amp; all Pro effects unlocked)!"
                )
            else:
                guide_section = (
                    f"📋 <b>HOW TO USE {promo_title_esc.upper()}:</b>\n"
                    f"1️⃣ Copy the credentials / tap the access button below.\n"
                    f"2️⃣ Follow the activation steps inside the app/browser.\n"
                    f"3️⃣ Enjoy your free <b>{promo_title_esc}</b> bonus!"
                )

            benefit_block = (
                "<blockquote>✨ <b>CapCut Pro Features &amp; Benefits:</b>\n"
                "• 🎬 Export 4K 60FPS videos without time limits\n"
                "• ✂️ Remove Watermark &amp; CapCut ending automatically\n"
                "• 🪄 All Pro Effects, Filters &amp; Transitions unlocked 100%\n"
                "• 🧠 Smart AI Features (Auto-Captions, Script to Video, Background Remover)\n"
                "• 🎵 Millions of copyright-free sound effects &amp; commercial music</blockquote>\n\n"
            ) if is_capcut_default else (
                f"<blockquote>✨ <b>{promo_title_esc}</b> — {html.escape(promo_subtitle)}</blockquote>\n\n"
            )

            text = (
                f"🎉 <b>CONGRATULATIONS! {promo_title_esc.upper()} CLAIMED</b> 🎉\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Hello <b>{html.escape(user_first_name)}</b>, your free <b>{promo_title_esc}</b> access is now active!\n\n"
                f"{benefit_block}"
                f"{creds_display}\n\n"
                f"{guide_section}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "⚠️ <i>Note: 1x claim limit per Telegram account. This is a shared promo bonus, please do not change any password.</i>\n\n"
                "💡 <i>Our store also provides Canva Pro, Netflix, YouTube Premium &amp; ChatGPT Plus at the best prices!</i>"
            )
        else:
            if custom_guide:
                guide_section = safe_telegram_html(custom_guide)
            elif is_capcut_default:
                guide_section = (
                    "📋 <b>CARA LOGIN DI APLIKASI CAPCUT:</b>\n"
                    "1️⃣ Buka aplikasi <b>CapCut</b> di HP (Android/iOS) atau PC / Web\n"
                    "2️⃣ Pilih menu <b>Masuk / Sign In</b> dengan <b>Email</b>\n"
                    "3️⃣ Masukkan Email &amp; Password yang tertera di atas\n"
                    "4️⃣ Selesai! Nikmati status <b>CapCut Pro</b> (Export 4K 60FPS, no watermark &amp; semua efek Pro terbuka)!"
                )
            else:
                guide_section = (
                    f"📋 <b>CARA AKTIVASI {promo_title_esc.upper()}:</b>\n"
                    f"1️⃣ Salin kredensial atau klik tombol akses di bawah.\n"
                    f"2️⃣ Login / ikuti instruksi di aplikasi atau web terkait.\n"
                    f"3️⃣ Selesai! Selamat menikmati bonus gratis <b>{promo_title_esc}</b>!"
                )

            benefit_block = (
                "<blockquote>✨ <b>Fitur &amp; Benefit CapCut Pro:</b>\n"
                "• 🎬 Ekspor Video 4K 60FPS tanpa batasan waktu\n"
                "• ✂️ Hilangkan Watermark &amp; Ending CapCut otomatis\n"
                "• 🪄 Semua Efek, Filter &amp; Transisi Pro terbuka 100%\n"
                "• 🧠 Fitur AI Cerdas (Auto-Captions, Script to Video, Background Remover)\n"
                "• 🎵 Jutaan Sound Effect &amp; Musik Komersial Bebas Copyright</blockquote>\n\n"
            ) if is_capcut_default else (
                f"<blockquote>✨ <b>{promo_title_esc}</b> — {html.escape(promo_subtitle)}</blockquote>\n\n"
            )

            text = (
                f"🎉 <b>SELAMAT! KLAIM {promo_title_esc.upper()} BERHASIL</b> 🎉\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Halo <b>{html.escape(user_first_name)}</b>, jatah akses <b>{promo_title_esc} Gratis</b> Anda telah aktif!\n\n"
                f"{benefit_block}"
                f"{creds_display}\n\n"
                f"{guide_section}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "⚠️ <i>Catatan: Kuota 1x klaim per akun Telegram. Mohon tidak mengubah password agar tetap dapat digunakan.</i>\n\n"
                "💡 <i>Toko kami juga menyediakan langganan Canva Pro, Netflix, YouTube Premium &amp; ChatGPT Plus dengan harga termurah!</i>"
            )
        kb = capcut_promo_claim_keyboard(target_action_url, already_claimed=False, lang=lang, promo_title=promo_title)
        return text, kb
    else:
        claim = await db.get_user_promo_claim(user_id, "capcut_pro")
        claimed_date = claim.get("claimed_at", "") if claim else ""
        if claimed_date and len(claimed_date) >= 16:
            date_display = claimed_date[:16].replace("T", " ")
        else:
            date_display = claimed_date or ("Earlier" if lang == "en" else "Sebelumnya")

        if lang == "en":
            text = (
                f"✅ <b>STATUS: {promo_title_esc.upper()} ALREADY CLAIMED</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Hello <b>{html.escape(user_first_name)}</b>! You have already claimed your free {promo_title_esc} bonus on <b>{date_display}</b>.\n\n"
                "<blockquote>⚠️ <b>Terms:</b>\n"
                "Each Telegram account is entitled to <b>1x free access</b> so all members get promo quota.</blockquote>\n\n"
                f"{creds_display}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "🛍️ <i>Need other digital tools &amp; premium accounts with instant delivery? Check our catalog:</i>"
            )
        else:
            text = (
                f"✅ <b>STATUS: {promo_title_esc.upper()} TELAH DIKLAIM</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"Halo <b>{html.escape(user_first_name)}</b>! Anda sudah pernah mengklaim bonus {promo_title_esc} gratis pada tanggal <b>{date_display}</b>.\n\n"
                "<blockquote>⚠️ <b>Ketentuan:</b>\n"
                "Setiap akun Telegram hanya berhak mengklaim <b>1x akses gratis</b> agar seluruh member kebagian kuota promo.</blockquote>\n\n"
                f"{creds_display}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "🛍️ <i>Butuh tools digital &amp; akun premium lainnya dengan pengiriman instan? Yuk lihat katalog kami:</i>"
            )
        kb = capcut_promo_claim_keyboard(target_action_url, already_claimed=True, lang=lang, promo_title=promo_title)
        return text, kb


@router.message(Command("testgate"))
async def cmd_test_gate(message: Message):
    """Admin-only command to preview the live Force-Join Gate message on Bot Store."""
    if not is_admin(message.from_user.id):
        return
    cfg = await get_channel_gate_config(db)
    promo_flags = await get_promo_cta_flags(db)
    lang = await get_lang(message.from_user.id)
    first_name = message.from_user.first_name or "Sobat"
    gate_text, gate_kb = build_force_join_prompt(
        cfg, first_name=first_name, lang=lang, payload="", promo_flags=promo_flags
    )
    await message.answer(gate_text, reply_markup=gate_kb, parse_mode=ParseMode.HTML)


# ── Command Handlers ───────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(message: Message):
    """Welcome message matching Screenshot 2 with deep link support."""
    # Guard: if this event arrives on the admin bot instance (@heyalk_bot / stock_bot),
    # forward it directly to the admin start handler so the admin control panel is shown!
    if stock_bot and message.bot and message.bot.id == stock_bot.id:
        logger.info(f"cmd_start received on admin stock_bot id={message.bot.id}; delegating to admin control panel.")
        from bots.stock_bot.handlers import cmd_start as admin_cmd_start
        return await admin_cmd_start(message)

    user_topup_sessions.pop(message.from_user.id, None)
    user_custom_qty_sessions.pop(message.from_user.id, None)
    lang = await get_lang(message.from_user.id)
    await db.upsert_customer(Customer(
        id=message.from_user.id,
        username=message.from_user.username or "",
        first_name=message.from_user.first_name or "",
        lang=lang,
    ))

    # Check deep link parameter e.g. /start prod_123 or /start canva
    parts = message.text.split()
    if len(parts) > 1:
        param = parts[1].strip()
        # Direct deep link for Canva Pro claim campaign
        if param.lower() in ("canva", "claim_canva", "promo", "canva_free", "canvapro"):
            first_name = message.from_user.first_name or message.from_user.full_name or "Sobat"
            text, kb = await render_canva_claim_view(
                message.from_user.id, first_name, lang,
                username=message.from_user.username or "", bot=message.bot
            )
            await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return

        # Direct deep link for CapCut Pro claim campaign
        if param.lower() in ("capcut", "claim_capcut", "capcut_free", "capcutpro"):
            first_name = message.from_user.first_name or message.from_user.full_name or "Sobat"
            text, kb = await render_capcut_claim_view(
                message.from_user.id, first_name, lang,
                username=message.from_user.username or "", bot=message.bot
            )
            await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return

        # Direct deep link for Favorite / Best-Selling products
        if param.lower() in ("favorites", "favorit", "fav", "terlaris"):
            class _FakeCb:
                def __init__(self, msg, user, bot_inst):
                    self.message = msg
                    self.from_user = user
                    self.bot = bot_inst
                async def answer(self, *args, **kwargs):
                    return None
            await cb_favorites(_FakeCb(message, message.from_user, message.bot))
            return

        if param.startswith("prod_"):
            try:
                p_id = int(param.replace("prod_", ""))
                prod = await db.get_product(p_id)
                if prod:
                    from core.currency import get_usd_to_idr_rate
                    usd_rate = await get_usd_to_idr_rate(db)
                    await message.answer(
                        format_product_detail(prod, lang, usd_rate=usd_rate),
                        reply_markup=product_detail_keyboard(prod, lang, usd_rate=usd_rate),
                        parse_mode=ParseMode.HTML,
                    )
                    return
            except Exception as e:
                logger.warning(f"Error handling deep link: {e}")

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(message.from_user.id)
    first_name = message.from_user.first_name or message.from_user.full_name or "Sobat"
    username = f"@{message.from_user.username}" if message.from_user.username else first_name

    canva_cfg = await db.get_canva_promo_settings()
    canva_enabled = canva_cfg.get("enabled", "1") == "1"
    has_claimed = await db.has_user_claimed_promo(message.from_user.id, "canva_pro")
    has_ignored = await db.has_user_ignored_promo(message.from_user.id, "canva_pro")

    # If promo active and user hasn't claimed and hasn't ignored: show special new member greeting
    if canva_enabled and not has_claimed and not has_ignored:
        welcome_text = format_new_member_welcome_message(first_name, username, lang=lang)
    else:
        welcome_text = format_welcome_message(lang, name=first_name, username=username)

    main_kb = await get_user_main_menu_keyboard(message.from_user.id, lang, balance, usd_rate=usd_rate)
    await message.answer(
        welcome_text,
        reply_markup=main_kb,
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("admin"))
async def cmd_order_bot_admin(message: Message):
    if not is_admin(message.from_user.id):
        return
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🤖 Buka Admin Bot (@heyalk_bot)", url="https://t.me/heyalk_bot")],
        [InlineKeyboardButton(text="🌐 Buka Web Dashboard", url="https://heyalk-bot.101.32.245.240.nip.io")],
    ])
    await message.answer(
        "👑 <b>PANEL ADMIN HEYALK STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Untuk mengatur katalog, stok, harga, deskripsi produk, ikon menu, dan verifikasi order secara langsung lewat Telegram, silakan gunakan Admin Bot kami di @heyalk_bot atau Web Dashboard:",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("store", "toko", "produk", "products"))
async def cmd_store(message: Message):
    """View products catalog matching Screenshot 3."""
    user_topup_sessions.pop(message.from_user.id, None)
    user_custom_qty_sessions.pop(message.from_user.id, None)
    lang = await get_lang(message.from_user.id)
    products = await db.get_all_products()

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    if not products:
        bal = await get_user_balance(message.from_user.id)
        await message.answer(
            t("empty_orders", lang),
            reply_markup=await get_user_main_menu_keyboard(message.from_user.id, lang, bal, usd_rate=usd_rate),
            parse_mode=ParseMode.HTML,
        )
        return

    from core.bot_panels import get_panel_desc
    custom_desc = get_panel_desc("store", lang=lang)
    store_title = custom_desc or t("store_header", lang)

    await message.answer(
        store_title,
        reply_markup=products_keyboard(products, lang=lang, usd_rate=usd_rate),
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("orders", "pesanan"))
async def cmd_orders(message: Message):
    """View customer order history matching Screenshot 5."""
    user_topup_sessions.pop(message.from_user.id, None)
    user_custom_qty_sessions.pop(message.from_user.id, None)
    lang = await get_lang(message.from_user.id)
    orders = await db.get_customer_orders(message.from_user.id, limit=50)

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    if not orders:
        bal = await get_user_balance(message.from_user.id)
        await message.answer(
            t("empty_orders", lang),
            reply_markup=await get_user_main_menu_keyboard(message.from_user.id, lang, bal, usd_rate=usd_rate),
            parse_mode=ParseMode.HTML,
        )
        return

    # Render page 0 (up to 5 items)
    page_orders = orders[:5]
    user_active_order_pages[message.from_user.id] = [o.id for o in page_orders]
    lines = [format_order_history_header(len(orders), lang), ""]
    for idx, o in enumerate(page_orders, start=1):
        prod = await db.get_product(o.product_id)
        prod_name = prod.display_name() if prod else f"Product #{o.product_id}"
        lines.append(format_order_item_card(idx, o, prod_name, lang, usd_rate=usd_rate))
        lines.append("")

    await message.answer(
        "\n".join(lines).strip(),
        reply_markup=order_history_keyboard(orders, page=0, total_orders=len(orders), lang=lang),
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("balance", "saldo"))
async def cmd_balance(message: Message):
    """View customer wallet & balance."""
    user_topup_sessions.pop(message.from_user.id, None)
    user_custom_qty_sessions.pop(message.from_user.id, None)
    lang = await get_lang(message.from_user.id)
    customer = await db.get_customer(message.from_user.id)
    balance = customer.balance if customer else 0.0

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    import math
    bal_idr = int(math.ceil(balance * usd_rate / 1000.0) * 1000) if balance > 0 else 0
    idr_str = f"Rp {bal_idr:,}".replace(",", ".")
    bal_display = f"{idr_str} (${balance:.2f} USD)" if balance > 0 else "Rp 0"

    text = (
        "💳 <b>DOMPET & SALDO HEYALK STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>ID Pelanggan:</b> <code>{message.from_user.id}</code>\n"
        f"👤 <b>Nama:</b> {html.escape(message.from_user.first_name or 'Pelanggan')}\n"
        f"💰 <b>Saldo Aktif:</b> <b>{bal_display}</b>\n"
        f"📦 <b>Total Transaksi:</b> {customer.total_orders if customer else 0} pesanan\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "<blockquote>💡 <b>Keuntungan Menggunakan Saldo:</b>\n"
        "• Pembelian langsung 1-klik tanpa perlu transfer manual\n"
        "• Pengiriman akun & lisensi instan dalam 1 detik\n"
        "• Bebas biaya admin transfer bank</blockquote>\n\n"
        "Untuk top-up saldo via QRIS, DANA, atau Bank, klik tombol di bawah:"
    )

    await message.answer(
        text,
        reply_markup=balance_keyboard(lang, admin_username=admin_u, balance=balance),
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("bantuan", "support", "help"))
async def cmd_support(message: Message):
    """Support & help contact."""
    user_topup_sessions.pop(message.from_user.id, None)
    user_custom_qty_sessions.pop(message.from_user.id, None)
    lang = await get_lang(message.from_user.id)
    await message.answer(
        t("support_info", lang),
        reply_markup=support_keyboard(lang),
        parse_mode=ParseMode.HTML,
    )


# ── Callback: Main Navigation ──────────────────────────────

@router.callback_query(F.data == "menu:main")
@router.callback_query(F.data == "menu:home")
async def cb_main_menu(callback: CallbackQuery):
    await callback.answer()
    user_topup_sessions.pop(callback.from_user.id, None)
    user_custom_qty_sessions.pop(callback.from_user.id, None)
    lang = await get_lang(callback.from_user.id)
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    username = f"@{callback.from_user.username}" if callback.from_user.username else first_name
    main_kb = await get_user_main_menu_keyboard(callback.from_user.id, lang, balance, usd_rate=usd_rate)
    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            format_welcome_message(lang, name=first_name, username=username),
            reply_markup=main_kb,
            parse_mode=ParseMode.HTML,
        )
    else:
        await callback.message.edit_text(
            format_welcome_message(lang, name=first_name, username=username),
            reply_markup=main_kb,
            parse_mode=ParseMode.HTML,
        )


@router.callback_query(F.data == "promo:claim_canva")
async def cb_claim_canva(callback: CallbackQuery):
    """Handle user clicking claim Canva Pro button."""
    await callback.answer()
    lang = await get_lang(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    text, kb = await render_canva_claim_view(callback.from_user.id, first_name, lang, username=callback.from_user.username or "", bot=callback.bot)
    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    else:
        try:
            await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "promo:ignore_canva")
async def cb_ignore_canva(callback: CallbackQuery):
    """Handle user clicking 'Abaikan' on Canva Pro promo."""
    await db.ignore_promo(callback.from_user.id, "canva_pro")
    lang = await get_lang(callback.from_user.id)
    toast_msg = "✅ Promo hidden. Returning to Main Menu." if lang == "en" else "✅ Promo diabaikan. Kembali ke Menu Utama."
    await callback.answer(toast_msg, show_alert=False)

    balance = await get_user_balance(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    username = f"@{callback.from_user.username}" if callback.from_user.username else first_name
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    main_kb = await get_user_main_menu_keyboard(callback.from_user.id, lang, balance, usd_rate=usd_rate)
    welcome_text = format_welcome_message(lang, name=first_name, username=username)

    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)
    else:
        try:
            await callback.message.edit_text(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)


@router.message(Command("canva", "klaim", "claim"))
async def cmd_claim_canva_command(message: Message):
    """Direct command /canva or /klaim to open claim screen."""
    await db.unignore_promo(message.from_user.id, "canva_pro")
    lang = await get_lang(message.from_user.id)
    first_name = message.from_user.first_name or message.from_user.full_name or "Sobat"
    text, kb = await render_canva_claim_view(message.from_user.id, first_name, lang, username=message.from_user.username or "", bot=message.bot)
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.message(Command("set_canva"))
async def cmd_set_canva_url(message: Message):
    """Admin command to quickly change the Canva invite URL."""
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        cfg = await db.get_canva_promo_settings()
        cur_link = cfg.get("link", "-")
        await message.answer(
            f"ℹ️ <b>Format Perintah Ganti Link Canva Pro:</b>\n"
            f"<code>/set_canva &lt;URL_INVITE_CANVA&gt;</code>\n\n"
            f"Link Aktif Saat Ini:\n<code>{cur_link}</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    new_url = parts[1].strip()
    await db.set_canva_promo_settings(link=new_url)
    await message.answer(
        f"✅ <b>Link Invite Canva Pro Berhasil Diperbarui!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <b>Link Baru:</b> <code>{new_url}</code>\n\n"
        f"Semua member yang klaim sekarang akan mendapatkan link ini.",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("canva_stats"))
async def cmd_canva_stats(message: Message):
    """Admin command to view Canva Pro claim statistics."""
    if not is_admin(message.from_user.id):
        return
    stats = await db.get_promo_stats("canva_pro")
    cfg = await db.get_canva_promo_settings()
    cur_link = cfg.get("link", "-")
    is_enabled = cfg.get("enabled", "1") == "1"
    hide_after = cfg.get("hide_after_claim", "0") == "1"

    recent_lines = []
    for r in stats.get("recent_claims", []):
        name = r.get("first_name") or r.get("username") or str(r.get("user_id"))
        dt = (r.get("claimed_at") or "")[:16].replace("T", " ")
        recent_lines.append(f"• <code>{r.get('user_id')}</code> ({html.escape(name)}) — <i>{dt}</i>")
    recent_txt = "\n".join(recent_lines) if recent_lines else "<i>Belum ada klaim</i>"

    await message.answer(
        f"📊 <b>STATISTIK PROMO CANVA PRO GRATIS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 <b>Status:</b> {'🟢 Aktif' if is_enabled else '🔴 Nonaktif'}\n"
        f"👁️ <b>Menu Setelah Klaim:</b> {'Sembunyikan' if hide_after else 'Tampilkan Centang'}\n"
        f"👥 <b>Total Member Klaim:</b> <b>{stats.get('total_claims', 0)} orang</b>\n"
        f"🔗 <b>Link Invite Aktif:</b>\n<code>{cur_link}</code>\n\n"
        f"🕒 <b>15 Klaim Terakhir:</b>\n{recent_txt}",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("reset_canva"))
async def cmd_reset_canva_user(message: Message):
    """Admin command to reset a user's Canva claim."""
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await message.answer(
            "ℹ️ <b>Format Reset Klaim User:</b>\n"
            "<code>/reset_canva &lt;USER_ID_TELEGRAM&gt;</code>\n"
            "Contoh: <code>/reset_canva 123456789</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    target_id = int(parts[1].strip())
    ok = await db.reset_promo_claim(target_id, "canva_pro")
    if ok:
        await message.answer(f"✅ Status klaim Canva Pro untuk User ID <code>{target_id}</code> berhasil di-reset. User kini dapat mengklaim kembali.", parse_mode=ParseMode.HTML)
    else:
        await message.answer(f"ℹ️ User ID <code>{target_id}</code> belum pernah mengklaim atau data tidak ditemukan.", parse_mode=ParseMode.HTML)


# ── CapCut Pro Promo Handlers ──────────────────────────────

@router.callback_query(F.data == "promo:claim_capcut")
async def cb_claim_capcut(callback: CallbackQuery):
    """Handle user clicking claim CapCut Pro button."""
    await callback.answer()
    lang = await get_lang(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    text, kb = await render_capcut_claim_view(callback.from_user.id, first_name, lang, username=callback.from_user.username or "", bot=callback.bot)
    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    else:
        try:
            await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "promo:ignore_capcut")
async def cb_ignore_capcut(callback: CallbackQuery):
    """Handle user clicking 'Abaikan' on CapCut Pro promo."""
    await db.ignore_promo(callback.from_user.id, "capcut_pro")
    await callback.answer("✅ Promo diabaikan. Kembali ke Dashboard Utama.", show_alert=False)

    lang = await get_lang(callback.from_user.id)
    balance = await get_user_balance(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    username = f"@{callback.from_user.username}" if callback.from_user.username else first_name
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    main_kb = await get_user_main_menu_keyboard(callback.from_user.id, lang, balance, usd_rate=usd_rate)
    welcome_text = format_welcome_message(lang, name=first_name, username=username)

    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)
    else:
        try:
            await callback.message.edit_text(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)


@router.message(Command("capcut"))
async def cmd_claim_capcut_command(message: Message):
    """Direct command /capcut to open CapCut claim screen."""
    await db.unignore_promo(message.from_user.id, "capcut_pro")
    lang = await get_lang(message.from_user.id)
    first_name = message.from_user.first_name or message.from_user.full_name or "Sobat"
    text, kb = await render_capcut_claim_view(message.from_user.id, first_name, lang, username=message.from_user.username or "", bot=message.bot)
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.message(Command("set_capcut"))
async def cmd_set_capcut_url(message: Message):
    """Admin command to quickly change the CapCut login credentials or invite URL."""
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        cfg = await db.get_capcut_promo_settings()
        cur_creds = cfg.get("credentials") or cfg.get("link", "-")
        await message.answer(
            f"ℹ️ <b>Format Perintah Ganti Kredensial CapCut Pro:</b>\n"
            f"<code>/set_capcut email|password</code> atau URL\n\n"
            f"Contoh: <code>/set_capcut tidyfalconma41@capcutz.id|masuk123</code>\n\n"
            f"🔑 <b>Kredensial Aktif Saat Ini:</b>\n<code>{cur_creds}</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    new_creds = parts[1].strip()
    await db.set_capcut_promo_settings(credentials=new_creds, link=new_creds)
    await message.answer(
        f"✅ <b>Kredensial Akun CapCut Pro Berhasil Diperbarui!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔑 <b>Kredensial Baru:</b> <code>{new_creds}</code>\n\n"
        f"Semua member yang klaim sekarang akan mendapatkan data login ini.",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("toggle_capcut", "capcut_toggle"))
async def cmd_toggle_capcut(message: Message):
    """Admin command to quickly toggle CapCut promo on/off."""
    if not is_admin(message.from_user.id):
        return
    cfg = await db.get_capcut_promo_settings()
    current_state = cfg.get("enabled", "1") == "1"
    new_state = "0" if current_state else "1"
    await db.set_capcut_promo_settings(enabled=new_state)
    status_str = "🟢 <b>AKTIF</b> (Tampil di menu utama pembeli)" if new_state == "1" else "🔴 <b>NONAKTIF</b> (Disembunyikan dari menu)"
    await message.answer(
        f"🔄 <b>Status Promo CapCut Pro Berhasil Diubah!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 Status Sekarang: {status_str}\n\n"
        f"💡 <i>Ketik <code>/toggle_capcut</code> lagi untuk mengubah status kapan saja.</i>",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("toggle_canva", "canva_toggle"))
async def cmd_toggle_canva(message: Message):
    """Admin command to quickly toggle Canva promo on/off."""
    if not is_admin(message.from_user.id):
        return
    cfg = await db.get_canva_promo_settings()
    current_state = cfg.get("enabled", "1") == "1"
    new_state = "0" if current_state else "1"
    await db.set_canva_promo_settings(enabled=new_state)
    status_str = "🟢 <b>AKTIF</b> (Tampil di menu utama pembeli)" if new_state == "1" else "🔴 <b>NONAKTIF</b> (Disembunyikan dari menu)"
    await message.answer(
        f"🔄 <b>Status Promo Canva Pro Berhasil Diubah!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 Status Sekarang: {status_str}\n\n"
        f"💡 <i>Ketik <code>/toggle_canva</code> lagi untuk mengubah status kapan saja.</i>",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("capcut_stats"))
async def cmd_capcut_stats(message: Message):
    """Admin command to view CapCut Pro claim statistics."""
    if not is_admin(message.from_user.id):
        return
    stats = await db.get_promo_stats("capcut_pro")
    cfg = await db.get_capcut_promo_settings()
    cur_link = cfg.get("link", "-")
    is_enabled = cfg.get("enabled", "1") == "1"
    hide_after = cfg.get("hide_after_claim", "0") == "1"

    recent_lines = []
    for r in stats.get("recent_claims", []):
        name = r.get("first_name") or r.get("username") or str(r.get("user_id"))
        dt = (r.get("claimed_at") or "")[:16].replace("T", " ")
        recent_lines.append(f"• <code>{r.get('user_id')}</code> ({html.escape(name)}) — <i>{dt}</i>")
    recent_txt = "\n".join(recent_lines) if recent_lines else "<i>Belum ada klaim</i>"

    await message.answer(
        f"📊 <b>STATISTIK PROMO CAPCUT PRO GRATIS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 <b>Status:</b> {'🟢 Aktif' if is_enabled else '🔴 Nonaktif'}\n"
        f"👁️ <b>Menu Setelah Klaim:</b> {'Sembunyikan' if hide_after else 'Tampilkan Centang'}\n"
        f"👥 <b>Total Member Klaim:</b> <b>{stats.get('total_claims', 0)} orang</b>\n"
        f"🔗 <b>Link Invite Aktif:</b>\n<code>{cur_link}</code>\n\n"
        f"🕒 <b>15 Klaim Terakhir:</b>\n{recent_txt}",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("reset_capcut"))
async def cmd_reset_capcut_user(message: Message):
    """Admin command to reset a user's CapCut claim."""
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await message.answer(
            "ℹ️ <b>Format Reset Klaim User:</b>\n"
            "<code>/reset_capcut &lt;USER_ID_TELEGRAM&gt;</code>\n"
            "Contoh: <code>/reset_capcut 123456789</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    target_id = int(parts[1].strip())
    ok = await db.reset_promo_claim(target_id, "capcut_pro")
    if ok:
        await message.answer(f"✅ Status klaim CapCut Pro untuk User ID <code>{target_id}</code> berhasil di-reset. User kini dapat mengklaim kembali.", parse_mode=ParseMode.HTML)
    else:
        await message.answer(f"ℹ️ User ID <code>{target_id}</code> belum pernah mengklaim atau data tidak ditemukan.", parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "menu:favorites")
async def cb_favorites(callback: CallbackQuery):
    """Show Top 10 Favorite & Best-Seller Products ranked by real orders + product clicks/views."""
    await callback.answer()
    lang = await get_lang(callback.from_user.id)
    all_prods = await db.get_all_products(enabled_only=True)
    in_stock = [p for p in all_prods if p.stock > 0]

    # 1. Real order popularity from DB (orders.customer_id)
    sales_qty: dict[int, int] = {}
    sales_orders: dict[int, int] = {}
    try:
        if ADMIN_USER_ID:
            cur = await db.db.execute(
                "SELECT product_id, SUM(COALESCE(quantity, 1)) AS total_qty, COUNT(*) AS cnt "
                "FROM orders WHERE product_id > 0 AND status IN ('delivered', 'paid', 'processing') "
                "AND customer_id != ? GROUP BY product_id",
                (ADMIN_USER_ID,),
            )
        else:
            cur = await db.db.execute(
                "SELECT product_id, SUM(COALESCE(quantity, 1)) AS total_qty, COUNT(*) AS cnt "
                "FROM orders WHERE product_id > 0 AND status IN ('delivered', 'paid', 'processing') "
                "GROUP BY product_id"
            )
        for r in await cur.fetchall():
            pid = int(r["product_id"])
            sales_qty[pid] = int(r["total_qty"] or 0)
            sales_orders[pid] = int(r["cnt"] or 0)
    except Exception:
        pass

    # 2. Real product clicks / views from user_interactions
    click_counts: dict[int, int] = {}
    try:
        if ADMIN_USER_ID:
            cur_clicks = await db.db.execute(
                "SELECT CAST(target AS INTEGER) AS pid, COUNT(*) AS cnt "
                "FROM user_interactions "
                "WHERE action_key = 'prod' AND target GLOB '[0-9]*' "
                "AND COALESCE(is_admin, 0) = 0 AND user_id != ? "
                "GROUP BY pid",
                (ADMIN_USER_ID,),
            )
        else:
            cur_clicks = await db.db.execute(
                "SELECT CAST(target AS INTEGER) AS pid, COUNT(*) AS cnt "
                "FROM user_interactions "
                "WHERE action_key = 'prod' AND target GLOB '[0-9]*' "
                "AND COALESCE(is_admin, 0) = 0 "
                "GROUP BY pid"
            )
        for r in await cur_clicks.fetchall():
            pid = int(r["pid"])
            click_counts[pid] = int(r["cnt"] or 0)
    except Exception:
        pass

    ai_kw = ("gemini", "chatgpt", "gpt", "claude", "lovable", "grok", "cursor", "perplexity", "deepseek", "elevenlabs")
    pop_kw = ("canva", "capcut", "spotify", "netflix", "youtube", "notion", "adobe", "duolingo")

    def fav_score(p):
        n = (p.name or "").lower()
        c = (p.category or "").lower()
        qty_sold = sales_qty.get(p.id, 0)
        ord_cnt = sales_orders.get(p.id, 0)
        clicks = click_counts.get(p.id, 0)
        has_activity = 1 if (qty_sold > 0 or clicks > 0) else 0
        popularity = (qty_sold * 10.0) + (ord_cnt * 5.0) + float(clicks)
        tier = 100 if (any(k in n for k in ai_kw) or c == "ai tools") else (60 if any(k in n for k in pop_kw) else 10)
        return (-has_activity, -popularity, -tier, p.our_price)

    favs = sorted(in_stock, key=fav_score)[:10]

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    active_ranked_count = sum(1 for p in favs if sales_qty.get(p.id, 0) > 0 or click_counts.get(p.id, 0) > 0)
    if lang == "en":
        subtitle = (
            f"Top {len(favs)} most-purchased &amp; most-viewed products:"
            if active_ranked_count > 0
            else f"Top {len(favs)} featured products ready for instant 24/7 delivery:"
        )
        lines = [
            "⭐ <b>FAVORITE &amp; BEST-SELLING PRODUCTS</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"<i>{subtitle}</i>\n",
        ]
    else:
        subtitle = (
            f"Top {len(favs)} produk otomatis berdasarkan pembelian &amp; paling sering dilihat:"
            if active_ranked_count > 0
            else f"Top {len(favs)} pilihan unggulan saat ini (otomatis urut dari pembelian &amp; klik):"
        )
        lines = [
            "⭐ <b>PRODUK FAVORIT &amp; TERLARIS HEYALK STORE</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"<i>{subtitle}</i>\n",
        ]

    rows = []
    for p in favs:
        btn_lbl = format_product_button(p, lang=lang, usd_rate=usd_rate)
        rows.append([InlineKeyboardButton(text=btn_lbl, callback_data=f"prod:{p.id}:all", style="success" if p.stock > 0 else "danger")])

    rows.append([
        InlineKeyboardButton(text="🛍️ Semua Katalog" if lang == "id" else "🛍️ Full Catalog", callback_data="menu:browse", style="primary"),
        InlineKeyboardButton(text="🏠 Menu Utama" if lang == "id" else "🏠 Main Menu", callback_data="menu:main", style="success"),
    ])

    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    if getattr(callback.message, "photo", None):
        await callback.message.answer("\n".join(lines), reply_markup=kb, parse_mode=ParseMode.HTML)
    else:
        try:
            await callback.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer("\n".join(lines), reply_markup=kb, parse_mode=ParseMode.HTML)


async def _get_catalog_products_for_category(cat_key: str) -> list[Product]:
    """Filter enabled catalog products for the 6 top category buttons (preserving Page 1 items in filters)."""
    from core.database import is_api_token_product, is_vpn_product

    all_prods = await db.get_all_products()
    key = (cat_key or "all").lower()

    if key == "chatgpt":
        return [p for p in all_prods if "chatgpt" in (p.name or "").lower() or "gpt" in (p.name or "").lower()]
    if key == "gemini":
        return [p for p in all_prods if "gemini" in (p.name or "").lower() or "google ai pro" in (p.name or "").lower()]
    if key == "spotify":
        return [p for p in all_prods if "spotify" in (p.name or "").lower()]
    if key == "capcut":
        return [p for p in all_prods if "capcut" in (p.name or "").lower()]
    if key == "vpn":
        return [p for p in all_prods if is_vpn_product(p)]
    if key == "api":
        return [p for p in all_prods if is_api_token_product(p)]

    legacy_map = {
        "ai": "AI Tools",
        "stream": "Streaming",
        "prod": ["Productivity", "Design", "Education", "Premium Digital"],
    }
    if key in legacy_map:
        return await db.get_products_by_category(legacy_map[key])

    return all_prods


def _get_catalog_category_title(cat_key: str, lang: str) -> str:
    """Return localized HTML header title for a catalog category tab."""
    if lang == "en":
        titles = {
            "all": t("store_header", lang),
            "chatgpt": "🤖 <b>CHATGPT PLANS &amp; VARIANTS</b>",
            "gemini": "✨ <b>GEMINI PLANS &amp; VARIANTS</b>",
            "spotify": "🎵 <b>SPOTIFY PREMIUM PLANS</b>",
            "capcut": "🎬 <b>CAPCUT PRO PLANS</b>",
            "vpn": "🔐 <b>VPN &amp; ONLINE PRIVACY</b>",
            "api": "⚡ <b>API KEYS &amp; TOKEN PACKAGES</b>",
            "ai": "🤖 <b>AI ACCOUNTS &amp; ASSISTANT TOOLS</b>",
            "stream": "🔴 <b>STREAMING &amp; ENTERTAINMENT</b>",
            "prod": "📓 <b>PRODUCTIVITY &amp; OFFICE</b>",
        }
    else:
        titles = {
            "all": t("store_header", lang),
            "chatgpt": "🤖 <b>VARIASI AKUN &amp; PLAN CHATGPT</b>",
            "gemini": "✨ <b>VARIASI AKUN &amp; PLAN GEMINI</b>",
            "spotify": "🎵 <b>PAKET SPOTIFY PREMIUM</b>",
            "capcut": "🎬 <b>PAKET CAPCUT PRO</b>",
            "vpn": "🔐 <b>VPN &amp; KEAMANAN INTERNET</b>",
            "api": "⚡ <b>API CLAUDE &amp; TOKEN PACKAGES</b>",
            "ai": "🤖 <b>AKUN AI &amp; ASSISTANT TOOLS</b>",
            "stream": "🔴 <b>STREAMING &amp; HIBURAN</b>",
            "prod": "📓 <b>PRODUKTIVITAS &amp; KANTOR</b>",
        }
    return titles.get(cat_key, t("store_header", lang))


@router.callback_query(F.data == "menu:browse")
@router.callback_query(F.data.startswith("cat:"))
async def cb_browse(callback: CallbackQuery):
    """Show products catalog with the 6 top quick-filter category buttons."""
    await callback.answer()
    lang = await get_lang(callback.from_user.id)
    cat_key = callback.data.split(":")[1] if callback.data.startswith("cat:") else "all"

    products = await _get_catalog_products_for_category(cat_key)
    if not products:
        products = await db.get_all_products()
        cat_key = "all"

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    from core.bot_panels import get_panel_desc
    custom_store_desc = get_panel_desc("store", lang=lang)
    if cat_key == "all" and custom_store_desc:
        title = custom_store_desc
    else:
        title = _get_catalog_category_title(cat_key, lang)

    try:
        await callback.message.edit_text(
            title,
            reply_markup=products_keyboard(products, page=0, lang=lang, usd_rate=usd_rate, active_cat=cat_key),
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        logger.debug(f"Browse edit notice: {e}")


@router.callback_query(F.data.startswith("page:"))
async def cb_product_page(callback: CallbackQuery):
    """Catalog pagination (Next / Prev) with active category retention."""
    await callback.answer()
    lang = await get_lang(callback.from_user.id)
    parts = callback.data.split(":")
    if len(parts) >= 3:
        cat_key = parts[1]
        try:
            page = int(parts[2])
        except ValueError:
            page = 0
    else:
        cat_key = "all"
        try:
            page = int(parts[1])
        except (IndexError, ValueError):
            page = 0

    products = await _get_catalog_products_for_category(cat_key)
    if not products:
        return

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    import math
    per_page = 10
    total_pages = max(1, math.ceil(len(products) / per_page))
    page = max(0, min(page, total_pages - 1))

    header_text = _get_catalog_category_title(cat_key, lang)
    if total_pages > 1:
        page_badge = f"\n📖 <i>Halaman {page + 1} dari {total_pages}</i>" if lang == "id" else f"\n📖 <i>Page {page + 1} of {total_pages}</i>"
        header_text += page_badge

    try:
        await callback.message.edit_text(
            header_text,
            reply_markup=products_keyboard(products, page=page, per_page=per_page, lang=lang, usd_rate=usd_rate, active_cat=cat_key),
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        logger.debug(f"Catalog pagination edit notice: {e}")



@router.callback_query(F.data == "menu:orders")
async def cb_orders(callback: CallbackQuery):
    """Show customer order history matching Screenshot 5."""
    lang = await get_lang(callback.from_user.id)
    orders = await db.get_customer_orders(callback.from_user.id, limit=50)

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    if not orders:
        bal = await get_user_balance(callback.from_user.id)
        await callback.message.edit_text(
            t("empty_orders", lang),
            reply_markup=await get_user_main_menu_keyboard(callback.from_user.id, lang, bal, usd_rate=usd_rate),
            parse_mode=ParseMode.HTML,
        )
        await callback.answer()
        return

    page_orders = orders[:5]
    user_active_order_pages[callback.from_user.id] = [o.id for o in page_orders]
    from core.bot_panels import get_panel_desc
    custom_orders_hdr = get_panel_desc("orders", lang=lang, count=len(orders))
    order_header = custom_orders_hdr if custom_orders_hdr else format_order_history_header(len(orders), lang)
    lines = [order_header, ""]
    for idx, o in enumerate(page_orders, start=1):
        prod = await db.get_product(o.product_id)
        prod_name = prod.display_name() if prod else f"Product #{o.product_id}"
        lines.append(format_order_item_card(idx, o, prod_name, lang, usd_rate=usd_rate))
        lines.append("")

    await callback.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=order_history_keyboard(orders, page=0, total_orders=len(orders), lang=lang),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("opage:"))
async def cb_order_page(callback: CallbackQuery):
    """Paginate order history matching Screenshot 5."""
    lang = await get_lang(callback.from_user.id)
    page = int(callback.data.split(":")[1])
    orders = await db.get_customer_orders(callback.from_user.id, limit=50)

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    per_page = 5
    start = page * per_page
    page_orders = orders[start:start + per_page]
    user_active_order_pages[callback.from_user.id] = [o.id for o in page_orders]

    lines = [format_order_history_header(len(orders), lang), ""]
    for idx, o in enumerate(page_orders, start=start + 1):
        prod = await db.get_product(o.product_id)
        prod_name = prod.display_name() if prod else f"Product #{o.product_id}"
        lines.append(format_order_item_card(idx, o, prod_name, lang, usd_rate=usd_rate))
        lines.append("")

    await callback.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=order_history_keyboard(orders, page=page, total_orders=len(orders), lang=lang),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("order_view:"))
async def cb_order_view(callback: CallbackQuery):
    """View single order receipt and license key."""
    lang = await get_lang(callback.from_user.id)
    try:
        order_id = int(callback.data.split(":")[1])
        order = await db.get_order(order_id)

        if not order:
            await callback.answer(t("order_not_found", lang), show_alert=True)
            return

        from core.currency import get_usd_to_idr_rate
        usd_rate = await get_usd_to_idr_rate(db)
        prod = await db.get_product(order.product_id)
        text = format_order_detail_view(order, prod, lang, usd_rate=usd_rate)

        try:
            await callback.message.edit_text(
                text,
                reply_markup=single_order_keyboard(order.id, lang, order=order),
                parse_mode=ParseMode.HTML,
            )
        except Exception as e:
            logger.warning(f"Failed to edit message in cb_order_view, sending as new message: {e}")
            await callback.message.answer(
                text,
                reply_markup=single_order_keyboard(order.id, lang, order=order),
                parse_mode=ParseMode.HTML,
            )
        await callback.answer()
    except Exception as e:
        logger.error(f"Error in cb_order_view: {e}", exc_info=True)
        await callback.answer("Gagal memuat detail pesanan." if lang == "id" else "Failed to load order details.", show_alert=True)


@router.callback_query(F.data.startswith("order_cancel:"))
async def cb_order_cancel(callback: CallbackQuery):
    """Customer cancels their own pending order."""
    lang = await get_lang(callback.from_user.id)
    order_id = int(callback.data.split(":")[1])
    order = await db.get_order(order_id)
    if not order:
        await callback.answer(t("order_not_found", lang), show_alert=True)
        return

    if order.customer_id != callback.from_user.id:
        await callback.answer("⛔ Bukan pesanan Anda.", show_alert=True)
        return

    if order.status not in (OrderStatus.PENDING, OrderStatus.AWAITING_VERIFICATION):
        await callback.answer("Pesanan ini tidak dapat dibatalkan (sudah diproses/selesai).", show_alert=True)
        return

    await db.update_order_status(order_id, OrderStatus.CANCELLED)
    order.status = OrderStatus.CANCELLED

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    prod = await db.get_product(order.product_id)
    text = format_order_detail_view(order, prod, lang, usd_rate=usd_rate)

    try:
        await callback.message.edit_text(
            text,
            reply_markup=single_order_keyboard(order.id, lang, order=order),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass
    await callback.answer("Pesanan berhasil dibatalkan.", show_alert=True)


@router.callback_query(F.data == "menu:balance")
async def cb_balance(callback: CallbackQuery):
    """View wallet balance with IDR equivalent."""
    lang = await get_lang(callback.from_user.id)
    customer = await db.get_customer(callback.from_user.id)
    balance = customer.balance if customer else 0.0

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    import math
    bal_idr = int(math.ceil(balance * usd_rate / 1000.0) * 1000) if balance > 0 else 0
    idr_str = f"Rp {bal_idr:,}".replace(",", ".")
    bal_display = f"{idr_str} (${balance:.2f} USD)" if balance > 0 else "Rp 0"

    settings = await db.get_payment_settings()
    admin_u = settings.get("admin_contact_username", "heyalkaaaa").lstrip("@")

    from core.bot_panels import get_panel_desc
    custom_balance_desc = get_panel_desc(
        "balance",
        lang=lang,
        user_id=callback.from_user.id,
        name=html.escape(callback.from_user.first_name or ("Customer" if lang == "en" else "Pelanggan")),
        balance=bal_display,
        total_orders=customer.total_orders if customer else 0,
        admin_username=admin_u
    )
    text = custom_balance_desc

    await callback.message.edit_text(
        text,
        reply_markup=balance_keyboard(lang, admin_username=admin_u, balance=balance),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "topup:start")
async def cb_topup_start(callback: CallbackQuery):
    """Start top-up flow with nominal selection."""
    user_topup_sessions.pop(callback.from_user.id, None)
    lang = await get_lang(callback.from_user.id)
    text = (
        "💳 <b>ISI SALDO / TOP-UP DOMPET HEYALK STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pilih salah satu nominal instan di bawah atau ketik nominal sendiri:\n"
        "• Batas Nominal: <b>Rp 10.000</b> s/d <b>Rp 10.000.000</b>\n\n"
        "<blockquote>💡 <i>Saldo dapat langsung digunakan untuk membeli semua produk di toko tanpa repot transfer berulang kali & pesanan langsung terkirim dalam 1 detik!</i></blockquote>"
    ) if lang == "id" else (
        "💳 <b>WALLET TOP-UP HEYALK STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Choose an instant amount below or enter your own custom amount:\n"
        "• Amount Limits: <b>Rp 10.000</b> to <b>Rp 10.000.000</b>\n\n"
        "<blockquote>💡 <i>Use wallet balance to purchase any product instantly in 1 second!</i></blockquote>"
    )
    await callback.message.edit_text(
        text,
        reply_markup=topup_nominal_keyboard(lang=lang),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("topup_amt:"))
async def cb_topup_amt(callback: CallbackQuery):
    """Handle nominal selection for top-up."""
    val = callback.data.split(":")[1]
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    if val == "custom":
        user_topup_sessions[user_id] = {"action": "custom_topup"}
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Batal / Kembali ke Nominal" if lang == "id" else "↩️ Cancel / Back to Amounts", callback_data="topup:start", style="danger")]
        ])
        prompt_text = (
            "✏️ <b>Ketik Nominal Top-Up Saldo:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Silakan kirim pesan berupa angka nominal yang ingin Anda isi ulang.\n\n"
            "• Minimal Top-Up: <b>Rp 10.000</b>\n"
            "• Maksimal Top-Up: <b>Rp 10.000.000</b>\n\n"
            "<i>Contoh: ketik <code>50000</code> atau <code>150000</code></i>"
        ) if lang == "id" else (
            "✏️ <b>Enter Top-Up Amount:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Please send the amount you wish to top up.\n\n"
            "• Minimum: <b>Rp 10.000</b>\n"
            "• Maximum: <b>Rp 10.000.000</b>\n\n"
            "<i>Example: type <code>50000</code> or <code>150000</code></i>"
        )
        await callback.message.edit_text(
            prompt_text,
            reply_markup=cancel_kb,
            parse_mode=ParseMode.HTML,
        )
        await callback.answer()
        return

    try:
        amount_idr = int(val)
    except ValueError:
        amount_idr = 50000
    user_topup_sessions.pop(user_id, None)
    await create_and_send_topup_flow(callback, user_id, amount_idr)
    await callback.answer()


async def create_and_send_topup_flow(event, user_id: int, amount_idr: int):
    """Creates a top-up pending order and prompts payment method selection."""
    from core.currency import get_usd_to_idr_rate
    from core.models import Order, OrderStatus
    lang = await get_lang(user_id)
    usd_rate = await get_usd_to_idr_rate(db)
    amount_usd = round(amount_idr / usd_rate, 2)
    user_name = event.from_user.username or ""

    try:
        order = Order(
            customer_id=user_id,
            customer_username=user_name,
            product_id=0,
            supplier_id="topup",
            supplier_product_id="topup_balance",
            quantity=1,
            our_price=amount_usd,
            supplier_price=amount_usd,
            profit=0.0,
            status=OrderStatus.PENDING,
            payment_method="qris",
            notes=f"topup_idr:{amount_idr}",
        )
        order_id = await db.create_order(order)
        order.id = order_id
        await notify_admin_pending_order(order, None, event.from_user, bot_fallback=getattr(event, "bot", None), payment_method="qris")
        settings = await db.get_payment_settings()
        idr_str = f"Rp {amount_idr:,}".replace(",", ".")

        if lang == "en":
            text = (
                f"💳 <b>CHOOSE TOP-UP PAYMENT METHOD</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>Transaction ID:</b> <code>#TOPUP-{order_id}</code>\n"
                f"💰 <b>Top-Up Amount:</b> <b>{idr_str}</b> (<code>${amount_usd:.2f} USD</code>)\n"
                f"━━━━━━━━━━━━━━━━━━━━\n\n"
                f"Please choose a payment method below to fund your wallet:\n"
                f"<blockquote>⚡ <i><b>QRIS (⚡ Instant &amp; Automated)</b> is recommended for instant crediting within seconds without admin review!</i></blockquote>"
            )
        else:
            text = (
                f"💳 <b>PILIH METODE PEMBAYARAN TOP-UP</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>ID Transaksi:</b> <code>#TOPUP-{order_id}</code>\n"
                f"💰 <b>Nominal Top-Up:</b> <b>{idr_str}</b> (<code>${amount_usd:.2f} USD</code>)\n"
                f"━━━━━━━━━━━━━━━━━━━━\n\n"
                f"Pilih salah satu metode pembayaran di bawah untuk mengisi saldo dompet Anda:\n"
                f"<blockquote>⚡ <i>Disarankan menggunakan <b>QRIS (⚡ Instan & Otomatis)</b> agar saldo otomatis masuk dalam 5 detik tanpa perlu menunggu konfirmasi admin!</i></blockquote>"
            )
        kb = topup_methods_keyboard(order_id, settings, lang=lang)

        if isinstance(event, CallbackQuery):
            if event.message:
                try:
                    await event.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
                except Exception:
                    await event.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
            else:
                await event.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        else:
            await event.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.exception(f"Error creating topup flow for user {user_id}: {e}")
        err_msg = (
            "❌ Terjadi kendala saat memproses request top-up. Silakan coba lagi atau hubungi admin."
            if lang == "id" else
            "❌ Failed to process top-up request. Please try again or contact support."
        )
        if isinstance(event, CallbackQuery) and event.message:
            await event.message.answer(err_msg)
        else:
            await event.answer(err_msg)


async def render_notifications_view(user_id: int, lang: str = "en") -> tuple[str, InlineKeyboardMarkup]:
    """Render interactive Pusat Notifikasi screen with live customer preferences."""
    prefs = await db.get_user_notif_prefs(user_id)
    restock_on = prefs.get("restock", True)
    sound_on = prefs.get("sound", True)

    status_restock = "🟢 <b>Aktif (Menerima Info Restok)</b>" if restock_on else "🔴 <b>Nonaktif (Tidak Dikirim)</b>"
    status_sound = "🔊 <b>Berdering di HP (Loud Push)</b>" if sound_on else "🔕 <b>Senyap (Tanpa Getar/Suara)</b>"

    if lang == "en":
        text = (
            "🔔 <b>HEYALK STORE NOTIFICATION CENTER</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"• 📢 <b>Restock Updates:</b> {status_restock}\n"
            f"• 📱 <b>Phone Alert Sound:</b> {status_sound}\n\n"
            "<blockquote>💡 <b>Transaction Guarantee:</b>\n"
            "Order updates, license keys, and QRIS payment confirmations will ALWAYS be delivered to this chat automatically for security.</blockquote>\n\n"
            "👇 <i>Use the buttons below to customize your preferences:</i>"
        )
    else:
        text = (
            "🔔 <b>PUSAT NOTIFIKASI HEYALK STORE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"• 📢 <b>Update Restok Produk:</b> {status_restock}\n"
            f"• 📱 <b>Sistem Dering di HP:</b> {status_sound}\n\n"
            "<blockquote>💡 <b>Pemberitahuan Wajib Transaksi:</b>\n"
            "Pengiriman akun/lisensi produk & konfirmasi verifikasi pembayaran QRIS akan <b>selalu otomatis dikirim</b> ke chat Anda demi keamanan pesanan.</blockquote>\n\n"
            "👇 <i>Gunakan tombol di bawah untuk menyetel notifikasi sesuai kenyamanan Anda:</i>"
        )

    kb = notifications_keyboard(lang=lang, restock_enabled=restock_on, sound_enabled=sound_on)
    return text, kb


@router.callback_query(F.data == "menu:notifications")
async def cb_notifications(callback: CallbackQuery):
    """View notification settings."""
    lang = await get_lang(callback.from_user.id)
    text, kb = await render_notifications_view(callback.from_user.id, lang)
    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    else:
        try:
            await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data == "notif:toggle_restock")
async def cb_toggle_notif_restock(callback: CallbackQuery):
    """Toggle customer preference for restock broadcast notifications."""
    lang = await get_lang(callback.from_user.id)
    prefs = await db.get_user_notif_prefs(callback.from_user.id)
    new_val = not prefs.get("restock", True)
    await db.set_user_notif_pref(callback.from_user.id, "restock", new_val)

    if new_val:
        alert_text = "🔔 Notifikasi restok AKTIF. Anda akan menerima info barang restock!" if lang == "id" else "🔔 Restock notifications ENABLED."
    else:
        alert_text = "🔕 Notifikasi restok DINONAKTIFKAN. Anda tidak akan terganggu update restok." if lang == "id" else "🔕 Restock notifications DISABLED."

    await callback.answer(alert_text, show_alert=True)
    text, kb = await render_notifications_view(callback.from_user.id, lang)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass


@router.callback_query(F.data == "notif:toggle_sound")
async def cb_toggle_notif_sound(callback: CallbackQuery):
    """Toggle sound/loud mode for mobile push notifications."""
    lang = await get_lang(callback.from_user.id)
    prefs = await db.get_user_notif_prefs(callback.from_user.id)
    new_val = not prefs.get("sound", True)
    await db.set_user_notif_pref(callback.from_user.id, "sound", new_val)

    if new_val:
        alert_text = "🔊 Notifikasi disetel BERDERING. HP Anda akan berbunyi & bergetar saat ada update!" if lang == "id" else "🔊 Loud alerts enabled."
    else:
        alert_text = "🔕 Notifikasi disetel SENYAP. Pesan masuk tanpa suara/getar di HP Anda." if lang == "id" else "🔕 Silent alerts enabled."

    await callback.answer(alert_text, show_alert=True)
    text, kb = await render_notifications_view(callback.from_user.id, lang)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass


@router.callback_query(F.data == "notif:guide_device")
async def cb_notif_device_guide(callback: CallbackQuery):
    """Show technical guide on how to ensure Telegram push notifications ring on mobile device."""
    await callback.answer()
    lang = await get_lang(callback.from_user.id)
    if lang == "en":
        guide_text = (
            "📱 <b>HOW TO ENSURE TELEGRAM ALERTS RING ON YOUR PHONE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "If Telegram notifications do not make a sound or show up on your lock screen, follow these quick technical steps:\n\n"
            "1️⃣ <b>Unmute This Bot:</b>\n"
            "Tap the 3 dots (⋮) at top right ➡️ Tap <b>Unmute</b> (make sure Notifications are turned ON).\n\n"
            "2️⃣ <b>Enable High Priority Notifications (Android):</b>\n"
            "Go to Telegram Settings ➡️ <b>Notifications and Sounds</b> ➡️ <b>Private Chats</b> ➡️ Set Importance to <b>High / Urgent</b>.\n\n"
            "3️⃣ <b>Battery Optimization Exemption:</b>\n"
            "Ensure Telegram is allowed to run in the background (set Battery to 'Unrestricted' in phone system settings).\n\n"
            "4️⃣ <b>Lock Screen Banners (iOS / iPhone):</b>\n"
            "Go to iPhone Settings ➡️ Telegram ➡️ Notifications ➡️ Enable <b>Banners, Sounds & Badges</b>."
        )
    else:
        guide_text = (
            "📱 <b>PANDUAN AGAR NOTIFIKASI BERDERING DI HP ANDA</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Jika notifikasi bot Telegram sering telat muncul atau tidak berbunyi di HP Anda, ikuti langkah teknis berikut:\n\n"
            "1️⃣ <b>Pastikan Bot Tidak di-Mute:</b>\n"
            "Ketuk tombol titik tiga (⋮) di pojok kanan atas obrolan ini ➡️ Pilih <b>Bunyikan / Unmute</b> (pastikan lonceng tidak disilang).\n\n"
            "2️⃣ <b>Aktifkan Notifikasi Prioritas Tinggi (Android):</b>\n"
            "Buka Pengaturan Telegram ➡️ <b>Pemberitahuan dan Suara</b> ➡️ <b>Obrolan Pribadi</b> ➡️ Pastikan Suara aktif dan Prioritas disetel ke <b>Tinggi / Mendesak</b>.\n\n"
            "3️⃣ <b>Matikan Hemat Baterai untuk Telegram:</b>\n"
            "Di pengaturan HP Android (Xiaomi, Samsung, Realme, Oppo, dll.), izinkan Telegram berjalan di latar belakang (Baterai: Tanpa Pembatasan).\n\n"
            "4️⃣ <b>Spanduk Layar Terkunci (iPhone / iOS):</b>\n"
            "Buka Pengaturan iPhone ➡️ Telegram ➡️ Pemberitahuan ➡️ Aktifkan <b>Bunyi, Tanda & Spanduk Layar Kunci</b>."
        )

    await callback.message.edit_text(guide_text, reply_markup=notification_guide_keyboard(lang), parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "menu:reseller_api")
async def cb_reseller_api(callback: CallbackQuery):
    """View reseller API coming soon screen."""
    lang = await get_lang(callback.from_user.id)
    settings = await db.get_payment_settings()
    admin_u = settings.get("admin_contact_username", "heyalkaaaa").lstrip("@")
    from core.bot_panels import get_panel_desc
    custom_desc = get_panel_desc("reseller_api", lang=lang, admin_username=admin_u)
    text = custom_desc if custom_desc else t("reseller_api_info", lang)

    await callback.message.edit_text(
        text,
        reply_markup=reseller_api_keyboard(lang, admin_username=admin_u),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "api:regen_key")
async def cb_regen_key(callback: CallbackQuery):
    """Regenerate customer API Key (Coming Soon)."""
    lang = await get_lang(callback.from_user.id)
    alert_msg = "🚧 Fitur Reseller API sedang dalam tahap pengembangan (Coming Soon)!" if lang == "id" else "🚧 Reseller API is currently under development (Coming Soon)!"
    await callback.answer(alert_msg, show_alert=True)


@router.callback_query(F.data == "topup:request")
async def cb_topup_request(callback: CallbackQuery):
    """Redirect topup request to topup:start."""
    return await cb_topup_start(callback)


@router.callback_query(F.data == "menu:support")
async def cb_support(callback: CallbackQuery):
    lang = await get_lang(callback.from_user.id)
    settings = await db.get_payment_settings()
    admin_u = settings.get("admin_contact_username", "heyalkaaaa").lstrip("@")
    from core.bot_panels import get_panel_desc
    custom_desc = get_panel_desc("support", lang=lang, admin_username=admin_u)
    text = custom_desc if custom_desc else t("support_info", lang)
    try:
        await callback.message.edit_text(
            text,
            reply_markup=support_keyboard(lang, admin_username=admin_u),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await callback.message.edit_text(
            text,
            reply_markup=support_keyboard(lang, admin_username=admin_u),
            parse_mode=None,
        )
    await callback.answer()


@router.callback_query(F.data == "menu:lang")
async def cb_language_menu(callback: CallbackQuery):
    lang = await get_lang(callback.from_user.id)
    from core.bot_panels import get_panel_desc
    custom_desc = get_panel_desc("lang", lang=lang)
    text = custom_desc if custom_desc else t("select_lang", lang)
    await callback.message.edit_text(
        text,
        reply_markup=language_selection_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("set_lang:"))
async def cb_set_language(callback: CallbackQuery):
    new_lang = callback.data.split(":")[1]
    if new_lang not in ("id", "en"):
        new_lang = "en"
    _LANG_CACHE[callback.from_user.id] = new_lang
    await db.set_customer_language(callback.from_user.id, new_lang)
    alert_msg = "✅ Bahasa aktif: Bahasa Indonesia 🇮🇩" if new_lang == "id" else "✅ Active language: English 🇺🇸"
    await callback.answer(alert_msg, show_alert=True)

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    username = f"@{callback.from_user.username}" if callback.from_user.username else first_name
    main_kb = await get_user_main_menu_keyboard(callback.from_user.id, new_lang, balance, usd_rate=usd_rate)
    await callback.message.edit_text(
        format_welcome_message(new_lang, name=first_name, username=username),
        reply_markup=main_kb,
        parse_mode=ParseMode.HTML,
    )


# ── Callback: Product View & Buy ────────────────────────────

@router.callback_query(F.data.startswith("prod_qty:"))
async def cb_product_qty_step(callback: CallbackQuery):
    """Adjust quantity on product detail and refresh summary + total price in-place."""
    try:
        parts = callback.data.split(":")
        product_id = int(parts[1])
        qty = int(parts[2])
        active_cat = parts[3] if len(parts) > 3 else "all"
    except Exception:
        await callback.answer()
        return

    product = await db.get_product(product_id)
    if not product:
        await callback.answer("⚠️ Produk tidak ditemukan.", show_alert=True)
        return

    max_qty = max(1, int(product.stock or 1))
    qty = max(1, min(qty, max_qty))
    lang = await get_lang(callback.from_user.id)

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    detail_text = format_product_detail(product, lang, usd_rate=usd_rate, qty=qty)
    kb = product_detail_keyboard(product, lang, usd_rate=usd_rate, active_cat=active_cat, qty=qty)
    try:
        await callback.message.edit_text(detail_text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        if "message is not modified" not in str(e).lower():
            logger.debug(f"prod_qty edit error: {e}")
    await callback.answer()


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()


@router.callback_query(F.data.startswith("prod:"))
async def cb_product_detail(callback: CallbackQuery):
    """Product detail card with IDR pricing and direct buy button."""
    try:
        await callback.answer()
    except Exception:
        pass

    try:
        user_custom_qty_sessions.pop(callback.from_user.id, None)
        lang = await get_lang(callback.from_user.id)
        parts = callback.data.split(":")
        product_id = int(parts[1])
        active_cat = parts[2] if len(parts) > 2 else "all"
        product = await db.get_product(product_id)

        if not product:
            await callback.answer("⚠️ Produk tidak ditemukan atau telah dihapus.", show_alert=True)
            return

        from core.currency import get_usd_to_idr_rate
        usd_rate = await get_usd_to_idr_rate(db)

        detail_text = format_product_detail(product, lang, usd_rate=usd_rate)
        kb = product_detail_keyboard(product, lang, usd_rate=usd_rate, active_cat=active_cat)

        try:
            await callback.message.edit_text(
                detail_text,
                reply_markup=kb,
                parse_mode=ParseMode.HTML,
            )
        except Exception as edit_err:
            err_str = str(edit_err).lower()
            if "message is not modified" in err_str:
                return
            logger.warning(f"Error editing product detail with HTML: {edit_err}. Falling back to plain text...")
            import re
            plain_text = re.sub(r"<[^>]+>", "", detail_text)
            await callback.message.edit_text(
                plain_text,
                reply_markup=kb,
                parse_mode=None,
            )
    except Exception as e:
        logger.error(f"Failed to open product detail: {e}", exc_info=True)
        try:
            await callback.answer("⚠️ Gagal memuat detail produk. Silakan coba lagi.", show_alert=True)
        except Exception:
            pass


@router.callback_query(F.data.startswith("store_stk_pg:"))
async def cb_store_stock_page(callback: CallbackQuery):
    """Paginate store stock update batch notification matching admin bot style."""
    try:
        await callback.answer()
    except Exception:
        pass

    parts = callback.data.split(":")
    if len(parts) < 3 or parts[1] == "noop":
        return

    batch_id = parts[1]
    try:
        page = int(parts[2])
    except ValueError:
        page = 1

    from core.stock_batcher import stock_batch_manager
    batch_data = await stock_batch_manager.get_batch(batch_id)
    if not batch_data:
        await callback.answer("Batch data tidak ditemukan atau sudah kadaluarsa.", show_alert=True)
        return

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    text, kb = stock_batch_manager.format_store_page(batch_data, page=page, usd_rate=usd_rate)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        err_str = str(e).lower()
        if "message is not modified" not in err_str:
            logger.debug(f"Store stock pagination edit notice: {e}")


@router.callback_query(F.data.startswith("stk_ch:"))
async def cb_order_channel_stock_page(callback: CallbackQuery):
    """Fallback handler if Channel stock notification was posted by Order Bot."""
    parts = callback.data.split(":")
    if len(parts) < 3 or parts[1] == "noop":
        await callback.answer("Sudah di batas halaman.", show_alert=False)
        return

    batch_id = parts[1]
    try:
        page = max(1, int(parts[2]))
    except ValueError:
        page = 1

    from core.stock_batcher import stock_batch_manager
    from core.channel_gate import build_stock_batch_channel_keyboard, resolve_store_bot_username
    from core.currency import get_usd_to_idr_rate

    batch_data = await stock_batch_manager.get_batch(batch_id)
    if not batch_data:
        await callback.answer("⚠️ Data update stok ini sudah kadaluarsa.", show_alert=False)
        return

    usd_rate = await get_usd_to_idr_rate(db)
    per_page = int(batch_data.get("per_page") or 5)
    store_uname = await resolve_store_bot_username(db, order_bot=callback.bot, stock_bot=stock_bot)
    store_text, _ = stock_batch_manager.format_store_page(
        batch_data, page=page, per_page=per_page, usd_rate=usd_rate
    )
    ch_kb = build_stock_batch_channel_keyboard(
        batch_id=batch_id,
        items=batch_data.get("items", []),
        store_bot_username=store_uname,
        expanded=True,
        page=page,
        per_page=per_page,
    )
    try:
        await callback.message.edit_text(
            store_text,
            reply_markup=ch_kb,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except Exception as e:
        if "message is not modified" not in str(e).lower():
            logger.debug(f"Order bot channel stock page edit notice: {e}")
    await callback.answer()


@router.callback_query(F.data.startswith("notify:"))
async def cb_notify_restock(callback: CallbackQuery):
    """Handle customer clicking Notify Me when product is out of stock."""
    lang = await get_lang(callback.from_user.id)
    try:
        product_id = int(callback.data.split(":")[1])
        product = await db.get_product(product_id)
        prod_name = product.name if product else f"Produk #{product_id}"

        # Save subscription
        await db.set_setting(f"notify_{product_id}_{callback.from_user.id}", str(callback.from_user.id))

        msg = (
            f"🔔 Berhasil! Kami akan otomatis mengirimkan pesan di bot ini segera setelah stok {prod_name} tersedia kembali."
            if lang == "id" else
            f"🔔 Subscribed! We will automatically notify you here as soon as {prod_name} is back in stock."
        )
        await callback.answer(msg, show_alert=True)
    except Exception as e:
        logger.warning(f"Error handling notify subscription: {e}")
        await callback.answer("🔔 Notifikasi restock telah diaktifkan!", show_alert=True)





async def execute_balance_checkout(
    order: Order,
    product: Product,
    user_id: int,
    target_message: Optional[Message] = None,
    callback: Optional[CallbackQuery] = None,
    lang: str = "en"
) -> bool:
    """
    Safely execute 1-click balance checkout:
    1. Re-verifies real stock in DB (prevents race condition).
    2. Verifies user balance >= order.our_price.
    3. Updates UI immediately to 'Processing...' to prevent duplicate clicks.
    4. Deducts balance from customer.
    5. Decrements local product stock in DB.
    6. Calls fulfillment engine (process_verified_order).
    7. Updates UI with success card or queued card.
    """
    import math
    fresh_prod = await db.get_product(product.id)
    if not fresh_prod:
        if callback:
            await callback.answer(t("order_not_found", lang), show_alert=True)
        elif target_message:
            await target_message.answer("❌ Produk tidak ditemukan.")
        return False

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    # 1. Stock Check
    if fresh_prod.stock <= 0:
        if callback:
            await callback.answer(t("product_out_of_stock", lang), show_alert=True)
        if target_message:
            try:
                txt = format_product_detail(fresh_prod, lang=lang, usd_rate=usd_rate)
                kb = product_detail_keyboard(fresh_prod, lang=lang, usd_rate=usd_rate)
                if target_message.photo:
                    await target_message.edit_caption(caption=txt, reply_markup=kb, parse_mode=ParseMode.HTML)
                else:
                    await target_message.edit_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)
            except Exception:
                pass
        return False

    if fresh_prod.stock < order.quantity:
        if callback:
            await callback.answer(f"⚠️ Stok tidak cukup. Tersedia {fresh_prod.stock} unit.", show_alert=True)
        elif target_message:
            await target_message.answer(f"⚠️ Stok tidak cukup. Tersedia {fresh_prod.stock} unit.")
        return False

    # 2. Balance Check
    balance = await get_user_balance(user_id)
    price_idr = int(round(order.our_price * usd_rate))
    price_idr_str = f"Rp {price_idr:,}".replace(",", ".")
    bal_idr = int(math.ceil(balance * usd_rate / 1000.0) * 1000) if balance > 0 else 0
    bal_idr_str = f"Rp {bal_idr:,}".replace(",", ".")

    if balance < order.our_price:
        bal_err_msg = (
            f"⚠️ Saldo tidak mencukupi!\n"
            f"Saldo: {bal_idr_str}\n"
            f"Total: {price_idr_str}\n"
            f"Silakan top-up terlebih dahulu."
        ) if lang == "id" else (
            f"⚠️ Insufficient balance!\n"
            f"Balance: {bal_idr_str}\n"
            f"Total Due: {price_idr_str}\n"
            f"Please top up your wallet first."
        )
        if callback:
            await callback.answer(bal_err_msg, show_alert=True)
        elif target_message:
            await target_message.answer(bal_err_msg)
        return False

    # 3. UI update to processing state
    from bots.common.translator import translate_product_name
    raw_pname = fresh_prod.display_name()
    prod_name = translate_product_name(raw_pname, lang=lang) if lang == "en" else raw_pname

    if lang == "en":
        proc_text = (
            "⏳ <b>PROCESSING BALANCE CHECKOUT...</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>Order ID:</b> <code>#ORD-{order.id:06d}</code>\n"
            f"📦 <b>Product:</b> <b>{html.escape(prod_name)}</b>\n"
            f"🔢 <b>Quantity:</b> <b>{order.quantity} units</b>\n"
            f"💰 <b>Total Deducted:</b> <b>{price_idr_str}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "⚡ <i>Please wait 1-2 seconds, your account/license is being issued automatically...</i>"
        )
    else:
        proc_text = (
            "⏳ <b>MEMPROSES PEMBELIAN DENGAN SALDO...</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>No. Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
            f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
            f"🔢 <b>Jumlah:</b> <b>{order.quantity} unit</b>\n"
            f"💰 <b>Total Terpotong:</b> <b>{price_idr_str}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "⚡ <i>Mohon tunggu 1-2 detik, lisensi/akun Anda sedang disiapkan otomatis...</i>"
        )
    if callback:
        try:
            ack_msg = "⚡ Processing balance payment..." if lang == "en" else "⚡ Memproses pembayaran dengan saldo..."
            await callback.answer(ack_msg)
        except Exception:
            pass

    if target_message:
        try:
            if target_message.photo:
                await target_message.edit_caption(caption=proc_text, reply_markup=None, parse_mode=ParseMode.HTML)
            else:
                await target_message.edit_text(proc_text, reply_markup=None, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"Could not show processing card: {e}")

    # 4. Deduct balance & decrement stock
    new_balance = await db.add_customer_balance(user_id, -order.our_price)
    await db.db.execute("UPDATE orders SET payment_method='balance' WHERE id=?", (order.id,))
    await db.db.commit()
    order.payment_method = "balance"

    new_stock = max(0, fresh_prod.stock - order.quantity)
    await db.update_product_stock_by_id(fresh_prod.id, new_stock)

    # 5. Process fulfillment via engine
    try:
        res = await engine.process_verified_order(order.id)
    except Exception as e:
        logger.error(f"Error in engine.process_verified_order for #{order.id}: {e}")
        res = {"success": False, "reason": "exception", "error": str(e)}

    remain_idr = int(math.ceil(new_balance * usd_rate / 1000.0) * 1000) if new_balance > 0 else 0
    remain_idr_str = f"Rp {remain_idr:,}".replace(",", ".")

    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

    if res.get("success"):
        is_manual_po = res.get("reason") == "awaiting_manual_dispatch"
        # Instant delivery succeeded (main.py on_order_delivered sends credentials to user)
        if lang == "en":
            status_note = (
                "⏳ <i>Your Pre-Order / Manual item is now queued and being processed by Admin (est. 1–3 days). Account details will be sent to this chat once ready!</i>"
                if is_manual_po else
                "⚡ <i>Your official license / account credentials have been delivered in the message below! Please check this chat.</i> 👇"
            )
            success_card = (
                "🎉 <b>PURCHASE WITH BALANCE SUCCESSFUL!</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>Order ID:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Product:</b> <b>{html.escape(prod_name)}</b>\n"
                f"🔢 <b>Quantity:</b> <b>{order.quantity} units</b>\n"
                f"💰 <b>Total Paid:</b> <b>{price_idr_str}</b>\n"
                f"💳 <b>Remaining Balance:</b> <b>{remain_idr_str}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"{status_note}"
            )
            success_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🛍️ Shop More", callback_data="menu:browse", style="success")],
                [InlineKeyboardButton(text="📦 My Orders", callback_data="menu:orders", style="primary")],
                [InlineKeyboardButton(text="🏠 Main Menu", callback_data="menu:main", style="primary")],
            ])
        else:
            status_note = (
                "⏳ <i>Pesanan Pre-Order / Manual Anda telah diterima dan sedang diproses Admin (estimasi 1–3 hari). Detail akun akan langsung dikirim ke chat ini setelah selesai!</i>"
                if is_manual_po else
                "⚡ <i>Data akun / lisensi resmi Anda telah dikirimkan pada pesan di bawah ini! Silakan cek chat ini.</i> 👇"
            )
            success_card = (
                "🎉 <b>PEMBELIAN DENGAN SALDO BERHASIL!</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>No. Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
                f"🔢 <b>Jumlah:</b> <b>{order.quantity} unit</b>\n"
                f"💰 <b>Total Bayar:</b> <b>{price_idr_str}</b>\n"
                f"💳 <b>Sisa Saldo Anda:</b> <b>{remain_idr_str}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"{status_note}"
            )
            success_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🛍️ Belanja Lagi", callback_data="menu:browse", style="success")],
                [InlineKeyboardButton(text="📦 Riwayat Pesanan", callback_data="menu:orders", style="primary")],
                [InlineKeyboardButton(text="🏠 Menu Utama", callback_data="menu:main", style="primary")],
            ])
        if target_message:
            try:
                if target_message.photo:
                    await target_message.edit_caption(caption=success_card, reply_markup=success_kb, parse_mode=ParseMode.HTML)
                else:
                    await target_message.edit_text(success_card, reply_markup=success_kb, parse_mode=ParseMode.HTML)
            except Exception:
                pass
        return True
    else:
        # Order held in queue (e.g. supplier modal insufficient or queued fulfillment)
        settings = await db.get_payment_settings()
        admin_u = settings.get("admin_contact_username", "heyalkaaaa").lstrip("@")
        if lang == "en":
            queued_card = (
                "⏳ <b>PURCHASE SUCCESSFUL — QUEUED FOR DISPATCH</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>Order ID:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Product:</b> <b>{html.escape(prod_name)}</b>\n"
                f"🔢 <b>Quantity:</b> <b>{order.quantity} units</b>\n"
                f"💰 <b>Total Paid:</b> <b>{price_idr_str}</b>\n"
                f"💳 <b>Remaining Balance:</b> <b>{remain_idr_str}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "<blockquote>📲 <b>PROCESSING STATUS:</b>\n"
                "Your balance payment was <b>successfully confirmed</b>. Your order is currently queued for automated processing.\n\n"
                "Official license credentials will be sent directly to this Telegram chat as soon as server processing completes!</blockquote>"
            )
            queued_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💬 Contact Support", url=f"https://t.me/{admin_u}", style="success")],
                [InlineKeyboardButton(text="📦 My Orders", callback_data="menu:orders", style="primary")],
                [InlineKeyboardButton(text="🏠 Main Menu", callback_data="menu:main", style="primary")],
            ])
        else:
            queued_card = (
                "⏳ <b>PEMBELIAN BERHASIL — DALAM ANTRIAN</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>No. Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
                f"🔢 <b>Jumlah:</b> <b>{order.quantity} unit</b>\n"
                f"💰 <b>Total Terbayar:</b> <b>{price_idr_str}</b>\n"
                f"💳 <b>Sisa Saldo Anda:</b> <b>{remain_idr_str}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "<blockquote>📲 <b>STATUS PEMROSESAN:</b>\n"
                "Pembayaran saldo Anda telah <b>berhasil diverifikasi</b>. Pesanan Anda saat ini berada dalam antrian pemrosesan server kami.\n\n"
                "Kredensial / lisensi resmi akan otomatis langsung dikirimkan ke chat Telegram ini segera setelah sistem selesai memproses antrian!</blockquote>"
            )
            queued_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💬 Hubungi Admin", url=f"https://t.me/{admin_u}", style="success")],
                [InlineKeyboardButton(text="📦 Riwayat Pesanan", callback_data="menu:orders", style="primary")],
                [InlineKeyboardButton(text="🏠 Menu Utama", callback_data="menu:home", style="primary")],
            ])
        if target_message:
            try:
                if target_message.photo:
                    await target_message.edit_caption(caption=queued_card, reply_markup=queued_kb, parse_mode=ParseMode.HTML)
                else:
                    await target_message.edit_text(queued_card, reply_markup=queued_kb, parse_mode=ParseMode.HTML)
            except Exception:
                pass
        return True

@router.callback_query(F.data.startswith("buy:"))
async def cb_buy(callback: CallbackQuery):
    """Initiate purchase flow with specified quantity and payment method options."""
    lang = await get_lang(callback.from_user.id)
    parts = callback.data.split(":")
    product_id = int(parts[1])
    qty = int(parts[2]) if len(parts) > 2 else 1

    product = await db.get_product(product_id)

    if not product:
        await callback.answer(t("order_not_found", lang), show_alert=True)
        return

    # Stock Checks with graceful UI refresh
    if product.stock <= 0:
        await callback.answer(t("product_out_of_stock", lang), show_alert=True)
        try:
            usd_rate = await get_usd_to_idr_rate(db)
            txt = format_product_detail(product, lang=lang, usd_rate=usd_rate)
            kb = product_detail_keyboard(product, lang=lang, usd_rate=usd_rate)
            if callback.message.photo:
                await callback.message.edit_caption(caption=txt, reply_markup=kb, parse_mode=ParseMode.HTML)
            else:
                await callback.message.edit_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"Could not refresh out-of-stock product: {e}")
        return

    if product.stock < qty:
        await callback.answer(f"⚠️ Stok tidak cukup. Tersedia {product.stock} unit.", show_alert=True)
        try:
            usd_rate = await get_usd_to_idr_rate(db)
            txt = format_product_detail(product, lang=lang, usd_rate=usd_rate)
            kb = product_detail_keyboard(product, lang=lang, usd_rate=usd_rate)
            if callback.message.photo:
                await callback.message.edit_caption(caption=txt, reply_markup=kb, parse_mode=ParseMode.HTML)
            else:
                await callback.message.edit_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"Could not refresh partial stock product: {e}")
        return

    order = await engine.create_order(
        customer_id=callback.from_user.id,
        customer_username=callback.from_user.username or "",
        product_id=product.id,
        quantity=qty,
    )

    if not order:
        await callback.answer("❌ Gagal membuat pesanan (stok mungkin baru saja habis).", show_alert=True)
        return

    # Always display Checkout & Payment Method Selection first — NEVER deduct balance without explicit user confirmation
    settings = await db.get_payment_settings()
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(callback.from_user.id)

    text = format_payment_selection_message(order, product, usd_rate=usd_rate, lang=lang)
    await callback.message.edit_text(
        text,
        reply_markup=payment_methods_keyboard(
            order.id, settings, lang=lang, balance=balance, order_usd=order.our_price, usd_rate=usd_rate
        ),
        parse_mode=ParseMode.HTML,
    )

    await callback.answer()


@router.callback_query(F.data.startswith("buy_custom:"))
async def cb_buy_custom(callback: CallbackQuery):
    """Prompt customer to input custom quantity with limit info."""
    lang = await get_lang(callback.from_user.id)
    product_id = int(callback.data.split(":")[1])
    product = await db.get_product(product_id)

    if not product or product.stock <= 0:
        await callback.answer(t("product_out_of_stock", lang), show_alert=True)
        if product:
            try:
                usd_rate = await get_usd_to_idr_rate(db)
                txt = format_product_detail(product, lang=lang, usd_rate=usd_rate)
                kb = product_detail_keyboard(product, lang=lang, usd_rate=usd_rate)
                if callback.message.photo:
                    await callback.message.edit_caption(caption=txt, reply_markup=kb, parse_mode=ParseMode.HTML)
                else:
                    await callback.message.edit_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)
            except Exception:
                pass
        return

    user_custom_qty_sessions[callback.from_user.id] = product.id
    usd_rate = await get_usd_to_idr_rate(db)

    from bots.common.formatters import calc_quantity_pricing
    p1 = calc_quantity_pricing(product, 1, usd_rate)
    p1_str = f"Rp {p1['unit_idr']:,}".replace(",", ".")

    max_order_limit = min(product.stock, 100)

    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Batalkan" if lang == "id" else "❌ Cancel", callback_data=f"prod:{product.id}:all", style="danger")]
    ])

    if lang == "en":
        text = (
            f"🔢 <b>CUSTOM QUANTITY ORDER</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Product:</b> {html.escape(product.display_name())}\n"
            f"💰 <b>Unit Price:</b> <code>{p1_str}</code> (<code>${product.our_price:.2f}</code>)\n"
            f"📦 <b>Available Stock:</b> <b>{product.stock} units</b>\n"
            f"⚠️ <b>Order Limit:</b> Min. <b>1 unit</b> — Max. <b>{max_order_limit} units</b> per transaction\n\n"
            f"<blockquote>💡 <b>Automatic Volume Discounts:</b>\n"
            f"• 5–9 units: 5% OFF\n"
            f"• 10–24 units: 8% OFF\n"
            f"• 25+ units: 12% OFF</blockquote>\n\n"
            f"Please <b>type the number of units</b> you wish to purchase:\n"
            f"<i>(Example: type <code>3</code> or <code>15</code>)</i>"
        )
    else:
        text = (
            f"🔢 <b>PEMBELIAN JUMLAH KHUSUS (CUSTOM QUANTITY)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Produk:</b> {html.escape(product.display_name())}\n"
            f"💰 <b>Harga Satuan:</b> <code>{p1_str}</code> (<code>${product.our_price:.2f}</code>)\n"
            f"📦 <b>Stok Tersedia:</b> <b>{product.stock} unit</b>\n"
            f"⚠️ <b>Batas Limit Pembelian:</b> Min. <b>1 unit</b> — Maks. <b>{max_order_limit} unit</b> per transaksi\n\n"
            f"<blockquote>💡 <b>Tingkat Diskon Otomatis:</b>\n"
            f"• 5–9 unit: Diskon 5%\n"
            f"• 10–24 unit: Diskon 8%\n"
            f"• 25+ unit: Diskon 12%</blockquote>\n\n"
            f"Silakan <b>ketik angka bulat jumlah unit</b> yang ingin Anda beli:\n"
            f"<i>(Contoh: ketik <code>3</code> atau <code>15</code>)</i>"
        )
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.message(F.text & ~F.text.startswith("/"))
async def handle_user_text_message(message: Message):
    """Handle text input from customer for sessions (custom qty, custom topup) or fallback guidance."""
    user_id = message.from_user.id
    raw_text = (message.text or "").strip()
    lang = await get_lang(user_id)

    # 1. Check custom top-up session
    if user_id in user_topup_sessions:
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Batal / Kembali ke Nominal" if lang == "id" else "↩️ Cancel / Back to Amounts", callback_data="topup:start", style="danger")]
        ])

        # Clean currency tags and spaces
        cleaned = re.sub(r"(?i)\b(?:rp|idr)\b", "", raw_text).replace(" ", "").strip()

        # If it has dots or commas, check if it's thousand separator (e.g. 50.000) vs decimal (e.g. 1.5)
        if "." in cleaned or "," in cleaned:
            if re.match(r"^\d{1,3}(?:[.,]\d{3})+$", cleaned):
                clean_amt = cleaned.replace(".", "").replace(",", "")
            else:
                clean_amt = None
        elif cleaned.isdigit():
            clean_amt = cleaned
        else:
            clean_amt = None

        if not clean_amt or not clean_amt.isdigit():
            err_text = (
                "⚠️ Format nominal tidak valid. Silakan ketik angka saja tanpa titik/koma/desimal.\n\n"
                "• Minimal: <b>Rp 10.000</b>\n"
                "• Maksimal: <b>Rp 10.000.000</b>\n\n"
                "<i>Contoh: ketik <code>50000</code> atau <code>100000</code></i>"
            ) if lang == "id" else (
                "⚠️ Invalid amount format. Please enter numbers only without dots/commas/decimals.\n\n"
                "• Minimum: <b>Rp 10.000</b>\n"
                "• Maximum: <b>Rp 10.000.000</b>\n\n"
                "<i>Example: type <code>50000</code> or <code>100000</code></i>"
            )
            await message.answer(err_text, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
            return

        amt = int(clean_amt)
        MIN_TOPUP = 10000
        MAX_TOPUP = 10000000

        if amt < MIN_TOPUP:
            msg = (
                f"⚠️ Nominal top-up minimal adalah <b>Rp {MIN_TOPUP:,}</b>. Silakan ketik nominal yang lebih besar:".replace(",", ".")
            ) if lang == "id" else (
                f"⚠️ Minimum top-up amount is <b>Rp {MIN_TOPUP:,}</b>. Please enter a larger amount:".replace(",", ".")
            )
            await message.answer(msg, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
            return

        if amt > MAX_TOPUP:
            msg = (
                f"⚠️ Nominal top-up melebihi batas limit! Maksimal per transaksi adalah <b>Rp {MAX_TOPUP:,}</b>.\n\n"
                f"Silakan ketik nominal antara <b>Rp 10.000</b> s/d <b>Rp {MAX_TOPUP:,}</b>:".replace(",", ".")
            ) if lang == "id" else (
                f"⚠️ Top-up amount exceeds limit! Maximum per transaction is <b>Rp {MAX_TOPUP:,}</b>.\n\n"
                f"Please enter an amount between <b>Rp 10.000</b> and <b>Rp {MAX_TOPUP:,}</b>:".replace(",", ".")
            )
            await message.answer(msg, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
            return

        user_topup_sessions.pop(user_id, None)
        await create_and_send_topup_flow(message, user_id, amt)
        return

    # 2. Check custom product quantity session
    if user_id in user_custom_qty_sessions:
        product_id = user_custom_qty_sessions.get(user_id)
        product = await db.get_product(product_id)
        if not product:
            user_custom_qty_sessions.pop(user_id, None)
            await message.answer("❌ Produk tidak ditemukan." if lang == "id" else "❌ Product not found.")
            return

        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Batalkan" if lang == "id" else "❌ Cancel", callback_data=f"prod:{product.id}:all", style="danger")]
        ])

        clean_qty = raw_text.replace(" ", "").strip()
        max_order_limit = min(product.stock, 100)

        if not clean_qty.isdigit():
            err_text = (
                "⚠️ Format jumlah tidak valid. Harap masukkan <b>angka bulat positif</b> tanpa desimal atau simbol (contoh: <code>1</code>, <code>3</code>, atau <code>10</code>).\n\n"
                f"• Stok tersedia: <b>{product.stock} unit</b>\n"
                f"• Batas pembelian: <b>1 s/d {max_order_limit} unit</b>"
            ) if lang == "id" else (
                "⚠️ Invalid quantity format. Please enter a whole positive number without decimals or symbols (e.g. <code>1</code>, <code>3</code>, or <code>10</code>).\n\n"
                f"• Stock available: <b>{product.stock} units</b>\n"
                f"• Purchase limit: <b>1 to {max_order_limit} units</b>"
            )
            await message.answer(err_text, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
            return

        qty = int(clean_qty)

        if qty < 1:
            await message.answer(
                "⚠️ Jumlah minimal pembelian adalah <b>1 unit</b>." if lang == "id" else "⚠️ Minimum purchase is <b>1 unit</b>.",
                reply_markup=cancel_kb,
                parse_mode=ParseMode.HTML,
            )
            return

        if product.stock <= 0:
            user_custom_qty_sessions.pop(user_id, None)
            await message.answer(
                f"⚠️ <b>Stok Habis!</b>\n"
                f"Maaf, produk <b>{html.escape(product.display_name())}</b> baru saja habis.\n"
                f"Silakan pilih produk lainnya di katalog.",
                reply_markup=await get_user_main_menu_keyboard(user_id, lang=lang),
                parse_mode=ParseMode.HTML
            )
            return

        if qty > product.stock:
            await message.answer(
                f"⚠️ <b>Stok Tidak Cukup!</b>\n"
                f"Stok tersedia saat ini hanya <b>{product.stock} unit</b>.\n"
                f"Silakan masukkan angka antara 1 sampai <b>{product.stock}</b>:" if lang == "id" else (
                    f"⚠️ <b>Insufficient Stock!</b>\n"
                    f"Only <b>{product.stock} units</b> available.\n"
                    f"Please enter a number between 1 and <b>{product.stock}</b>:"
                ),
                reply_markup=cancel_kb,
                parse_mode=ParseMode.HTML,
            )
            return

        if qty > 100:
            await message.answer(
                f"⚠️ <b>Batas Maksimal Pembelian!</b>\n"
                f"Batas pemesanan maksimal per transaksi adalah <b>100 unit</b>.\n"
                f"Silakan masukkan angka antara 1 sampai <b>{max_order_limit}</b>:" if lang == "id" else (
                    f"⚠️ <b>Maximum Order Limit!</b>\n"
                    f"Maximum order per transaction is <b>100 units</b>.\n"
                    f"Please enter between 1 and <b>{max_order_limit}</b>:"
                ),
                reply_markup=cancel_kb,
                parse_mode=ParseMode.HTML,
            )
            return

        # Clear session
        user_custom_qty_sessions.pop(user_id, None)

        order = await engine.create_order(
            customer_id=user_id,
            customer_username=message.from_user.username or "",
            product_id=product.id,
            quantity=qty,
        )

        if not order:
            await message.answer("❌ Gagal membuat pesanan." if lang == "id" else "❌ Failed to create order.")
            return

        balance = await get_user_balance(user_id)
        if balance >= order.our_price:
            proc_msg = await message.answer(
                "⏳ <b>Memproses Pembelian dengan Saldo...</b>\nMohon tunggu 1-2 detik...",
                parse_mode=ParseMode.HTML
            )
            await execute_balance_checkout(
                order=order,
                product=product,
                user_id=user_id,
                target_message=proc_msg,
                callback=None,
                lang=lang
            )
            return

        # Notif admin bahwa ada pesanan baru yang menunggu pembayaran
        await notify_admin_pending_order(order, product, message.from_user, bot_fallback=message.bot)

        settings = await db.get_payment_settings()
        usd_rate = await get_usd_to_idr_rate(db)

        text = format_payment_selection_message(order, product, usd_rate=usd_rate, lang=lang)
        await message.answer(
            text,
            reply_markup=payment_methods_keyboard(order.id, settings, lang=lang),
            parse_mode=ParseMode.HTML,
        )
        return

    # 2.5 Direct number selection or Order ID reference from Order History
    clean_msg = raw_text.strip()
    emoji_to_digit = {"1️⃣": "1", "2️⃣": "2", "3️⃣": "3", "4️⃣": "4", "5️⃣": "5", "6️⃣": "6", "7️⃣": "7", "8️⃣": "8", "9️⃣": "9", "🔟": "10"}
    for em, dig in emoji_to_digit.items():
        if clean_msg == em:
            clean_msg = dig
            break

    target_order = None

    # Case A: User typed a single digit index 1-10 or #1-#10
    idx_match = re.match(r"^#?([1-9]|10)$", clean_msg)
    if idx_match:
        idx = int(idx_match.group(1))
        # Check currently viewed page orders first
        cached_ids = user_active_order_pages.get(user_id)
        if cached_ids and 1 <= idx <= len(cached_ids):
            target_order_id = cached_ids[idx - 1]
            target_order = await db.get_order(target_order_id)

        # If not cached or order missing, check user's most recent orders
        if not target_order:
            recent_orders = await db.get_customer_orders(user_id, limit=10)
            if 1 <= idx <= len(recent_orders):
                target_order = recent_orders[idx - 1]

    # Case B: User typed order code or direct order ID (e.g. "58", "TOPUP-000058", "ORD-000026", "#58")
    if not target_order:
        id_match = re.match(r"^(?:ORD-|TOPUP-|#)?(\d{1,8})$", clean_msg, re.IGNORECASE)
        if id_match:
            potential_id = int(id_match.group(1))
            cand_order = await db.get_order(potential_id)
            if cand_order and cand_order.customer_id == user_id:
                target_order = cand_order

    if target_order and target_order.customer_id == user_id:
        from core.currency import get_usd_to_idr_rate
        usd_rate = await get_usd_to_idr_rate(db)
        prod = await db.get_product(target_order.product_id)
        detail_text = format_order_detail_view(target_order, prod, lang=lang, usd_rate=usd_rate)
        await message.answer(
            detail_text,
            reply_markup=single_order_keyboard(target_order.id, lang=lang, order=target_order),
            parse_mode=ParseMode.HTML,
        )
        return

    # 3. Fallback when user sends random text outside any session
    # Always answer so the bot never ignores or leaves the user hanging!
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(user_id)
    first_name = message.from_user.first_name or "Sobat"
    fallback_text = (
        f"Halo <b>{html.escape(first_name)}</b>! 👋\n"
        f"Ada yang bisa kami bantu? Silakan gunakan tombol navigasi di bawah untuk melihat katalog produk, mengecek dompet/saldo, atau bantuan admin:"
    ) if lang == "id" else (
        f"Hello <b>{html.escape(first_name)}</b>! 👋\n"
        f"How can we help you? Please use the navigation menu below to browse products, check your wallet, or contact support:"
    )
    main_kb = await get_user_main_menu_keyboard(user_id, lang=lang, balance=balance, usd_rate=usd_rate)
    await message.answer(
        fallback_text,
        reply_markup=main_kb,
        parse_mode=ParseMode.HTML,
    )


@router.callback_query(F.data.startswith("pay_balance_confirm:"))
async def cb_pay_balance_confirm(callback: CallbackQuery):
    """Explicitly confirmed wallet balance payment — now deduct balance and process."""
    lang = await get_lang(callback.from_user.id)
    order_id = int(callback.data.split(":", 1)[1])
    order = await db.get_order(order_id)
    if not order or order.customer_id != callback.from_user.id:
        await callback.answer("⚠️ Pesanan tidak ditemukan.", show_alert=True)
        return
    if order.status != OrderStatus.PENDING:
        await callback.answer("⚠️ Pesanan ini sudah diproses atau dibatalkan.", show_alert=True)
        return
    product = await db.get_product(order.product_id)
    if not product:
        await callback.answer("⚠️ Produk tidak ditemukan.", show_alert=True)
        return
    await execute_balance_checkout(
        order=order,
        product=product,
        user_id=callback.from_user.id,
        target_message=callback.message,
        callback=callback,
        lang=lang,
    )


@router.callback_query(F.data.startswith("pay_back:"))
async def cb_pay_back(callback: CallbackQuery):
    """Return from wallet confirmation back to payment method selector."""
    lang = await get_lang(callback.from_user.id)
    order_id = int(callback.data.split(":", 1)[1])
    order = await db.get_order(order_id)
    if not order or order.customer_id != callback.from_user.id:
        await callback.answer("⚠️ Pesanan tidak ditemukan.", show_alert=True)
        return
    product = await db.get_product(order.product_id)
    if not product:
        await callback.answer("⚠️ Produk tidak ditemukan.", show_alert=True)
        return
    from core.currency import get_usd_to_idr_rate
    settings = await db.get_payment_settings()
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(callback.from_user.id)
    text = format_payment_selection_message(order, product, usd_rate=usd_rate, lang=lang)
    await callback.message.edit_text(
        text,
        reply_markup=payment_methods_keyboard(
            order.id, settings, lang=lang, balance=balance, order_usd=order.our_price, usd_rate=usd_rate
        ),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("pay_method:"))
async def cb_pay_method(callback: CallbackQuery):
    """Handle customer selecting a specific payment method (QRIS, DANA, Bank, Balance)."""
    lang = await get_lang(callback.from_user.id)
    parts = callback.data.split(":")
    order_id = int(parts[1])
    method = parts[2]

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    if not product:
        if order.supplier_id == "topup" or order.product_id == 0:
            from core.models import Product
            product = Product(
                id=0,
                name="Top-Up Saldo Heyalk Store",
                emoji="💳",
                duration="",
                category="topup",
                supplier_id="topup",
                supplier_product_id="topup_balance",
                our_price=order.our_price,
                supplier_price=order.our_price,
            )
        else:
            await callback.answer("Produk tidak ditemukan.", show_alert=True)
            return

    settings = await db.get_payment_settings()

    if method == "balance":
        import math
        from core.currency import get_usd_to_idr_rate
        usd_rate = await get_usd_to_idr_rate(db)
        balance = await get_user_balance(callback.from_user.id)
        price_idr = int(round(order.our_price * usd_rate))
        price_idr_str = f"Rp {price_idr:,}".replace(",", ".")
        bal_idr = int(math.ceil(balance * usd_rate / 1000.0) * 1000) if balance > 0 else 0
        bal_idr_str = f"Rp {bal_idr:,}".replace(",", ".")

        if balance < order.our_price:
            err_msg = (
                f"⚠️ Saldo tidak cukup!\nSaldo Anda: {bal_idr_str}\nTotal Tagihan: {price_idr_str}"
                if lang == "id" else
                f"⚠️ Insufficient wallet balance!\nBalance: {bal_idr_str}\nTotal Due: {price_idr_str}"
            )
            await callback.answer(err_msg, show_alert=True)
            return

        rem_bal = max(0.0, balance - order.our_price)
        rem_idr = int(math.ceil(rem_bal * usd_rate / 1000.0) * 1000) if rem_bal > 0 else 0
        rem_idr_str = f"Rp {rem_idr:,}".replace(",", ".")
        p_name = html.escape(product.display_name())

        if lang == "en":
            conf_text = (
                "💳 <b>CONFIRM WALLET PAYMENT</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>Order ID:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Product:</b> <b>{p_name}</b> (×{order.quantity})\n"
                f"💰 <b>Amount to Deduct:</b> <b>{price_idr_str}</b>\n"
                f"💳 <b>Current Balance:</b> {bal_idr_str}\n"
                f"💵 <b>Remaining Balance:</b> <b>{rem_idr_str}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "👇 <i>Tap <b>Confirm &amp; Pay Now</b> below to proceed, or Cancel to abort without charging your wallet.</i>"
            )
            kb_conf = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"✅ Confirm & Pay Now ({price_idr_str})", callback_data=f"pay_balance_confirm:{order.id}", style="success")],
                [
                    InlineKeyboardButton(text="↩️ Other Method", callback_data=f"pay_back:{order.id}", style="primary"),
                    InlineKeyboardButton(text="❌ Cancel Order", callback_data=f"cancel:{order.id}", style="danger"),
                ],
            ])
        else:
            conf_text = (
                "💳 <b>KONFIRMASI PEMBAYARAN SALDO</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>No. Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Produk:</b> <b>{p_name}</b> (×{order.quantity})\n"
                f"💰 <b>Saldo yang Dipotong:</b> <b>{price_idr_str}</b>\n"
                f"💳 <b>Saldo Saat Ini:</b> {bal_idr_str}\n"
                f"💵 <b>Sisa Saldo Nanti:</b> <b>{rem_idr_str}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "👇 <i>Klik <b>Konfirmasi &amp; Bayar Sekarang</b> di bawah untuk melanjutkan, atau klik Batal agar saldo tidak terpotong.</i>"
            )
            kb_conf = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"✅ Konfirmasi & Bayar Sekarang ({price_idr_str})", callback_data=f"pay_balance_confirm:{order.id}", style="success")],
                [
                    InlineKeyboardButton(text="↩️ Metode Lain", callback_data=f"pay_back:{order.id}", style="primary"),
                    InlineKeyboardButton(text="❌ Batalkan Pesanan", callback_data=f"cancel:{order.id}", style="danger"),
                ],
            ])

        await callback.message.edit_text(conf_text, reply_markup=kb_conf, parse_mode=ParseMode.HTML)
        await callback.answer()
        return

    # Save selected payment method
    await db.db.execute("UPDATE orders SET payment_method=? WHERE id=?", (method, order.id))
    await db.db.commit()
    order.payment_method = method

    # Pastikan admin ternotifikasi (jika belum ternotifikasi di tahap sebelumnya)
    await notify_admin_pending_order(order, product, callback.from_user, bot_fallback=callback.bot, payment_method=method)

    text = format_payment_details_instruction(order, product, method, settings, lang=lang)

    if method == "qris":
        # 1. Check Midtrans Payment Gateway
        midtrans_active = settings.get("payment_midtrans_active", "0") == "1"
        midtrans_skey = settings.get("payment_midtrans_server_key", "").strip()
        midtrans_ckey = settings.get("payment_midtrans_client_key", "").strip()
        midtrans_mid = settings.get("payment_midtrans_merchant_id", "").strip()
        is_sandbox_mt = settings.get("payment_midtrans_mode", "sandbox").lower() == "sandbox"

        midtrans_res = None
        if midtrans_active and midtrans_skey:
            from core.midtrans import MidtransClient
            client = MidtransClient(
                server_key=midtrans_skey,
                client_key=midtrans_ckey,
                merchant_id=midtrans_mid,
                is_sandbox=is_sandbox_mt,
            )
            usd_rate = await get_usd_to_idr_rate(db)
            price_idr = usd_to_idr(order.our_price, usd_rate)
            if order.notes:
                m = re.search(r"topup_idr:(\d+)", order.notes)
                if m:
                    price_idr = int(m.group(1))
            midtrans_res = await client.create_qris_transaction(
                order_id=order.id,
                amount_idr=price_idr,
                product_name=product.name,
                customer_name=callback.from_user.full_name or "Pelanggan Heyalk",
                customer_username=callback.from_user.username or "",
            )

        if midtrans_res and midtrans_res.get("qr_url"):
            ref = midtrans_res["reference"]
            order_ref = midtrans_res["order_id"]
            await db.db.execute("UPDATE orders SET notes=? WHERE id=?", (f"midtrans_ref:{order_ref}:{ref}", order.id))
            await db.db.commit()

            qr_url = midtrans_res["qr_url"]
            amount_str = f"Rp {midtrans_res['amount']:,}".replace(",", ".")
            mode_badge = " [SANDBOX / TEST]" if is_sandbox_mt else ""
            midtrans_text = (
                f"⚡ <b>PEMBAYARAN QRIS OTOMATIS{mode_badge}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>No. Pesanan:</b> <code>#ORD-{order.id}</code>\n"
                f"📦 <b>Produk:</b> {html.escape(product.name)}\n"
                f"💰 <b>Total Tagihan:</b> <b>{amount_str}</b>\n"
                f"🆔 <b>Order ID Midtrans:</b> <code>{order_ref}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n\n"
                f"<blockquote>📲 <b>CARA PEMBAYARAN:</b>\n"
                f"1. Scan QRIS di atas dengan aplikasi m-Banking atau E-Wallet apa saja (BCA, Mandiri, BRI, BNI, GoPay, OVO, DANA, ShopeePay).\n"
                f"2. Nominal transfer sudah otomatis presisi <b>{amount_str}</b>.\n"
                f"3. Selesaikan pembayaran di aplikasi Anda.\n\n"
                f"⚡ <i>Sistem akan otomatis mendeteksi pembayaran dalam hitungan detik dan langsung mengirimkan pesanan tanpa perlu konfirmasi manual!</i></blockquote>"
            )
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="🔄 Cek Status Pembayaran", callback_data=f"midtrans_check:{order.id}:{order_ref}", style="success"),
                ],
                [
                    InlineKeyboardButton(text="❌ Batalkan", callback_data=f"pay_retry:{order.id}", style="danger"),
                ]
            ])
            try:
                await callback.message.delete()
                await callback.message.answer_photo(
                    photo=qr_url,
                    caption=midtrans_text,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                await callback.message.answer(
                    midtrans_text,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML,
                )
            await callback.answer()
            return

        # 2. Check Tripay Payment Gateway
        tripay_active = settings.get("payment_tripay_active", "0") == "1"
        tripay_mcode = settings.get("payment_tripay_merchant_code", "").strip()
        tripay_apikey = settings.get("payment_tripay_api_key", "").strip()
        tripay_privkey = settings.get("payment_tripay_private_key", "").strip()
        is_sandbox = settings.get("payment_tripay_mode", "sandbox").lower() == "sandbox"

        tripay_res = None
        if tripay_active and tripay_mcode and tripay_apikey and tripay_privkey:
            from core.tripay import TripayClient
            client = TripayClient(
                api_key=tripay_apikey,
                private_key=tripay_privkey,
                merchant_code=tripay_mcode,
                is_sandbox=is_sandbox,
            )
            usd_rate = await get_usd_to_idr_rate(db)
            price_idr = usd_to_idr(order.our_price, usd_rate)
            if order.notes:
                m = re.search(r"topup_idr:(\d+)", order.notes)
                if m:
                    price_idr = int(m.group(1))
            tripay_res = await client.create_qris_transaction(
                order_id=order.id,
                amount_idr=price_idr,
                product_name=product.name,
                customer_name=callback.from_user.full_name or "Pelanggan Heyalk",
                customer_username=callback.from_user.username or "",
            )

        if tripay_res and tripay_res.get("qr_url"):
            # Update order with Tripay reference
            ref = tripay_res["reference"]
            await db.db.execute("UPDATE orders SET notes=? WHERE id=?", (f"tripay_ref:{ref}", order.id))
            await db.db.commit()

            qr_url = tripay_res["qr_url"]
            amount_str = f"Rp {tripay_res['amount']:,}".replace(",", ".")
            tripay_text = (
                f"⚡ <b>PEMBAYARAN QRIS OTOMATIS</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>No. Pesanan:</b> <code>#ORD-{order.id}</code>\n"
                f"📦 <b>Produk:</b> {html.escape(product.name)}\n"
                f"💰 <b>Total Tagihan:</b> <b>{amount_str}</b>\n"
                f"🆔 <b>Ref Tripay:</b> <code>{ref}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n\n"
                f"<blockquote>📲 <b>CARA PEMBAYARAN:</b>\n"
                f"1. Scan QRIS di atas dengan aplikasi m-Banking atau E-Wallet apa saja (BCA, Mandiri, BRI, BNI, GoPay, OVO, DANA, ShopeePay).\n"
                f"2. Nominal transfer sudah otomatis <b>{amount_str}</b>.\n"
                f"3. Selesaikan pembayaran di aplikasi Anda.\n\n"
                f"⚡ <i>Sistem akan otomatis mendeteksi pembayaran dalam hitungan detik dan langsung mengirimkan pesanan tanpa perlu konfirmasi manual!</i></blockquote>"
            )
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="🔄 Cek Status Pembayaran", callback_data=f"tripay_check:{order.id}:{ref}", style="success"),
                ],
                [
                    InlineKeyboardButton(text="🌐 Buka Link Checkout", url=tripay_res.get("checkout_url", "https://tripay.co.id"), style="primary"),
                    InlineKeyboardButton(text="❌ Batalkan", callback_data=f"pay_retry:{order.id}", style="danger"),
                ]
            ])
            try:
                await callback.message.delete()
                await callback.message.answer_photo(
                    photo=qr_url,
                    caption=tripay_text,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                await callback.message.answer(
                    tripay_text,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML,
                )
            await callback.answer()
            return

        # 3. Dynamic QRIS via DANA Bisnis (Auto-Confirm with unique code)
        usd_rate = await get_usd_to_idr_rate(db)
        price_idr = usd_to_idr(order.our_price, usd_rate)
        if order.notes:
            m = re.search(r"topup_idr:(\d+)", order.notes)
            if m:
                price_idr = int(m.group(1))

        # Generate unique code (11 to 499) to distinguish concurrent orders
        import random
        unique_code = random.randint(11, 499)
        total_pay_idr = price_idr + unique_code

        # Save unique code into order notes
        cur_notes = order.notes or ""
        updated_notes = f"{cur_notes}|qris_dana_unique:{total_pay_idr}:{unique_code}".strip("|")
        await db.db.execute("UPDATE orders SET notes=? WHERE id=?", (updated_notes, order.id))
        await db.db.commit()

        # Generate dynamic QRIS string
        from core.payment import inject_dynamic_qris_amount, generate_qris_png_bytes, DEFAULT_DANA_QRIS
        from aiogram.types import BufferedInputFile
        base_qris = settings.get("payment_qris_content", "").strip() or DEFAULT_DANA_QRIS
        dynamic_qris = inject_dynamic_qris_amount(base_qris, total_pay_idr)

        from core.payment import get_qris_qr_image_url
        png_bytes = generate_qris_png_bytes(dynamic_qris)
        if png_bytes:
            photo_file = BufferedInputFile(png_bytes, filename=f"qris_dana_{order.id}.png")
        else:
            photo_file = get_qris_qr_image_url(dynamic_qris)

        is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
        order_label = f"#TOPUP-{order.id}" if is_topup else f"#ORD-{order.id}"
        prod_display_name = "Top-Up Saldo Heyalk Store" if is_topup else (html.escape(product.name) if product else "Produk")
        action_note = "mengisi saldo akun Anda" if is_topup else "mengirimkan pesanan"

        amount_str = f"Rp {total_pay_idr:,}".replace(",", ".")
        qris_caption = (
            f"⚡ <b>PEMBAYARAN QRIS OTOMATIS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>No. Pesanan:</b> <code>{order_label}</code>\n"
            f"📦 <b>Produk:</b> {prod_display_name}\n"
            f"💰 <b>Total Tagihan:</b> <b>{amount_str}</b>\n"
            f"⏱️ <b>Batas Waktu:</b> 15 Menit\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<blockquote>📲 <b>CARA BAYAR (SANGAT MUDAH):</b>\n"
            f"1. Scan QRIS di atas dengan m-Banking / E-Wallet apa saja (BCA, Mandiri, BRI, BNI, GoPay, OVO, ShopeePay, DANA).\n"
            f"2. Nominal transfer sudah <b>OTOMATIS TEPAT {amount_str}</b>.\n"
            f"3. Masukkan PIN dan selesaikan pembayaran.\n\n"
            f"⚡ <i>Sistem akan <b>OTOMATIS</b> mendeteksi pembayaran Anda dan langsung {action_note} tanpa perlu konfirmasi manual!</i></blockquote>"
        )

        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Cek Status Pembayaran", callback_data=f"dana_check:{order.id}", style="success"),
            ],
            [
                InlineKeyboardButton(text="📸 Kirim Bukti Manual", callback_data=f"paid:{order.id}", style="primary"),
                InlineKeyboardButton(text="❌ Batalkan", callback_data=f"pay_retry:{order.id}", style="danger"),
            ]
        ])

        try:
            await callback.message.delete()
        except Exception:
            pass

        sent_qris_msg = None
        try:
            sent_qris_msg = await callback.message.answer_photo(
                photo=photo_file,
                caption=qris_caption,
                reply_markup=kb,
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            sent_qris_msg = await callback.message.answer(
                qris_caption,
                reply_markup=kb,
                parse_mode=ParseMode.HTML,
            )
        if sent_qris_msg:
            try:
                c_notes = (await db.get_order(order.id)).notes or ""
                await db.db.execute("UPDATE orders SET notes=? WHERE id=?", (f"{c_notes}|qris_msg_id:{sent_qris_msg.message_id}", order.id))
                await db.db.commit()
            except Exception as e_note:
                logger.debug(f"Could not save qris_msg_id to order notes: {e_note}")
        await callback.answer()
        return
    else:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=payment_confirm_keyboard(order.id, method, lang),
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            await callback.message.answer(
                text,
                reply_markup=payment_confirm_keyboard(order.id, method, lang),
                parse_mode=ParseMode.HTML,
            )

    await callback.answer()


@router.callback_query(F.data.startswith("pay_retry:"))
async def cb_pay_retry(callback: CallbackQuery):
    """Return to payment method selector for pending order."""
    lang = await get_lang(callback.from_user.id)
    order_id = int(callback.data.split(":")[1])
    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    settings = await db.get_payment_settings()
    usd_rate = await get_usd_to_idr_rate(db)

    text = format_payment_selection_message(order, product, usd_rate=usd_rate, lang=lang)
    try:
        await callback.message.delete()
    except Exception:
        pass

    await callback.message.answer(
        text,
        reply_markup=payment_methods_keyboard(order.id, settings, lang=lang),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("midtrans_check:"))
async def cb_midtrans_check(callback: CallbackQuery):
    """Customer manual check status button for Midtrans QRIS transaction."""
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer("Data transaksi tidak valid.", show_alert=True)
        return

    order_id = int(parts[1])
    order_key = parts[2]

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    if order.status == OrderStatus.DELIVERED:
        await callback.answer("✅ Pembayaran terkonfirmasi LUNAS! Produk telah dikirimkan ⚡", show_alert=True)
        return

    settings = await db.get_payment_settings()
    server_key = settings.get("payment_midtrans_server_key", "").strip()
    is_sandbox = settings.get("payment_midtrans_mode", "sandbox").lower() == "sandbox"

    from core.midtrans import MidtransClient
    client = MidtransClient(server_key=server_key, is_sandbox=is_sandbox)
    res = await client.get_transaction_status(order_key)

    if not res:
        await callback.answer("⏳ Pembayaran belum terdeteksi. Silakan selesaikan scan & bayar QRIS di m-Banking/E-Wallet Anda.", show_alert=True)
        return

    tx_status = res.get("transaction_status", "")
    fraud_status = res.get("fraud_status", "")
    is_paid = (tx_status == "settlement") or (tx_status == "capture" and fraud_status in ("accept", ""))

    if is_paid:
        await engine.confirm_payment(order_id)
        await callback.answer("✅ Pembayaran terkonfirmasi LUNAS! Akun/lisensi Anda langsung diproses otomatis ⚡", show_alert=True)
        try:
            await callback.message.delete()
        except Exception:
            pass
    elif tx_status in ("expire", "cancel", "deny"):
        await callback.answer(f"⚠️ Transaksi {tx_status}. Silakan lakukan pemesanan ulang.", show_alert=True)
    else:
        await callback.answer(f"⏳ Status saat ini: {tx_status.upper()}. Harap selesaikan pembayaran di aplikasi m-Banking atau E-Wallet Anda.", show_alert=True)


@router.callback_query(F.data.startswith("tripay_check:"))
async def cb_tripay_check(callback: CallbackQuery):
    """Customer manual check status button for Tripay QRIS transaction."""
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer("Data transaksi tidak valid.", show_alert=True)
        return

    order_id = int(parts[1])
    ref = parts[2]

    settings = await db.get_payment_settings()
    tripay_mcode = settings.get("payment_tripay_merchant_code", "").strip()
    tripay_apikey = settings.get("payment_tripay_api_key", "").strip()
    tripay_privkey = settings.get("payment_tripay_private_key", "").strip()
    is_sandbox = settings.get("payment_tripay_mode", "sandbox").lower() == "sandbox"

    from core.tripay import TripayClient
    client = TripayClient(
        api_key=tripay_apikey,
        private_key=tripay_privkey,
        merchant_code=tripay_mcode,
        is_sandbox=is_sandbox,
    )
    detail = await client.get_transaction_detail(ref)

    if detail and detail.get("status") == "PAID":
        # Process order payment automatically
        await engine.confirm_payment(order_id)
        await callback.answer("✅ Pembayaran terkonfirmasi LUNAS! Akun/lisensi Anda langsung diproses otomatis ⚡", show_alert=True)
        try:
            await callback.message.delete()
        except Exception:
            pass
    else:
        st = detail.get("status", "UNPAID") if detail else "UNPAID"
        if st == "EXPIRED":
            await callback.answer("⚠️ Transaksi ini telah kedaluwarsa. Silakan lakukan pemesanan ulang.", show_alert=True)
        elif st == "FAILED":
            await callback.answer("❌ Transaksi dibatalkan atau gagal.", show_alert=True)
        else:
            await callback.answer("⏳ Pembayaran belum terdeteksi. Silakan selesaikan pembayaran di aplikasi m-Banking atau E-Wallet Anda.", show_alert=True)


@router.callback_query(F.data.startswith("dana_check:"))
async def cb_dana_check_status(callback: CallbackQuery):
    """Customer manual check status button for DANA QRIS transaction."""
    try:
        order_id = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    if order.status == OrderStatus.DELIVERED:
        await callback.answer("✅ Pembayaran Anda telah terverifikasi! Pesanan Anda telah dikirimkan.", show_alert=True)
    elif order.status in (OrderStatus.PAID, OrderStatus.PROCESSING):
        await callback.answer("⚡ Pembayaran terdeteksi! Akun Anda sedang disiapkan dan dikirim sekarang...", show_alert=True)
    else:
        await callback.answer("⏳ Pembayaran belum terdeteksi. Silakan selesaikan pembayaran di aplikasi m-Banking/DANA Anda. Begitu pembayaran masuk, bot langsung mengirim pesanan otomatis.", show_alert=True)


@router.callback_query(F.data.startswith("paid:"))
async def cb_payment_confirm(callback: CallbackQuery):
    """Customer confirms payment — holds order for admin verification and alerts admin bot."""
    lang = await get_lang(callback.from_user.id)
    try:
        order_id = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    if order.status in (OrderStatus.DELIVERED, OrderStatus.REFUNDED, OrderStatus.CANCELLED):
        await callback.answer("Pesanan ini sudah selesai / ditutup.", show_alert=True)
        return

    from core.menu_icons import get_test_mode
    product = await db.get_product(order.product_id)

    # 1. Mode Uji Coba (Sandbox Test Mode) — STRICTLY restricted to ADMIN_USER_ID only!
    if get_test_mode() and callback.from_user.id == ADMIN_USER_ID:
        if engine:
            sample_creds = engine.generate_sample_credentials(product)
            await engine.fulfill_order_manually(order.id, sample_creds)
            try:
                await callback.message.delete()
            except Exception:
                pass
            await callback.answer("🧪 [Test Mode Admin] Pesanan sandbox selesai!", show_alert=True)
            return

    # NEVER auto-deliver or auto-credit on a buyer's self-reported "Saya Sudah Bayar" click!
    # Every manual payment confirmation MUST wait for Admin mutasi check or verified gateway callback.
    await db.update_order_status(order_id, OrderStatus.AWAITING_VERIFICATION)
    order.status = OrderStatus.AWAITING_VERIFICATION

    settings = await db.get_payment_settings()
    usd_rate = await get_usd_to_idr_rate(db)
    price_idr = int(round(order.our_price * usd_rate))

    bank_title = settings.get('payment_bank_name', 'Bank BCA').strip()
    method_name = {
        "qris": "QRIS (Scan Barcode)",
        "dana": "E-Wallet DANA",
        "bank": f"Transfer {bank_title}",
        "balance": "Saldo Akun",
    }.get(order.payment_method, order.payment_method.upper() if order.payment_method else "MANUAL TRANSFER")

    confirm_text = (
        f"⏳ <b>PEMBAYARAN SEDANG DIVERIFIKASI</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🧾 <b>ID Pesanan:</b> <code>ORD-{order_id:06d}</code>\n"
        f"📦 <b>Produk:</b> {html.escape(product.display_name()) if product else f'#{order.product_id}'}\n"
        f"💰 <b>Total Bayar:</b> <code>Rp {price_idr:,}</code> (<code>${order.our_price:.2f}</code>)\n"
        f"💳 <b>Metode:</b> <b>{html.escape(method_name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔍 <b>Status:</b> <i>Menunggu Konfirmasi Admin</i>\n\n"
        f"<blockquote>Pesanan Anda telah masuk antrian verifikasi pembayaran.\n"
        f"Admin Heyalk Store sedang memeriksa mutasi pembayaran Anda. Begitu pembayaran dikonfirmasi, data akun / kunci lisensi akan <b>langsung terkirim otomatis ke chat ini</b> ⚡</blockquote>\n\n"
        f"ℹ️ <i>Butuh konfirmasi instan? Kirim bukti transfer Anda ke admin @heyalkaaaa.</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    ) if lang == "id" else (
        f"⏳ <b>PAYMENT AWAITING VERIFICATION</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🧾 <b>Order ID:</b> <code>ORD-{order_id:06d}</code>\n"
        f"📦 <b>Product:</b> {html.escape(product.display_name()) if product else f'#{order.product_id}'}\n"
        f"💰 <b>Total:</b> <code>${order.our_price:.2f}</code> (~<code>Rp {price_idr:,}</code>)\n"
        f"💳 <b>Method:</b> <b>{html.escape(method_name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔍 <b>Status:</b> <i>Pending Admin Verification</i>\n\n"
        f"<blockquote>Your order has been queued for admin verification.\n"
        f"Once payment is verified, your license credentials will be delivered <b>automatically here</b> ⚡</blockquote>\n\n"
        f"ℹ️ <i>Need fast processing? Contact admin @heyalkaaaa.</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )

    try:
        await callback.message.edit_text(confirm_text, parse_mode=ParseMode.HTML)
    except Exception:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(confirm_text, parse_mode=ParseMode.HTML)

    await callback.answer("✅ Konfirmasi diterima! Menunggu verifikasi mutasi oleh admin.", show_alert=True)

    # ── Notify Admin on Stock Bot with Action Buttons ────────
    if stock_bot and ADMIN_USER_ID:
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        now_str = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")
        buyer_handle = f"@{callback.from_user.username}" if callback.from_user.username else f"{callback.from_user.first_name} (ID: `{callback.from_user.id}`)"
        if order.supplier_id == "topup" or order.product_id == 0:
            topup_alert = (
                f"💳 *PERMINTAAN TOP-UP SALDO MENUNGGU VERIFIKASI!*\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 *ID Transaksi:* `#TOPUP-{order_id:06d}`\n"
                f"👤 *Pembeli:* {buyer_handle}\n"
                f"💰 *Nominal Saldo:* *Rp {price_idr:,}* (`${order.our_price:.2f} USD`)\n"
                f"💳 *Metode:* *{method_name}*\n"
                f"🕒 *Waktu:* {now_str}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 _Periksa mutasi DANA / Rekening Anda. Jika dana sudah masuk, klik tombol di bawah untuk menambahkan saldo pelanggan secara instan:_"
            )
            buttons = [
                [
                    InlineKeyboardButton(
                        text="✅ Setujui & Tambah Saldo",
                        callback_data=f"adm_ord:verify:{order.id}"
                    ),
                    InlineKeyboardButton(
                        text="❌ Tolak Top-Up",
                        callback_data=f"adm_ord:reject:{order.id}"
                    ),
                ]
            ]
            try:
                await stock_bot.send_message(
                    ADMIN_USER_ID,
                    topup_alert,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception as e:
                logger.warning(f"Failed to send topup alert to admin: {e}")
            return

        prod_title = product.display_name() if product else f"Produk #{order.product_id}"

        admin_alert = (
            f"🔔 *ORDER BARU MENUNGGU VERIFIKASI PEMBAYARAN!*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 *ID Pesanan:* `#ORD-{order_id:06d}`\n"
            f"👤 *Pembeli:* {buyer_handle}\n"
            f"📦 *Produk:* *{prod_title}*\n"
            f"🏢 *Supplier:* `{order.supplier_id}`\n"
            f"💰 *Harga Jual:* *${order.our_price:.2f}* (~Rp {price_idr:,})\n"
            f"💸 *Modal Supplier:* *${order.supplier_price:.2f}*\n"
            f"📈 *Estimasi Margin:* *+${order.profit:.2f}*\n"
            f"💳 *Metode Pembayaran:* *{method_name}*\n"
            f"🕒 *Waktu Konfirmasi:* {now_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⚠️ *Perhatian Admin:*\n"
            f"Pastikan mutasi dana sudah masuk ke rekening/e-wallet Anda sebelum memverifikasi!\n"
            f"Jika dana sudah masuk, klik tombol di bawah untuk verifikasi & kirim otomatis:"
        )

        buttons = [
            [
                InlineKeyboardButton(
                    text="✅ Verifikasi & Beli Supplier",
                    callback_data=f"adm_ord:verify:{order.id}"
                ),
                InlineKeyboardButton(
                    text="🧪 Selesaikan Cepat (Test / Manual)",
                    callback_data=f"adm_ord:fulfill_test:{order.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Tolak Pembayaran",
                    callback_data=f"adm_ord:reject:{order.id}"
                ),
            ]
        ]
        if callback.from_user.username:
            buttons[1].append(InlineKeyboardButton(text="💬 Chat Pembeli", url=f"https://t.me/{callback.from_user.username}"))
        else:
            buttons[1].append(InlineKeyboardButton(text="👤 Profil Pembeli", url=f"tg://user?id={callback.from_user.id}"))

        try:
            await stock_bot.send_message(
                ADMIN_USER_ID,
                admin_alert,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                parse_mode=ParseMode.MARKDOWN,
            )
        except Exception as e:
            logger.error(f"Failed to send admin verification alert to stock bot: {e}")


@router.callback_query(F.data.startswith("cancel:"))
async def cb_cancel_order(callback: CallbackQuery):
    """Cancel pending order and return customer to product detail screen."""
    lang = await get_lang(callback.from_user.id)
    order_id = int(callback.data.split(":")[1])
    order = await db.get_order(order_id)
    await engine.cancel_order(order_id, reason="Customer cancelled")
    await callback.answer("Pesanan dibatalkan.", show_alert=False)

    if order:
        if order.supplier_id == "topup" or order.product_id == 0:
            cancel_msg = "❌ <b>Top-Up Saldo Dibatalkan.</b>\nSaldo dompet Anda tidak berubah." if lang == "id" else "❌ <b>Top-Up Cancelled.</b>\nYour wallet balance has not changed."
            settings = await db.get_payment_settings()
            admin_u = settings.get("admin_contact_username", "heyalkaaaa").lstrip("@")
            cancel_kb = balance_keyboard(lang, admin_username=admin_u)
            if callback.message.photo:
                try:
                    await callback.message.delete()
                except Exception:
                    pass
                await callback.message.answer(cancel_msg, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
            else:
                try:
                    await callback.message.edit_text(cancel_msg, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
                except Exception:
                    await callback.message.answer(cancel_msg, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
            return

        product = await db.get_product(order.product_id)
        if product:
            from core.currency import get_usd_to_idr_rate
            usd_rate = await get_usd_to_idr_rate(db)
            detail_text = format_product_detail(product, lang, usd_rate=usd_rate)
            reply_markup = product_detail_keyboard(product, lang, usd_rate=usd_rate)

            # If previous message was a photo (like dynamic QRIS), delete it first
            if callback.message.photo:
                try:
                    await callback.message.delete()
                except Exception:
                    pass
                await callback.message.answer(
                    detail_text,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                )
                return
            else:
                try:
                    await callback.message.edit_text(
                        detail_text,
                        reply_markup=reply_markup,
                        parse_mode=ParseMode.HTML,
                    )
                    return
                except Exception as e:
                    logger.debug(f"Edit product detail on cancel notice: {e}")
                    await callback.message.answer(
                        detail_text,
                        reply_markup=reply_markup,
                        parse_mode=ParseMode.HTML,
                    )
                    return

    # Fallback to main menu if order or product is not available
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(callback.from_user.id)
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    username = f"@{callback.from_user.username}" if callback.from_user.username else first_name
    welcome_text = format_welcome_message(lang, name=first_name, username=username)
    welcome_kb = await get_user_main_menu_keyboard(callback.from_user.id, lang, balance, usd_rate=usd_rate)

    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            welcome_text,
            reply_markup=welcome_kb,
            parse_mode=ParseMode.HTML,
        )
    else:
        try:
            await callback.message.edit_text(
                welcome_text,
                reply_markup=welcome_kb,
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            await callback.message.answer(
                welcome_text,
                reply_markup=welcome_kb,
                parse_mode=ParseMode.HTML,
            )


@router.callback_query(F.data.startswith("fjoin:"))
async def cb_force_join_actions(callback: CallbackQuery):
    """Handle Force-Join Gate verification & language switching callbacks."""
    uid = callback.from_user.id
    parts = callback.data.split(":", 2)
    sub = parts[1] if len(parts) > 1 else "verify"
    arg = parts[2] if len(parts) > 2 else ""

    if sub == "lang":
        new_lang = "en" if arg == "en" else "id"
        _LANG_CACHE[uid] = new_lang
        try:
            await db.set_customer_language(uid, new_lang)
        except Exception:
            pass
        cfg = await get_channel_gate_config(db)
        first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
        gate_text, gate_kb = build_force_join_prompt(
            cfg,
            first_name=first_name,
            lang=new_lang,
            payload=peek_pending_start_payload(uid),
        )
        try:
            await callback.message.edit_text(gate_text, reply_markup=gate_kb, parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await callback.answer(
            "✅ Bahasa diubah ke Indonesia 🇮🇩" if new_lang == "id" else "✅ Language set to English 🇬🇧",
            show_alert=False,
        )
        return

    # Verify fresh membership from Telegram API (bypass 60s TTL cache)
    lang = await get_lang(uid)
    allowed, _, cfg = await check_channel_membership(
        uid,
        db,
        order_bot=callback.bot,
        stock_bot=stock_bot,
        bypass_cache=True,
        admin_user_id=ADMIN_USER_ID,
    )

    if not allowed:
        ch_title = cfg.get("channel_title") or DEFAULT_CHANNEL_TITLE
        if lang == "en":
            alert_msg = (
                f"⚠️ You haven't joined '{ch_title}' yet!\n\n"
                "1️⃣ Tap '📢 Join Channel' first.\n"
                "2️⃣ Join the channel in Telegram.\n"
                "3️⃣ Come back here and tap Verify again."
            )
        else:
            alert_msg = (
                f"⚠️ Kamu belum terdeteksi bergabung di '{ch_title}'!\n\n"
                "1️⃣ Klik tombol '📢 Gabung Channel' terlebih dahulu.\n"
                "2️⃣ Tekan Join / Gabung di dalam channel.\n"
                "3️⃣ Kembali ke bot ini lalu tekan Verifikasi lagi."
            )
        await callback.answer(alert_msg, show_alert=True)
        return

    # Verified! Record customer & analytics
    first_name = callback.from_user.first_name or callback.from_user.full_name or "Sobat"
    username_clean = callback.from_user.username or ""
    await db.upsert_customer(Customer(
        id=uid,
        username=username_clean,
        first_name=callback.from_user.first_name or "",
        lang=lang,
    ))
    await mark_user_verified_in_db(db, uid, username=username_clean, first_name=first_name)

    try:
        from core.interaction_tracker import tracker
        asyncio.create_task(tracker.record(
            user_id=uid,
            username=username_clean,
            first_name=first_name,
            event_type="callback",
            raw="fjoin:verified",
        ))
    except Exception:
        pass

    await callback.answer(
        "✅ Verifikasi berhasil! Selamat datang di HeyAlk Store ⚡"
        if lang != "en"
        else "✅ Verification successful! Welcome to HeyAlk Store ⚡",
        show_alert=False,
    )

    try:
        await callback.message.delete()
    except Exception:
        pass

    payload = (arg or pop_pending_start_payload(uid)).strip()
    pop_pending_start_payload(uid)

    # Restore deep link destination seamlessly if user originally arrived via ?start=...
    if payload:
        low_p = payload.lower()
        if low_p in ("canva", "claim_canva", "promo", "canva_free", "canvapro"):
            text, kb = await render_canva_claim_view(
                uid, first_name, lang, username=username_clean, bot=callback.bot
            )
            await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return
        if low_p in ("capcut", "claim_capcut", "capcut_free", "capcutpro"):
            text, kb = await render_capcut_claim_view(
                uid, first_name, lang, username=username_clean, bot=callback.bot
            )
            await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return
        if low_p in ("favorites", "favorit", "fav", "terlaris"):
            class _FakeCb:
                def __init__(self, msg, user, bot_inst):
                    self.message = msg
                    self.from_user = user
                    self.bot = bot_inst
                async def answer(self, *args, **kwargs):
                    return None
            await cb_favorites(_FakeCb(callback.message, callback.from_user, callback.bot))
            return
        if low_p.startswith("prod_"):
            try:
                p_id = int(low_p.replace("prod_", ""))
                prod = await db.get_product(p_id)
                if prod:
                    usd_rate = await get_usd_to_idr_rate(db)
                    await callback.message.answer(
                        format_product_detail(prod, lang, usd_rate=usd_rate),
                        reply_markup=product_detail_keyboard(prod, lang, usd_rate=usd_rate),
                        parse_mode=ParseMode.HTML,
                    )
                    return
            except Exception as e:
                logger.warning(f"Error restoring product deep link after fjoin: {e}")

    # Direct post-verification celebration + Free Promo highlight & Full Store Menu (Option A3)
    usd_rate = await get_usd_to_idr_rate(db)
    balance = await get_user_balance(uid)
    uname_disp = f"@{username_clean}" if username_clean else first_name
    main_kb = await get_user_main_menu_keyboard(uid, lang, balance, usd_rate=usd_rate)

    welcome_bonus_on = cfg.get("welcome_bonus", True)
    canva_cfg = await db.get_canva_promo_settings()
    capcut_cfg = await db.get_capcut_promo_settings()
    has_claimed_canva = await db.has_user_claimed_promo(uid, "canva_pro")
    has_claimed_capcut = await db.has_user_claimed_promo(uid, "capcut_pro")
    show_promo_highlight = (
        welcome_bonus_on
        and (
            (canva_cfg.get("enabled", "1") == "1" and not has_claimed_canva)
            or (capcut_cfg.get("enabled", "1") == "1" and not has_claimed_capcut)
        )
    )

    if show_promo_highlight:
        if lang == "en":
            welcome_text = (
                f"🎉 <b>VERIFICATION SUCCESSFUL — FULL ACCESS UNLOCKED!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Welcome <b>{html.escape(first_name)}</b>! Thank you for joining "
                f"<b>{html.escape(cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE)}</b>.\n\n"
                f"🎁 <b>Member Welcome Bonus Ready to Claim:</b>\n"
                f"You can immediately claim <b>Free Canva Pro / CapCut Pro</b> or browse our 24/7 digital catalog below! ⚡"
            )
        else:
            welcome_text = (
                f"🎉 <b>VERIFIKASI BERHASIL — AKSES PENUH TERBUKA!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Selamat datang <b>{html.escape(first_name)}</b>! Terima kasih telah bergabung di "
                f"<b>{html.escape(cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE)}</b>.\n\n"
                f"🎁 <b>Hadiah Member Siap Diklaim:</b>\n"
                f"Kamu bisa langsung klaim <b>Canva Pro / CapCut Pro Gratis</b> lewat tombol promo di bawah, "
                f"atau jelajahi katalog akun premium siap kirim instan 24/7! ⚡"
            )
    else:
        welcome_text = (
            f"✅ <b>VERIFIKASI CHANNEL BERHASIL!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{format_welcome_message(lang, name=first_name, username=uname_disp)}"
        )

    await callback.message.answer(welcome_text, reply_markup=main_kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    """Silent callback for cosmetic pills."""
    await callback.answer()


@router.chat_member()
async def on_channel_member_status_changed(event: ChatMemberUpdated):
    """Immediately invalidate cache when a member leaves or gets removed from the Store Channel."""
    if not db or not event.chat or event.chat.type not in ("channel", "supergroup"):
        return
    try:
        cfg = await get_channel_gate_config(db)
        target = cfg.get("channel_target")
        if not target:
            return
        chat_matches = str(event.chat.id) == str(target) or (
            event.chat.username and f"@{event.chat.username.lower()}" == str(target).lower()
        )
        if not chat_matches:
            return
        old_st = str(getattr(event.old_chat_member, "status", "")).lower()
        if "." in old_st:
            old_st = old_st.split(".")[-1]
        new_st = str(getattr(event.new_chat_member, "status", "")).lower()
        if "." in new_st:
            new_st = new_st.split(".")[-1]
        member_user = getattr(event.new_chat_member, "user", None)
        uid = getattr(member_user, "id", None)
        if uid and new_st in ("left", "kicked"):
            invalidate_user_verification(uid)
            logger.debug(f"Invalidated force-join cache for user {uid} after status={new_st}")
        elif uid and old_st in ("left", "kicked") and new_st in ("member", "administrator", "creator"):
            if not getattr(member_user, "is_bot", False):
                invalidate_user_verification(uid)
                asyncio.create_task(notify_admin_new_channel_member(
                    member_user,
                    event.chat,
                    bot_stock=stock_bot,
                ))
    except Exception:
        pass


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_ADMIN))
async def on_bot_added_as_admin_to_channel(event: ChatMemberUpdated):
    """
    Automatically triggered when @heyalkstore_bot is added as Administrator to any Telegram Channel or Group.
    Captures chat ID, name, invite link, enables Force-Join, and alerts the admin.
    """
    chat = event.chat
    if chat.type in ("channel", "supergroup"):
        ch_id = str(chat.id)
        ch_title = chat.title or DEFAULT_CHANNEL_TITLE
        ch_user = f"@{chat.username}" if chat.username else ch_id

        await db.set_setting("payment_store_channel", ch_id)
        await db.set_setting("store_channel_title", ch_title)
        await db.set_setting("force_join_enabled", "1")
        invite_link = await ensure_channel_invite_link(
            db, chat.id, order_bot=event.bot, stock_bot=stock_bot
        )
        from core.channel_gate import clear_verification_cache
        clear_verification_cache()

        logger.info(
            f"Store Bot added as Admin to {chat.type} '{ch_title}' ({ch_id}). "
            f"Force-Join enabled; invite_link={invite_link}"
        )

        if (stock_bot or event.bot) and ADMIN_USER_ID:
            sender = stock_bot or event.bot
            stock_uname = await get_bot_username(stock_bot, "heyalk_bot")
            link_disp = invite_link or "(Gunakan tombol Cek Kesehatan di Bot Utama)"
            try:
                alert_text = (
                    f"🎉 <b>BOT STORE BERHASIL TERHUBUNG KE CHANNEL!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📢 <b>Nama Saluran:</b> {html.escape(ch_title)}\n"
                    f"🆔 <b>ID Channel:</b> <code>{ch_id}</code>\n"
                    f"🔗 <b>Username/Ref:</b> <code>{html.escape(ch_user)}</code>\n"
                    f"🎟️ <b>Link Invite User:</b> <code>{html.escape(link_disp)}</code>\n"
                    f"🔒 <b>Wajib Join (Force-Join):</b> 🟢 <b>AKTIF OTOMATIS</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 Pastikan <b>Bot Utama (@{html.escape(stock_uname)})</b> juga diangkat menjadi "
                    f"Administrator channel ini agar siaran &amp; pin pengumuman berjalan lancar!"
                )
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔗 +Admin Bot Utama (1-Klik)", url=build_admin_deep_link(stock_uname))],
                    [InlineKeyboardButton(text="📌 Post & Pin Sambutan Channel", callback_data="bc:post_welcome_pin")],
                    [InlineKeyboardButton(text="📢 Buka Panel Channel & Siaran", callback_data="adm:broadcast_prompt")],
                ])
                await sender.send_message(ADMIN_USER_ID, alert_text, reply_markup=kb, parse_mode=ParseMode.HTML)
            except Exception as e:
                logger.debug(f"Could not alert admin about channel binding: {e}")


@router.channel_post()
async def on_store_bot_channel_post_autobind(message: Message):
    """Fallback auto-bind when a message is posted in a channel while Bot Store is already Admin."""
    if not db or not message.chat or message.chat.type != "channel":
        return
    try:
        cfg = await get_channel_gate_config(db)
        if cfg.get("is_configured"):
            return
        ch_id = str(message.chat.id)
        ch_title = message.chat.title or DEFAULT_CHANNEL_TITLE
        ch_user = f"@{message.chat.username}" if message.chat.username else ch_id
        await db.set_setting("payment_store_channel", ch_id)
        await db.set_setting("store_channel_title", ch_title)
        await db.set_setting("force_join_enabled", "1")
        invite_link = await ensure_channel_invite_link(
            db, message.chat.id, order_bot=message.bot, stock_bot=stock_bot
        )
        clear_verification_cache()
        logger.info(f"Store Bot auto-bound channel via channel_post: '{ch_title}' ({ch_id})")
        sender = stock_bot or message.bot
        if sender and ADMIN_USER_ID:
            await sender.send_message(
                ADMIN_USER_ID,
                (
                    f"🎉 <b>CHANNEL TERDETEKSI OTOMATIS DARI POSTINGAN!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📢 <b>Nama:</b> {html.escape(ch_title)}\n"
                    f"🆔 <b>ID Channel:</b> <code>{ch_id}</code>\n"
                    f"🔗 <b>Username/Ref:</b> <code>{html.escape(ch_user)}</code>\n"
                    f"🎟️ <b>Link Invite:</b> <code>{html.escape(invite_link or '-')}</code>\n"
                    f"🔒 <b>Force-Join Gate:</b> 🟢 <b>AKTIF</b>"
                ),
                parse_mode=ParseMode.HTML,
            )
    except Exception as e:
        logger.debug(f"channel_post auto-bind error (order_bot): {e}")
