"""
Stock Bot & Admin Dashboard Handlers — Controls suppliers, monitoring, and alerts.
Supports adding any supplier channel/bot with the simplest possible method.
"""
import re
import math
import json
import logging
import html
from datetime import datetime
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, ChatMemberUpdated, InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.filters import Command, CommandStart
from aiogram.filters.chat_member_updated import ChatMemberUpdatedFilter, IS_ADMIN
from aiogram.enums import ParseMode
from core.channel_gate import (
    DEFAULT_CHANNEL_BIO,
    DEFAULT_CHANNEL_TITLE,
    build_admin_deep_link,
    build_auto_stock_promo_broadcast,
    build_welcome_pin_broadcast,
    clear_verification_cache,
    ensure_channel_invite_link,
    get_bot_username,
    get_channel_gate_config,
    get_promo_cta_flags,
    is_channel_configured,
    probe_channel_bot_health,
    resolve_store_bot_username,
    send_rich_channel_broadcast,
    validate_channel_input,
)

from core.database import Database
from core.orchestrator import Orchestrator
from core.models import Supplier, Product, SupplierStatus, OrderStatus
from bots.stock_bot.keyboards import (
    admin_main_menu_keyboard, supplier_list_keyboard,
    supplier_detail_keyboard, supplier_delete_confirm_keyboard,
    back_to_admin_menu_keyboard, admin_product_list_keyboard,
    admin_product_detail_keyboard, admin_balance_screen_keyboard,
    admin_payment_settings_keyboard, admin_pending_orders_keyboard,
    admin_order_detail_keyboard, admin_order_history_keyboard,
    admin_menu_icons_keyboard, admin_default_desc_keyboard,
    admin_customization_keyboard, admin_edit_desc_keyboard,
    admin_edit_feat_keyboard, admin_sync_interval_keyboard,
    admin_reorder_keyboard, admin_product_toggle_keyboard,
)
from bots.common.formatters import format_stock_update, format_balance_alert
from core.sync import (
    perform_multi_supplier_sync,
    get_last_sync_time_str,
    get_or_load_last_sync_str,
    get_global_auto_sync,
)
from core.menu_icons import (
    format_tg_emoji, safe_telegram_html, clean_button_text,
    get_icon, invalidate_icons_cache, set_welcome_text,
    get_welcome_text, DEFAULT_ICONS, load_menu_icons,
)

from config.settings import ADMIN_USER_ID, load_suppliers, save_suppliers

logger = logging.getLogger("dropship.stock_bot")

router = Router()
db: Database = None
orchestrator: Orchestrator = None
digitalcore_client = None
prime_client = None
blaze_client = None
nexvora_client = None
nanolaroma_client = None
order_bot: Bot = None
engine = None
admin_pending_input: dict[int, dict] = {}


def setup(database: Database, orch: Orchestrator, d_client=None, p_client=None,
          blaze_c=None, nexvora_c=None, nanolaroma_c=None, o_bot: Bot = None, order_engine=None):
    global db, orchestrator, digitalcore_client, prime_client, blaze_client, nexvora_client, nanolaroma_client, order_bot, engine
    db = database
    orchestrator = orch
    digitalcore_client = d_client
    prime_client = p_client
    blaze_client = blaze_c
    nexvora_client = nexvora_c
    nanolaroma_client = nanolaroma_c
    order_bot = o_bot
    engine = order_engine


def _format_sync_summary_html(stats: dict, title: str = "SINKRONISASI 5 SUPPLIER SELESAI!") -> str:
    """Format multi-supplier sync summary with all 5 suppliers and new product highlights."""
    total = stats.get("total", 0)
    dc = stats.get("dc", 0)
    prime = stats.get("prime", 0)
    blaze = stats.get("blaze", 0)
    nexvora = stats.get("nexvora", 0)
    nanolaroma = stats.get("nanolaroma", 0)
    dc_bal = stats.get("dc_bal", 0.0)
    prime_bal = stats.get("prime_bal", 0.0)
    blaze_bal = stats.get("blaze_bal", 0.0)
    nexvora_bal = stats.get("nexvora_bal", 0.0)
    nanolaroma_bal = stats.get("nanolaroma_bal", 0.0)
    restocked = stats.get("restocked", 0)
    changes = stats.get("changes", 0)
    new_prods = stats.get("new_products", [])
    new_cnt = stats.get("new_products_count", len(new_prods))

    lines = [
        f"✅ <b>{html.escape(title)}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📦 <b>Total Produk Tersinkron:</b> <b>{total} produk</b>",
        f"• ⚡ DigitalCore: <b>{dc} produk</b> (Saldo: ${dc_bal:.2f})",
        f"• 💎 Prime Digital: <b>{prime} produk</b> (Saldo: ${prime_bal:.2f})",
        f"• 🔥 Blaze OTT: <b>{blaze} produk</b> (Saldo: ${blaze_bal:.2f})",
        f"• 🌐 Nexvora Digital: <b>{nexvora} produk</b> (Saldo: ${nexvora_bal:.2f})",
        f"• 🌸 Nanolaroma Store: <b>{nanolaroma} produk</b> (Saldo: ${nanolaroma_bal:.2f})",
        "",
        f"🔄 <b>Perubahan Stok:</b> {changes} item ({restocked} restock)",
    ]
    if new_cnt > 0:
        lines.append(f"🆕 <b>Produk Baru Masuk (Otomatis ke Slot #1 Hal Utama):</b> <b>{new_cnt} item</b>")
        for np_item in new_prods[:5]:
            lines.append(f"   ➕ {html.escape(str(np_item.get('name', '')))} (Stok: {np_item.get('stock', 0)})")
        if new_cnt > 5:
            lines.append(f"   <i>...dan {new_cnt - 5} produk baru lainnya</i>")

    lines.extend([
        f"🕐 <b>Waktu:</b> {html.escape(str(stats.get('timestamp', '-')))}",
        "━━━━━━━━━━━━━━━━━━━━",
        "💡 <i>Katalog Store Bot (@heyalkstore_bot) sudah diperbarui otomatis.</i>",
    ])
    return "\n".join(lines)


async def _build_reorder_view(page: int = 0, notice: str = "", mode: str = "move") -> tuple[str, InlineKeyboardMarkup]:
    """Build interactive numbered catalog reorder & quick-disable view (10 products per page)."""
    all_prods = await db.get_all_products(enabled_only=False)
    prods = [p for p in all_prods if p.enabled]
    disabled_count = len(all_prods) - len(prods)
    per_page = 10
    total = len(prods)
    total_pages = max(1, math.ceil(total / per_page))
    page = max(0, min(page, total_pages - 1))
    start = page * per_page
    end = start + per_page
    page_prods = prods[start:end]

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    lines = []
    if notice:
        lines.append(notice)
        lines.append("")

    if mode == "toggle":
        title_hdr = f"⏸️ <b>NONAKTIFKAN PRODUK KATALOG (HALAMAN {page + 1} / {total_pages})</b>"
    elif mode == "swap":
        title_hdr = f"🔄 <b>TUKAR POSISI PRODUK (SWAP) (HALAMAN {page + 1} / {total_pages})</b>"
    else:
        title_hdr = f"📥 <b>SISIPKAN &amp; GESER URUTAN KATALOG (HALAMAN {page + 1} / {total_pages})</b>"
    lines.extend([
        title_hdr,
        f"<i>Menampilkan Slot #{start + 1 if total else 0} – #{min(end, total)} dari {total} aktif ({disabled_count} nonaktif)</i>",
        "━━━━━━━━━━━━━━━━━━━━",
    ])

    for i, p in enumerate(page_prods):
        slot_num = start + i + 1
        dur = f" • {html.escape(p.duration)}" if p.duration else ""
        price_idr = int(math.ceil(p.our_price * usd_rate / 1000.0) * 1000) if p.our_price > 0 else 0
        price_str = f"Rp {price_idr:,}".replace(",", ".")
        stk_tag = f"[{p.stock}]" if p.stock > 0 else "[Habis]"
        lines.append(f"<b>#{slot_num}</b> {p.emoji or '📦'} <b>{html.escape(p.name)}{dur}</b> — {price_str} <code>{stk_tag}</code>")

    if mode == "toggle":
        lines.extend([
            "━━━━━━━━━━━━━━━━━━━━",
            "💡 <b>Mode Nonaktifkan Cepat Aktif:</b>",
            "• Ketuk tombol <b>[ ⏸️ #.. ]</b> di bawah untuk langsung menyembunyikan produk dari Store Bot.",
            "• Ketuk <b>[ ⚪ Nonaktif ]</b> atau kirim <code>/aktif</code> untuk menyalakan kembali.",
        ])
    elif mode == "swap":
        lines.extend([
            "━━━━━━━━━━━━━━━━━━━━",
            "💡 <b>Mode Tukar Posisi (Swap 1-Lawan-1) Aktif:</b>",
            "1️⃣ Ketuk <b>[ 🔄 #.. ]</b> untuk memilih produk, lalu ketik slot lawan tukar.",
            "2️⃣ Atau ketik langsung: <code>15 tukar 1</code> — hanya 2 produk bertukar posisi (produk lain tidak bergeser!).",
            "3️⃣ Ingin geser turun berurutan? Tekan <b>[ 📥 Sisipkan/Turun ]</b> atau ketik <code>15 ke 1</code>.",
        ])
    else:
        lines.extend([
            "━━━━━━━━━━━━━━━━━━━━",
            "💡 <b>Mode Sisipkan &amp; Geser Turun Aktif:</b>",
            "1️⃣ Klik tombol nomor slot <b>[ #.. ]</b>, lalu ketik angka urutan barunya (produk lama otomatis turun).",
            "2️⃣ Ketik cepat: <code>15 ke 1</code> (sisipkan) • <code>15 tukar 1</code> (tukar langsung) • <code>/nonaktif 15</code>.",
            "3️⃣ Atau pilih <b>[ 🔄 Tukar Posisi ]</b> / <b>[ ⏸️ Nonaktifkan Cepat ]</b> di bawah!",
        ])

    kb = admin_reorder_keyboard(prods, page=page, per_page=per_page, mode=mode, disabled_count=disabled_count)
    return "\n".join(lines), kb


async def _build_product_toggle_view(
    filt: str = "active",
    page: int = 0,
    notice: str = "",
) -> tuple[str, InlineKeyboardMarkup]:
    """Build 1-tap enable/disable product management view filtered by active or disabled status."""
    all_prods = await db.get_all_products(enabled_only=False)
    active_prods = [p for p in all_prods if p.enabled]
    off_prods = [p for p in all_prods if not p.enabled]

    if filt == "off":
        items = [(None, p) for p in off_prods]
        section_title = "⚪ <b>DAFTAR PRODUK NONAKTIF (TERSEMBUNYI)</b>"
        hint = "Ketuk produk ⚪ di bawah untuk <b>MENGAKTIFKAN KEMBALI</b> ke Store Bot."
    else:
        filt = "active"
        items = [(idx + 1, p) for idx, p in enumerate(active_prods)]
        section_title = "🟢 <b>DAFTAR PRODUK AKTIF DI STORE</b>"
        hint = "Ketuk produk 🟢 di bawah untuk <b>MENONAKTIFKAN (Sembunyikan)</b> dari Store Bot."

    per_page = 10
    total = len(items)
    total_pages = max(1, math.ceil(total / per_page))
    page = max(0, min(page, total_pages - 1))

    lines = []
    if notice:
        lines.append(notice)
        lines.append("")

    lines.extend([
        f"{section_title} (Hal. {page + 1}/{total_pages})",
        f"<i>🟢 Aktif: {len(active_prods)} produk | ⚪ Nonaktif: {len(off_prods)} produk</i>",
        "━━━━━━━━━━━━━━━━━━━━",
        hint,
        "💡 <i>Perintah cepat:</i> <code>/nonaktif 12</code> · <code>/nonaktif nama</code> · <code>/aktif nama</code>",
    ])
    kb = admin_product_toggle_keyboard(
        items,
        filt=filt,
        page=page,
        per_page=per_page,
        active_count=len(active_prods),
        off_count=len(off_prods),
    )
    return "\n".join(lines), kb


async def _execute_move_by_slots(from_pos: int, to_pos: int) -> tuple[bool, str, InlineKeyboardMarkup]:
    """Move product currently at 1-based catalog slot from_pos to to_pos."""
    prods = await db.get_all_products(enabled_only=True)
    total = len(prods)
    if total == 0:
        return False, "❌ Katalog produk masih kosong.", back_to_admin_menu_keyboard()
    if from_pos < 1 or from_pos > total:
        return False, f"❌ Nomor asal <b>#{from_pos}</b> tidak valid (rentang tersedia: <code>1 s/d {total}</code>).", back_to_admin_menu_keyboard()

    prod = prods[from_pos - 1]
    ok, old_pos, new_pos = await db.move_product_position(prod.id, to_pos)
    if not ok:
        return False, "❌ Gagal memindahkan posisi produk.", back_to_admin_menu_keyboard()

    dur = f" ({html.escape(prod.duration)})" if prod.duration else ""
    new_page = max(0, (new_pos - 1) // 10)
    notice = (
        f"✅ <b>PRODUK DISISIPKAN (LAINNYA BERGESER TURUN)!</b>\n"
        f"📦 <b>{prod.emoji or '📦'} {html.escape(prod.name)}{dur}</b>\n"
        f"📍 Posisi: <b>Slot #{old_pos}</b> ➡️ <b>Slot #{new_pos}</b> (Halaman {new_page + 1})"
    )
    text, kb = await _build_reorder_view(page=new_page, notice=notice, mode="move")
    return True, text, kb


async def _execute_swap_by_slots(pos_a: int, pos_b: int) -> tuple[bool, str, InlineKeyboardMarkup]:
    """Swap positions directly between two 1-based catalog slots without shifting others."""
    prods = await db.get_all_products(enabled_only=True)
    total = len(prods)
    if total == 0:
        return False, "❌ Katalog produk masih kosong.", back_to_admin_menu_keyboard()
    if pos_a < 1 or pos_a > total or pos_b < 1 or pos_b > total:
        return False, f"❌ Nomor slot tidak valid (rentang tersedia: <code>1 s/d {total}</code>).", back_to_admin_menu_keyboard()

    prod_a = prods[pos_a - 1]
    prod_b = prods[pos_b - 1]
    ok, real_a, real_b = await db.swap_product_positions(prod_a.id, prod_b.id)
    if not ok:
        return False, "❌ Gagal menukar posisi produk.", back_to_admin_menu_keyboard()

    target_page = max(0, (real_b - 1) // 10)
    notice = (
        f"🔄 <b>POSISI PRODUK BERHASIL DITUKAR (SWAP)!</b>\n"
        f"• Slot <b>#{real_b}</b> ⬅️ {prod_a.emoji or '📦'} <b>{html.escape(prod_a.name)}</b>\n"
        f"• Slot <b>#{real_a}</b> ⬅️ {prod_b.emoji or '📦'} <b>{html.escape(prod_b.name)}</b>\n"
        f"✨ <i>Produk lain tetap pada urutannya masing-masing.</i>"
    )
    text, kb = await _build_reorder_view(page=target_page, notice=notice, mode="swap")
    return True, text, kb


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_USER_ID


@router.callback_query.outer_middleware()
async def fast_callback_ack_middleware(handler, event: CallbackQuery, data):
    """
    Instantly acknowledge callback query to Telegram server within 10ms.
    Eliminates the 'updating' lag header and loading spinner on Telegram mobile/desktop.
    """
    if not (event.data and (event.data.startswith("topup:") or event.data.startswith("set_lang:"))):
        try:
            await event.answer()
        except Exception:
            pass
    return await handler(event, data)


def _clean_bot_username(raw: str) -> str:
    """Clean raw input to standard @username."""
    s = raw.strip()
    # Handle t.me/username or https://t.me/username
    if "t.me/" in s:
        s = s.split("t.me/")[-1].split("/")[0].split("?")[0]
    s = s.lstrip("@").strip()
    return f"@{s}" if s else ""


def _generate_supplier_id(username: str) -> str:
    """Generate unique slug ID from username."""
    clean = re.sub(r'[^a-zA-Z0-9_]', '', username.lstrip("@")).lower()
    return f"sup_{clean}"


# ── Commands ───────────────────────────────────────────────

async def _build_admin_overview_text() -> tuple[str, int, int]:
    products = await db.get_all_products(enabled_only=False)
    suppliers = await db.get_all_suppliers()
    stats = await db.get_revenue_stats(30)
    in_stock = len([p for p in products if p.stock > 0 and p.enabled])
    pending_orders = await db.get_pending_orders(limit=50)
    pending_count = len(pending_orders)
    sync_interval_sec = int(await db.get_setting("auto_sync_interval", "300"))
    sync_interval_min = max(1, sync_interval_sec // 60)

    dc_bal = "$0.00"
    prime_bal = "$0.00"
    for s in suppliers:
        if s.id == "digitalcore":
            dc_bal = f"${s.deposit_balance:.2f}"
        elif s.id in ("prime_digital", "prime"):
            prime_bal = f"${s.deposit_balance:.2f}"

    last_sync_str = await get_or_load_last_sync_str(db)

    text = (
        "👋 *PANEL KONTROL & ORCHESTRATOR HEYALK STORE*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📊 *Status:* 🟢 Online 24/7 (Multi-Supplier Live)\n"
        f"⏱️ *Timer Sync:* 🟢 Otomatis Tiap {sync_interval_min} Menit (Aktif)\n"
        f"🕒 *Sinkron Terakhir:* `{last_sync_str}`\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 *Katalog Toko:* {len(products)} produk ({in_stock} aktif ready)\n"
        f"🏢 *Mitra Supplier:* {len(suppliers)} channel / bot\n"
        f"⏳ *Order Menunggu Konfirmasi:* *{pending_count} pesanan*\n"
        f"💰 *Omset Penjualan (30 Hari):* ${stats.get('total_revenue', 0):.2f}\n"
        f"📈 *Estimasi Keuntungan:* +${stats.get('total_profit', 0):.2f}\n"
        f"⚡ *Upstream DigitalCore:* `{dc_bal}` (@DCoreStoreBot)\n"
        f"💎 *Upstream Prime Digital:* `{prime_bal}` (@PrimeDigitalAI)\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pilih menu interaktif di bawah untuk mengelola toko, stok, dan pembayaran:"
    )
    return text, pending_count, sync_interval_min


@router.message(CommandStart())
async def cmd_start(message: Message):
    """Admin dashboard start menu for Bot Utama."""
    if not is_admin(message.from_user.id):
        # Non-admin user who lands on Bot Utama should be politely guided to the real Bot Store
        from core.channel_gate import resolve_store_bot_username
        store_uname = await resolve_store_bot_username(db, order_bot, default="heyalkstore_bot")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🛍️ Buka Toko Resmi (Heyalk Store)", url=f"https://t.me/{store_uname}")],
            [InlineKeyboardButton(text="📢 Channel Stok & Promo", url="https://t.me/heyalkstorepromo")],
        ])
        await message.answer(
            f"👑 <b>HEYALK STORE — BOT PUSAT KONTROL ADMIN</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Halo <b>{html.escape(message.from_user.first_name or 'Kak')}</b>!\n"
            f"Bot ini (@{await get_bot_username(message.bot, 'heyalk_bot')}) adalah bot khusus Administrator untuk operasional & stok.\n\n"
            f"Untuk berbelanja produk digital, klaim promo gratis, cek saldo, atau bertransaksi 24/7 otomatis, silakan buka <b>Bot Toko Resmi</b> kami:\n\n"
            f"👉 <a href=\"https://t.me/{store_uname}\"><b>@{store_uname}</b></a>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )
        return

    last_sync_str = await get_or_load_last_sync_str(db)
    text, pending_count, sync_interval_min = await _build_admin_overview_text()
    await message.answer(
        text,
        reply_markup=admin_main_menu_keyboard(
            last_sync_time=last_sync_str,
            pending_orders_count=pending_count,
            sync_interval_min=sync_interval_min,
        ),
        parse_mode=ParseMode.MARKDOWN,
    )


async def _run_sync_with_channel_dispatch(bot_inst: Bot | None = None) -> dict:
    """Run multi-supplier sync and immediately flush stock & new-product alerts to Channel Information."""
    from core.stock_batcher import stock_batch_manager
    from core.channel_gate import broadcast_new_products_to_channel

    async def _on_stock_change(changes: list[dict]):
        if changes:
            stock_batch_manager.add_changes(changes)
            await stock_batch_manager.dispatch_batch(force=True)

    async def _on_new_products(new_products: list[dict]):
        if new_products:
            try:
                await broadcast_new_products_to_channel(
                    db, new_products, order_bot=order_bot, stock_bot=bot_inst
                )
            except Exception as np_err:
                logger.warning(f"Manual sync new products channel broadcast error: {np_err}")

    stats = await perform_multi_supplier_sync(
        db,
        digitalcore_client,
        prime_client,
        blaze_client=blaze_client,
        nexvora_client=nexvora_client,
        nanolaroma_client=nanolaroma_client,
        on_stock_change=_on_stock_change,
        on_new_products=_on_new_products,
    )
    try:
        from core.description_refill import auto_refill_missing_descriptions
        await auto_refill_missing_descriptions(db, stock_bot=bot_inst, admin_user_id=ADMIN_USER_ID)
    except Exception as dr_err:
        logger.warning(f"Description auto-refill error after manual sync: {dr_err}")
    return stats


@router.message(Command("sync", "sinkron"))
async def cmd_sync(message: Message):
    """Trigger immediate synchronization with all 5 configured supplier APIs."""
    if not is_admin(message.from_user.id):
        return

    await message.answer(
        "🔄 <i>Sedang sinkronisasi katalog 5 Multi-Supplier (DigitalCore, Prime Digital, Blaze OTT, Nexvora &amp; Nanolaroma)...</i>",
        parse_mode=ParseMode.HTML,
    )
    stats = await _run_sync_with_channel_dispatch(message.bot)
    res_text = _format_sync_summary_html(stats, title="SINKRONISASI 5 MULTI-SUPPLIER BERHASIL!")
    await message.answer(res_text, parse_mode=ParseMode.HTML)


@router.message(Command("set_key", "set_api_key"))
async def cmd_set_key(message: Message):
    """Update API Key for DigitalCore or Prime Digital: /set_key <key>"""
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split(maxsplit=2)
    if len(parts) >= 2:
        if len(parts) == 3:
            target = parts[1].lower()
            new_key = parts[2].strip()
        else:
            new_key = parts[1].strip()
            if new_key.startswith("psk_"):
                target = "prime"
            elif new_key.startswith("pk_"):
                target = "nanolaroma"
            else:
                target = "dc"

        from config.settings import ENV_PATH

        if target in ("nanolaroma", "nano", "hoastore"):
            if nanolaroma_client:
                nanolaroma_client.update_key(new_key)
            try:
                with open(ENV_PATH, "r", encoding="utf-8") as f:
                    env_content = f.read()
                if "NANOLAROMA_API_KEY=" in env_content:
                    env_content = re.sub(r"NANOLAROMA_API_KEY=.*", f"NANOLAROMA_API_KEY={new_key}", env_content)
                else:
                    env_content += f"\nNANOLAROMA_API_KEY={new_key}\n"
                with open(ENV_PATH, "w", encoding="utf-8") as f:
                    f.write(env_content)
            except Exception as e:
                logger.warning(f"Could not persist Nanolaroma key: {e}")
            await db.set_setting("nanolaroma_api_key", new_key)
            bal = await nanolaroma_client.get_balance(db=db) if nanolaroma_client else {}
            if bal.get("success"):
                await message.answer(
                    f"✅ *API KEY NANOLAROMA BERHASIL DIPERBARUI!*\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"🌸 Saldo Akun: *{int(bal.get('balance_vnd', 0)):,}đ* (`${bal.get('balance', 0.0):.2f}`)\n"
                    f"━━━━━━━━━━━━━━━━━━━━",
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await message.answer(
                    f"⚠️ Key Nanolaroma tersimpan, respon: `{bal.get('error')}`",
                    parse_mode=ParseMode.MARKDOWN,
                )
            return

        if target in ("prime", "primedigital", "prime_digital"):
            if prime_client:
                prime_client.update_key(new_key)
            try:
                with open(ENV_PATH, "r", encoding="utf-8") as f:
                    env_content = f.read()
                if "PRIME_DIGITAL_API_KEY=" in env_content:
                    env_content = re.sub(r"PRIME_DIGITAL_API_KEY=.*", f"PRIME_DIGITAL_API_KEY={new_key}", env_content)
                else:
                    env_content += f"\nPRIME_DIGITAL_API_KEY={new_key}\n"
                with open(ENV_PATH, "w", encoding="utf-8") as f:
                    f.write(env_content)
            except Exception as e:
                logger.warning(f"Could not persist Prime key: {e}")

            bal = await prime_client.get_balance() if prime_client else {}
            if bal.get("success"):
                await message.answer(
                    f"✅ *API KEY PRIME DIGITAL BERHASIL DIPERBARUI!*\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💎 Saldo Akun: *${bal.get('balance'):.2f}*\n"
                    f"🆔 Telegram ID: `{bal.get('telegramUserId')}`\n"
                    f"━━━━━━━━━━━━━━━━━━━━",
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await message.answer(
                    f"⚠️ Key Prime Digital tersimpan, respon: `{bal.get('error')}`",
                    parse_mode=ParseMode.MARKDOWN,
                )
        else:
            if digitalcore_client:
                digitalcore_client.update_key(new_key)
            try:
                with open(ENV_PATH, "r", encoding="utf-8") as f:
                    env_content = f.read()
                if "DIGITALCORE_API_KEY=" in env_content:
                    env_content = re.sub(r"DIGITALCORE_API_KEY=.*", f"DIGITALCORE_API_KEY={new_key}", env_content)
                else:
                    env_content += f"\nDIGITALCORE_API_KEY={new_key}\n"
                with open(ENV_PATH, "w", encoding="utf-8") as f:
                    f.write(env_content)
            except Exception as e:
                logger.warning(f"Could not persist DC key: {e}")

            res = await digitalcore_client.get_me() if digitalcore_client else {}
            if res.get("success"):
                await message.answer(
                    f"✅ *API KEY DIGITALCORE BERHASIL DIPERBARUI!*\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"⚡ Saldo Akun: *${res.get('balance'):.2f}*\n"
                    f"📦 Total Pesanan: *{res.get('total_orders')}*\n"
                    f"━━━━━━━━━━━━━━━━━━━━",
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await message.answer(
                    f"⚠️ Key DigitalCore tersimpan, respon: `{res.get('msg')}`",
                    parse_mode=ParseMode.MARKDOWN,
                )
    else:
        await message.answer(
            "🔑 *FORMAT UBAH API KEY SUPPLIER*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• DigitalCore: `/set_key c998239b-314b-4da8-97dd-c8e42d892d4d`\n"
            "• Prime Digital: `/set_key psk_046728128253e12b0559af2f7bbf0a008b...`\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 Sistem otomatis mendeteksi apakah key milik DigitalCore atau Prime Digital!",
            parse_mode=ParseMode.MARKDOWN,
        )


@router.message(Command("supplier", "suppliers"))
async def cmd_suppliers(message: Message):
    """View registered suppliers."""
    if not is_admin(message.from_user.id):
        return

    suppliers = await db.get_all_suppliers()
    if not suppliers:
        await message.answer(
            "🏢 Belum ada supplier yang terdaftar.\n\n"
            "Gunakan perintah `/tambah_supplier @NamaBot` atau tombol di bawah:",
            reply_markup=supplier_list_keyboard([]),
        )
        return

    await message.answer(
        f"🏢 *DAFTAR SUPPLIER TERDAFTAR ({len(suppliers)})*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pilih salah satu supplier di bawah untuk melihat rincian & produknya:",
        reply_markup=supplier_list_keyboard(suppliers),
        parse_mode=ParseMode.MARKDOWN,
    )


@router.message(Command("tambah_supplier", "add_supplier"))
async def cmd_add_supplier(message: Message):
    """Add a new supplier bot or channel."""
    if not is_admin(message.from_user.id):
        return

    # Parse arguments if provided: /tambah_supplier @bot_username Nama Saldo
    parts = message.text.split(maxsplit=3)
    if len(parts) > 1:
        raw_username = parts[1]
        name = parts[2] if len(parts) > 2 else ""
        balance = 0.0
        if len(parts) > 3:
            try:
                balance = float(parts[3])
            except ValueError:
                pass

        await _process_add_supplier(message, raw_username, name, balance)
    else:
        # Show prompt instructions
        prompt = (
            "➕ *TAMBAH SUPPLIER BARU (CARA PALING SIMPEL)*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Kirimkan *username bot/channel* supplier Anda ke chat ini.\n\n"
            "💡 *Pilihan Format Mudah:*\n"
            "1. Cukup ketik: `@NamaBotSupplier`\n"
            "2. Atau kirim link: `t.me/NamaBotSupplier`\n"
            "3. Atau forward salah satu pesan dari bot supplier ke sini!\n"
            "4. Format lengkap: `@NamaBot | Nama Toko | Saldo Awal`\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Contoh: `@AlphaStoreBot | Alpha Store | 25.00`"
        )
        await message.answer(prompt, parse_mode=ParseMode.MARKDOWN)


@router.message(Command("tambah_produk", "add_product"))
async def cmd_add_product(message: Message):
    """Add a product to a supplier. Format: /tambah_produk @username Nama | Durasi | Modal | Jual | Stok"""
    if not is_admin(message.from_user.id):
        return

    text = message.text.replace("/tambah_produk", "").replace("/add_product", "").strip()
    if not text or "|" not in text:
        help_text = (
            "➕ *CARA TAMBAH PRODUK KE SUPPLIER*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Ketik perintah dengan format:\n"
            "`/tambah_produk @UsernameBot Nama Produk | Durasi | Modal | Jual | Stok`\n\n"
            "Contoh:\n"
            "`/tambah_produk @AlphaStoreBot Gemini Pro | 1 Bulan | 0.50 | 1.00 | 15`\n"
            "`/tambah_produk @AlphaStoreBot Canva Pro | 1 Tahun | 1.50 | 3.00 | 25`\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
        await message.answer(help_text, parse_mode=ParseMode.MARKDOWN)
        return

    try:
        # First word is supplier username
        parts = text.split(maxsplit=1)
        raw_sup = parts[0]
        payload = parts[1]

        sup_username = _clean_bot_username(raw_sup)
        supplier = await db.get_supplier_by_username(sup_username)
        if not supplier:
            # Check by ID
            sup_id = _generate_supplier_id(sup_username)
            supplier = await db.get_supplier(sup_id)

        if not supplier:
            await message.answer(
                f"❌ Supplier dengan username {sup_username} tidak ditemukan.\n"
                f"Daftarkan dulu dengan `/tambah_supplier {sup_username}`",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        # Split payload by |
        fields = [f.strip() for f in payload.split("|")]
        name = fields[0]
        duration = fields[1] if len(fields) > 1 else "1 Bulan"
        cost = float(fields[2]) if len(fields) > 2 else 1.0
        price = float(fields[3]) if len(fields) > 3 else (cost * 1.5)
        stock = int(fields[4]) if len(fields) > 4 else 10

        prod_slug = re.sub(r'[^a-zA-Z0-9_]', '_', name).lower() + f"_{duration.replace(' ', '').lower()}"

        product = Product(
            supplier_id=supplier.id,
            supplier_product_id=prod_slug,
            name=name,
            duration=duration,
            emoji="✨",
            category="AI Tools" if "ai" in name.lower() or "gemini" in name.lower() or "gpt" in name.lower() else "Digital",
            supplier_price=cost,
            our_price=price,
            stock=stock,
            buy_button_text=f"{name} • {duration}",
        )
        prod_id = await db.upsert_product(product)

        await message.answer(
            f"✅ *PRODUK BERHASIL DITAMBAHKAN!*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 Produk: *{name}* ({duration})\n"
            f"🏢 Supplier: {supplier.name} ({supplier.bot_username})\n"
            f"💸 Modal: ${cost:.2f} | 💰 Jual: ${price:.2f}\n"
            f"📦 Stok: {stock} unit\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Produk ini sekarang sudah langsung tampil di bot toko pembeli [@heyalkstore_bot]!",
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        await message.answer(f"❌ Format tidak sesuai. Detail error: {e}")


@router.message(Command("saldo", "set_saldo"))
async def cmd_set_balance(message: Message):
    """Update supplier balance: /saldo @username 50.00"""
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split()
    if len(parts) >= 3:
        raw_sup = parts[1]
        try:
            amount = float(parts[2])
        except ValueError:
            await message.answer("❌ Jumlah saldo harus berupa angka desimal/bulat (contoh: 25.50)")
            return

        sup_username = _clean_bot_username(raw_sup)
        supplier = await db.get_supplier_by_username(sup_username)
        if not supplier:
            supplier = await db.get_supplier(_generate_supplier_id(sup_username))

        if not supplier:
            await message.answer(f"❌ Supplier {sup_username} tidak ditemukan.")
            return

        await db.update_supplier_balance(
            supplier.id, amount, "manual_set", amount,
            notes="Diperbarui langsung via bot Telegram"
        )
        await message.answer(
            f"✅ *SALDO BERHASIL DIPERBARUI!*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🏢 Supplier: {supplier.name}\n"
            f"💰 Saldo Baru: *${amount:.2f}*\n"
            f"━━━━━━━━━━━━━━━━━━━━",
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        await message.answer(
            "💰 *FORMAT UPDATE SALDO SUPPLIER*\n"
            "`/saldo @UsernameBot Jumlah`\n\n"
            "Contoh:\n"
            "`/saldo @AlphaStoreBot 50.00`",
            parse_mode=ParseMode.MARKDOWN,
        )


@router.message(Command("stok", "stock"))
async def cmd_stock(message: Message):
    """View all products and their live stock."""
    if not is_admin(message.from_user.id):
        return

    products = await db.get_all_products(enabled_only=False)
    if not products:
        await message.answer("📦 Belum ada produk terdaftar.")
        return

    lines = [
        "📦 *PANTAU STOK SEMUA PRODUK*",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    for p in products:
        stock_icon = "🟢" if p.stock > 3 else ("🟡" if p.stock > 0 else "🔴")
        lines.append(
            f"{stock_icon} {p.emoji} *{p.name}* • {p.duration}\n"
            f"   Stok: *{p.stock}* | Modal: ${p.supplier_price:.2f} | Jual: ${p.our_price:.2f}"
        )
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append(f"Total: {len(products)} produk terdaftar.")

    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN)


@router.message(Command("status", "stats"))
async def cmd_status(message: Message):
    """System overview and financial stats."""
    if not is_admin(message.from_user.id):
        return

    suppliers = await db.get_all_suppliers()
    products = await db.get_all_products(enabled_only=False)
    stats = await db.get_revenue_stats(30)

    enabled_products = [p for p in products if p.enabled]
    in_stock = [p for p in enabled_products if p.stock > 0]

    lines = [
        "📊 *RINGKASAN STATISTIK BISNIS (30 HARI)*",
        "━━━━━━━━━━━━━━━━━━━━",
        f"🏢 Total Supplier: *{len(suppliers)}* mitra",
        f"📦 Total Produk: *{len(enabled_products)}* ({len(in_stock)} ready stok)",
        f"🧾 Total Pesanan: *{stats.get('total_orders', 0)}* pesanan",
        f"💰 Omset Penjualan: *${stats.get('total_revenue', 0):.2f}*",
        f"💸 Modal Supplier: *${stats.get('total_cost', 0):.2f}*",
        f"📈 Keuntungan Bersih: *${stats.get('total_profit', 0):.2f}*",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        "*Status Saldo Supplier:*",
    ]

    for s in suppliers:
        icon = "🟢" if not s.needs_deposit else "🔴"
        lines.append(
            f"{icon} {s.name} ({s.bot_username}): *${s.deposit_balance:.2f}*"
        )

    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN)


@router.message(Command("rekomendasi", "advice"))
async def cmd_advice(message: Message):
    """AI balance allocation advice."""
    if not is_admin(message.from_user.id):
        return

    advice_list = await orchestrator.get_balance_distribution_advice()
    if not advice_list:
        await message.answer("ℹ️ Belum ada data supplier untuk dianalisis.")
        return

    lines = [
        "🧠 *REKOMENDASI ALOKASI MODAL AI*",
        "━━━━━━━━━━━━━━━━━━━━",
        "Analisis kebutuhan saldo agar modal efisien dan order tidak gagal:\n",
    ]
    for item in advice_list:
        urgency_icon = {"critical": "🔴", "warning": "🟡", "ok": "🟢"}.get(item["urgency"], "⚪")
        lines.append(
            f"{urgency_icon} *{item['supplier_name']}*\n"
            f"   • Sisa Saldo: *${item['current_balance']:.2f}*\n"
            f"   • Batas Aman Minimum: ${item['minimum_balance']:.2f}\n"
            f"   • Rekomendasi Saldo: ${item['recommended_balance']:.2f}\n"
            f"   • Saran Top-up: *+${item['topup_amount']:.2f}*\n"
        )
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("💡 _Sistem otomatis memprioritaskan supplier dengan order tertinggi._")

    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN)


@router.message(Command("laporan", "report"))
async def cmd_report(message: Message):
    """Full business analysis report."""
    if not is_admin(message.from_user.id):
        return

    report = await orchestrator.generate_full_report()
    text = orchestrator.format_report_html(report)
    await message.answer(text, parse_mode=ParseMode.HTML)


@router.message(Command("scan"))
async def cmd_force_scan(message: Message):
    """Trigger immediate 4-supplier stock scan & sync."""
    if not is_admin(message.from_user.id):
        return
    await cmd_scan_sync(message)


@router.message(Command("bantuan", "help"))
async def cmd_help(message: Message):
    """Admin help guide."""
    if not is_admin(message.from_user.id):
        return

    text = (
        "📖 *PANDUAN PERINTAH ADMIN DASHBOARD*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• `/start` - Buka Menu Panel Kontrol Utama\n"
        "• `/supplier` - Lihat & Kelola Semua Supplier\n"
        "• `/tambah_supplier @bot [Nama] [Saldo]` - Tambah Supplier Baru\n"
        "• `/tambah_produk @bot Nama|Durasi|Modal|Jual|Stok` - Tambah Produk\n"
        "• `/saldo @bot Jumlah` - Update Saldo Supplier\n"
        "• `/stok` - Pantau Stok Produk Real-time\n"
        "• `/urutan` - Atur Urutan Produk Katalog (Pindah Slot)\n"
        "• `/nonaktif` [slot/nama] - Nonaktifkan / Sembunyikan Produk di Store\n"
        "• `/aktif` [nama/id] - Aktifkan Kembali Produk yang Dinonaktifkan\n"
        "• `/sync` - Sinkronisasi 4 Supplier Sekaligus\n"
        "• `/stats` - Ringkasan Omset & Profit\n"
        "• `/rekomendasi` - Saran Alokasi Modal AI\n"
        "• `/laporan` - Laporan Bisnis Lengkap\n"
        "• `/scan` - Scan Stok Manual Sekarang\n"
        "• `/canva_promo` - Kelola Promo Canva Pro Gratis\n"
        "• `/set_canva <url>` - Ganti Link Invite Canva Pro Cepat\n"
        "• `/reset_canva <id>` - Reset Status Klaim Member\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 *Tips Super Praktis:*\n"
        "• Ketik `15 ke 1` untuk menyisipkan Slot #15 ke #1 (produk lain turun).\n"
        "• Ketik `15 tukar 1` untuk menukar langsung posisi #15 ↔ #1.\n"
        "• Forward pesan dari bot supplier ke sini untuk mendaftarkannya otomatis!"
    )
    await message.answer(text, parse_mode=ParseMode.MARKDOWN)


@router.message(Command("urutan", "reorder", "sort_produk", "pindah"))
async def cmd_reorder_products(message: Message):
    """Interactive product catalog reordering via admin bot. Supports '/urutan 15 1', '/urutan 15 tukar 1', or interactive UI."""
    if not is_admin(message.from_user.id):
        return

    args_text = (message.text or "").split(maxsplit=1)
    if len(args_text) > 1:
        raw_arg = args_text[1].strip()
        nums = re.findall(r"\d+", raw_arg)
        if len(nums) >= 2:
            pos1, pos2 = int(nums[0]), int(nums[1])
            if re.search(r"\b(tukar|swap)\b|<->", raw_arg, re.IGNORECASE):
                _, reply_text, kb = await _execute_swap_by_slots(pos1, pos2)
            else:
                _, reply_text, kb = await _execute_move_by_slots(pos1, pos2)
            await message.answer(reply_text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return

    admin_pending_input.pop(message.from_user.id, None)
    text, kb = await _build_reorder_view(page=0)
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.message(Command("nonaktif", "off", "disable", "sembunyikan"))
async def cmd_disable_products(message: Message):
    """Quickly disable/hide store products from Bot Utama by slot number, name, or 1-tap menu."""
    if not is_admin(message.from_user.id):
        return

    args = (message.text or "").split(maxsplit=1)
    query = args[1].strip() if len(args) > 1 else ""
    if not query:
        text, kb = await _build_product_toggle_view(filt="active", page=0)
        await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    active_prods = await db.get_all_products(enabled_only=True)
    # 1. If numeric slot numbers provided (e.g. '/nonaktif 5' or '/nonaktif 5 8')
    if re.fullmatch(r"[\d\s,#]+", query):
        slots = [int(s) for s in re.findall(r"\d+", query)]
        disabled_names = []
        invalid = []
        for s in slots:
            if 1 <= s <= len(active_prods):
                p = active_prods[s - 1]
                await db.update_product_status(p.id, False, reason="manual")
                await db.set_product_always_enabled(p.id, False)
                disabled_names.append(f"#{s} {p.name}")
            else:
                invalid.append(f"#{s}")
        notice_parts = []
        if disabled_names:
            notice_parts.append("⏸️ <b>Berhasil dinonaktifkan (disembunyikan dari Store):</b>\n• " + "\n• ".join(html.escape(n) for n in disabled_names))
        if invalid:
            notice_parts.append("⚠️ Slot tidak ditemukan: " + ", ".join(invalid))
        text, kb = await _build_product_toggle_view(filt="active", page=0, notice="\n".join(notice_parts))
        await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    # 2. Search active products by keyword
    q_low = query.lower()
    matches = [(idx + 1, p) for idx, p in enumerate(active_prods) if q_low in (p.name or "").lower()]
    if not matches:
        await message.answer(
            f"❌ Tidak ada produk aktif yang cocok dengan <code>{html.escape(query)}</code>.",
            parse_mode=ParseMode.HTML,
        )
        return
    if len(matches) == 1:
        slot_num, p = matches[0]
        await db.update_product_status(p.id, False, reason="manual")
        await db.set_product_always_enabled(p.id, False)
        notice = f"⏸️ <b>Produk Dinonaktifkan:</b>\n• Slot #{slot_num} <b>{html.escape(p.name)}</b> (disembunyikan dari Store)"
        text, kb = await _build_product_toggle_view(filt="off", page=0, notice=notice)
        await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    kb = admin_product_toggle_keyboard(matches, filt="active", page=0, per_page=10, active_count=len(matches), off_count=0)
    await message.answer(
        f"🔍 Ditemukan <b>{len(matches)}</b> produk aktif cocok dengan <code>{html.escape(query)}</code>.\nKetuk produk di bawah untuk menonaktifkannya:",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("aktif", "on", "enable", "tampilkan"))
async def cmd_enable_products(message: Message):
    """Quickly re-enable hidden/disabled products in Store from Bot Utama."""
    if not is_admin(message.from_user.id):
        return

    args = (message.text or "").split(maxsplit=1)
    query = args[1].strip() if len(args) > 1 else ""
    if not query:
        text, kb = await _build_product_toggle_view(filt="off", page=0)
        await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    all_prods = await db.get_all_products(enabled_only=False)
    off_prods = [p for p in all_prods if not p.enabled]
    if query.isdigit():
        pid = int(query)
        target = next((p for p in off_prods if p.id == pid), None)
        if target:
            await db.update_product_status(target.id, True, reason="")
            notice = f"🟢 <b>Produk Diaktifkan Kembali:</b> <b>{html.escape(target.name)}</b> (ID #{target.id})"
            text, kb = await _build_product_toggle_view(filt="off", page=0, notice=notice)
            await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return

    q_low = query.lower()
    matches = [(None, p) for p in off_prods if q_low in (p.name or "").lower()]
    if not matches:
        await message.answer(
            f"❌ Tidak ada produk nonaktif yang cocok dengan <code>{html.escape(query)}</code>.",
            parse_mode=ParseMode.HTML,
        )
        return
    if len(matches) == 1:
        _, p = matches[0]
        await db.update_product_status(p.id, True, reason="")
        notice = f"🟢 <b>Produk Diaktifkan Kembali:</b> <b>{html.escape(p.name)}</b>"
        text, kb = await _build_product_toggle_view(filt="active", page=0, notice=notice)
        await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    kb = admin_product_toggle_keyboard(matches, filt="off", page=0, per_page=10, active_count=0, off_count=len(matches))
    await message.answer(
        f"🔍 Ditemukan <b>{len(matches)}</b> produk nonaktif cocok dengan <code>{html.escape(query)}</code>.\nKetuk produk di bawah untuk mengaktifkannya:",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


# ── Smart Message Listener for Adding Suppliers & Pending Actions ──

@router.message(F.text | F.photo | F.document | F.sticker | F.animation)
async def on_smart_supplier_input(message: Message):
    """Detect pending inputs (manual delivery, edit description, broadcast, settings) or supplier inputs."""
    if not is_admin(message.from_user.id):
        return
    if message.text and message.text.startswith("/"):
        return

    user_id = message.from_user.id
    raw_html = (message.html_text if (message.text or message.caption) else "") or ""
    text = raw_html.strip()
    photo_bytes: bytes | None = None

    # If photo uploaded by admin (e.g. photo broadcast banner), download bytes so cross-bot fallback works
    if message.photo:
        try:
            largest = message.photo[-1]
            tg_file = await message.bot.get_file(largest.file_id)
            stream = await message.bot.download_file(tg_file.file_path)
            photo_bytes = stream.read() if hasattr(stream, "read") else stream
        except Exception as e:
            logger.error(f"Error downloading admin photo for broadcast: {e}")

    # If document (.txt) sent, read content as text
    if message.document:
        try:
            tg_file = await message.bot.get_file(message.document.file_id)
            stream = await message.bot.download_file(tg_file.file_path)
            file_bytes = stream.read() if hasattr(stream, "read") else stream
            doc_text = file_bytes.decode("utf-8", errors="ignore").strip()
            if doc_text:
                text = doc_text
        except Exception as e:
            logger.error(f"Error reading admin uploaded document: {e}")

    logger.info(f"[INPUT_DEBUG] user={user_id} raw_text={repr(message.text)} len_text={len(text)} has_photo={bool(photo_bytes)}")

    # 1. Check if admin has a pending interactive action
    if user_id in admin_pending_input:
        pending = admin_pending_input.pop(user_id)
        action = pending.get("action")

        if action in ("move_product", "swap_product"):
            prod_id = pending.get("product_id")
            raw_num = (message.text or "").strip().lstrip("#")
            if not raw_num.isdigit():
                await message.answer(
                    "⚠️ <b>Masukkan angka bulat positif</b> (contoh: <code>1</code>, <code>3</code>, atau <code>10</code>).\n"
                    "Ketik /batal untuk membatalkan.",
                    parse_mode=ParseMode.HTML,
                )
                admin_pending_input[user_id] = pending
                return

            target_pos = int(raw_num)
            if target_pos < 1:
                await message.answer("⚠️ Nomor urutan minimal adalah <b>1</b>. Silakan ketik ulang:", parse_mode=ParseMode.HTML)
                admin_pending_input[user_id] = pending
                return

            if action == "swap_product":
                from_pos = int(pending.get("from_pos") or 0)
                if not from_pos:
                    prods_now = await db.get_all_products(enabled_only=True)
                    from_pos = next((i + 1 for i, p in enumerate(prods_now) if p.id == prod_id), 0)
                ok, view_text, kb = await _execute_swap_by_slots(from_pos, target_pos)
                if not ok:
                    admin_pending_input[user_id] = pending
                await message.answer(view_text, reply_markup=kb, parse_mode=ParseMode.HTML)
                return

            ok, old_pos, new_pos = await db.move_product_position(prod_id, target_pos)
            prod = await db.get_product(prod_id)
            if not ok or not prod:
                await message.answer("❌ Produk tidak ditemukan di katalog.", reply_markup=back_to_admin_menu_keyboard())
                return

            dur = f" ({html.escape(prod.duration)})" if prod.duration else ""
            new_page = max(0, (new_pos - 1) // 10)
            notice = (
                f"✅ <b>PRODUK DISISIPKAN (LAINNYA BERGESER TURUN)!</b>\n"
                f"📦 <b>{prod.emoji or '📦'} {html.escape(prod.name)}{dur}</b>\n"
                f"📍 Posisi: <b>Slot #{old_pos}</b> ➡️ <b>Slot #{new_pos}</b> (Halaman {new_page + 1})"
            )
            view_text, kb = await _build_reorder_view(page=new_page, notice=notice, mode="move")
            await message.answer(view_text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return

        if action == "set_canva_link":
            raw_url = (message.text or "").strip()
            url_match = re.search(r'https?://[^\s<>"]+', raw_url)
            final_url = url_match.group(0) if url_match else raw_url

            if not final_url.startswith("http"):
                await message.answer(
                    "❌ <b>Tautan tidak valid!</b>\n\n"
                    "Harap masukkan tautan yang diawali <code>http://</code> atau <code>https://</code>.\n"
                    "Contoh:\n<code>https://www.canva.com/brand/join?token=abc...</code>\n\n"
                    "Silakan kirim ulang tautan Anda:",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="↩️ Batal", callback_data="adm:canva_settings")]
                    ]),
                    parse_mode=ParseMode.HTML,
                )
                admin_pending_input[user_id] = {"action": "set_canva_link"}
                return

            await db.set_canva_promo_settings(link=final_url)
            await message.answer(
                f"✅ <b>LINK UNDANGAN CANVA PRO BERHASIL DISIMPAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🔗 <b>Link Aktif Saat Ini:</b>\n<code>{final_url}</code>\n\n"
                f"Member baru yang mengklaim di Bot Store sekarang akan otomatis menerima link ini. 🚀",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎁 Buka Pengaturan Promo Canva", callback_data="adm:canva_settings")],
                    [InlineKeyboardButton(text="🔑 Menu API Keys & Promo", callback_data="adm:api_keys_menu")],
                    [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
                ]),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "set_canva_guide":
            guide_text = (message.html_text or message.text or "").strip()
            if guide_text.lower() == "reset":
                guide_text = ""
            await db.set_canva_promo_settings(guide=guide_text)
            await message.answer(
                f"✅ <b>PANDUAN AKTIVASI CANVA PRO BERHASIL DISIMPAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Panduan baru:\n<blockquote>{safe_telegram_html(guide_text or '(Menggunakan standar bawaan bot)')}</blockquote>",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎁 Buka Pengaturan Promo Canva", callback_data="adm:canva_settings")],
                    [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
                ]),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "set_capcut_creds":
            creds_text = (message.text or "").strip()
            if not creds_text:
                await message.answer("⚠️ Kredensial tidak boleh kosong.")
                return
            await db.set_capcut_promo_settings(credentials=creds_text, link=creds_text)
            await message.answer(
                f"✅ <b>KREDENSIAL CAPCUT PRO BERHASIL DISIMPAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🔑 <b>Kredensial Aktif:</b>\n<code>{creds_text}</code>\n\n"
                f"Member baru yang mengklaim di Bot Store sekarang akan menerima data login ini. 🎬",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎬 Buka Pengaturan Promo CapCut", callback_data="adm:capcut_settings")],
                    [InlineKeyboardButton(text="🔑 Menu API Keys & Promo", callback_data="adm:api_keys_menu")],
                    [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
                ]),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "set_capcut_guide":
            guide_text = (message.html_text or message.text or "").strip()
            if guide_text.lower() == "reset":
                guide_text = ""
            await db.set_capcut_promo_settings(guide=guide_text)
            await message.answer(
                f"✅ <b>PANDUAN AKTIVASI CAPCUT PRO BERHASIL DISIMPAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Panduan baru:\n<blockquote>{safe_telegram_html(guide_text or '(Menggunakan standar bawaan bot)')}</blockquote>",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎬 Buka Pengaturan Promo CapCut", callback_data="adm:capcut_settings")],
                    [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
                ]),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "manual_order_delivery":
            order_id = pending.get("order_id")
            is_replacement = pending.get("is_replacement", False)
            order = await db.get_order(order_id)
            if not order:
                await message.answer("❌ Pesanan tidak ditemukan atau telah dihapus.")
                return

            from core.order_files import deliver_manual_credentials
            ok, msg = await deliver_manual_credentials(
                db=db,
                order=order,
                new_delivery_data=text,
                order_bot=order_bot,
                is_replacement=is_replacement,
                admin_note="Chat Telegram Admin"
            )

            product = await db.get_product(order.product_id)
            prod_name = product.display_name() if product else f"Produk #{order.product_id}"
            buyer_disp = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
            mode_str = "🔄 Penggantian Akun / Garansi" if is_replacement else "⚡ Pengiriman Manual"

            await message.answer(
                f"✅ <b>PENGIRIMAN MANUAL BERHASIL DIPROSES!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"👤 <b>Pembeli:</b> {buyer_disp}\n"
                f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
                f"🏷️ <b>Tipe:</b> <b>{mode_str}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🔑 <b>Data Kredensial Terkirim:</b>\n"
                f"<blockquote><pre><code>{html.escape(text)}</code></pre></blockquote>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"⚡ <i>{msg}</i>",
                reply_markup=admin_order_detail_keyboard(order, order.customer_username),
                parse_mode=ParseMode.HTML
            )
            return

        elif action == "edit_desc":
            prod_id = pending.get("product_id")
            clean_test = re.sub(r"[^\w\d]", "", text)
            if len(clean_test) < 2 and text.strip() in ("⚡", "⚡️", "-", "•", ""):
                await message.answer(
                    "⚠️ <b>Input tidak valid:</b> Teks spesifikasi & detail (kotak bawah) tidak boleh hanya berupa simbol/petir ⚡ saja.\n\n"
                    "💡 Silakan ketik kalimat rincian spesifikasi (contoh: <code>• Akun privat resmi\n• Bebas VPN</code>) "
                    "atau klik tombol <b>Reset Spesifikasi Supplier</b> di pengaturan produk.",
                    reply_markup=back_to_admin_menu_keyboard(),
                    parse_mode=ParseMode.HTML,
                )
                return

            await db.update_product_description(prod_id, text)
            p = await db.get_product(prod_id)
            preview_desc = safe_telegram_html(text)
            try:
                await message.answer(
                    f"✅ <b>SPESIFIKASI &amp; DETAIL BERHASIL DIUPDATE!</b>\n"
                    f"Produk: <b>{html.escape(p.name)}</b>\n\n"
                    f"📝 <b>Spesifikasi Baru (Kotak Bawah):</b>\n<blockquote>{preview_desc}</blockquote>\n\n"
                    f"Teks ini langsung aktif tampil pada rincian produk di Store Bot pembeli ⚡",
                    reply_markup=admin_product_detail_keyboard(p),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Error sending edit_desc preview: {e}")
                await message.answer(
                    f"✅ SPESIFIKASI PRODUK BERHASIL DIUPDATE!\nProduk: {p.name}\n\n{text}",
                    reply_markup=admin_product_detail_keyboard(p),
                )
            return

        elif action == "edit_feat":
            prod_id = pending.get("product_id")
            raw_lines = [l.strip() for l in text.split("\n") if l.strip()]
            await db.update_product_features(prod_id, raw_lines)
            p = await db.get_product(prod_id)
            feats_preview = "\n".join([safe_telegram_html(f) for f in raw_lines]) or "(Kosong)"
            try:
                await message.answer(
                    f"✅ <b>FITUR &amp; IKON (KOTAK ATAS) BERHASIL DIUPDATE!</b>\n"
                    f"Produk: <b>{html.escape(p.name)}</b>\n\n"
                    f"🔹 <b>Fitur Baru (Kotak Atas):</b>\n<blockquote>{feats_preview}</blockquote>\n\n"
                    f"💡 <i>Fitur ini langsung tampil pada kotak atas rincian produk di Store Bot pembeli.</i>",
                    reply_markup=admin_product_detail_keyboard(p),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Error sending edit_feat preview: {e}")
                await message.answer(
                    f"✅ FITUR BERHASIL DIUPDATE!\nProduk: {p.name}\n\n" + "\n".join(raw_lines),
                    reply_markup=admin_product_detail_keyboard(p),
                )
            return

        elif action == "edit_emoji":
            prod_id = pending.get("product_id")
            new_emoji = ""
            if message.sticker:
                if message.sticker.custom_emoji_id:
                    fallback = message.sticker.emoji or "⭐"
                    new_emoji = f'<tg-emoji emoji-id="{message.sticker.custom_emoji_id}">{fallback}</tg-emoji>'
                else:
                    new_emoji = message.sticker.emoji or "📦"
            elif message.entities:
                for ent in message.entities:
                    if str(ent.type) in ("custom_emoji", "MessageEntityType.CUSTOM_EMOJI") and ent.custom_emoji_id:
                        fallback = (message.text or "")[ent.offset : ent.offset + ent.length] or "⭐"
                        new_emoji = f'<tg-emoji emoji-id="{ent.custom_emoji_id}">{fallback}</tg-emoji>'
                        break
            if not new_emoji:
                raw_input = (message.text or message.caption or "").strip()
                if raw_input.isdigit() and len(raw_input) >= 10:
                    new_emoji = f'<tg-emoji emoji-id="{raw_input}">⭐</tg-emoji>'
                else:
                    new_emoji = (message.html_text or message.text or "📦").strip()

            await db.update_product_emoji(prod_id, new_emoji)
            p = await db.get_product(prod_id)
            preview = format_tg_emoji(new_emoji, for_html=True)
            try:
                await message.answer(
                    f"✅ <b>IKON / EMOJI UTAMA BERHASIL DIUPDATE!</b>\n"
                    f"Produk: <b>{html.escape(p.name)}</b>\n"
                    f"Ikon Baru: {preview}\n\n"
                    f"Ikon ini langsung aktif dan tampil di Store Bot ⚡",
                    reply_markup=admin_product_detail_keyboard(p),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Error sending edit_emoji preview: {e}")
                await message.answer(
                    f"✅ IKON BERHASIL DIUPDATE!\nProduk: {p.name}\nIkon: {clean_button_text(new_emoji)}",
                    reply_markup=admin_product_detail_keyboard(p),
                )
            return

        elif action == "edit_price":
            prod_id = pending.get("product_id")
            p = await db.get_product(prod_id)
            if not p:
                await message.answer("❌ Produk tidak ditemukan.")
                return

            from core.currency import get_usd_to_idr_rate, parse_smart_price
            usd_rate = await get_usd_to_idr_rate(db)
            raw = (message.text or "").strip()
            parsed_usd = parse_smart_price(raw, usd_rate)

            if parsed_usd is None or parsed_usd <= 0:
                await message.answer(
                    "❌ <b>Format harga tidak valid!</b>\n\n"
                    "Silakan ketik angka yang benar, contoh:\n"
                    "• <code>35000</code> atau <code>35rb</code> atau <code>35k</code> (untuk Rp 35.000)\n"
                    "• <code>$2.10</code> atau <code>2.10</code> (dalam USD)",
                    reply_markup=admin_product_detail_keyboard(p, usd_rate=usd_rate),
                    parse_mode=ParseMode.HTML,
                )
                return

            await db.update_product_price(p.id, parsed_usd, is_custom_price=True)
            p.our_price = parsed_usd
            p.is_custom_price = True

            new_idr = int(round(parsed_usd * usd_rate))
            new_idr_str = f"Rp {new_idr:,}".replace(",", ".")
            profit_idr = int(round(p.profit_per_unit * usd_rate))
            profit_sign = "+" if profit_idr >= 0 else ""
            profit_idr_str = f"{profit_sign}Rp {abs(profit_idr):,}".replace(",", ".")

            await message.answer(
                f"✅ <b>HARGA JUAL BERHASIL DIUBAH SECARA PERMANEN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📦 Produk: <b>{html.escape(p.name)}</b>\n"
                f"💰 Harga Baru: <b>{new_idr_str}</b> <code>(${parsed_usd:.2f})</code>\n"
                f"📈 Keuntungan: <b>{profit_idr_str}</b> <code>(+${p.profit_per_unit:.2f})</code>\n"
                f"🔒 Status: <b>Harga Kustom Terkunci (Aman dari reset saat restok/sync)</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━",
                reply_markup=admin_product_detail_keyboard(p, usd_rate=usd_rate),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "edit_cost":
            prod_id = pending.get("product_id")
            p = await db.get_product(prod_id)
            if not p:
                await message.answer("❌ Produk tidak ditemukan.")
                return

            from core.currency import get_usd_to_idr_rate, parse_smart_price
            usd_rate = await get_usd_to_idr_rate(db)
            raw = (message.text or "").strip()
            parsed_cost_usd = parse_smart_price(raw, usd_rate)

            if parsed_cost_usd is None or parsed_cost_usd < 0:
                await message.answer(
                    "❌ <b>Format harga modal tidak valid!</b>\n\n"
                    "Silakan ketik angka yang benar, contoh:\n"
                    "• <code>20000</code> atau <code>20rb</code> atau <code>20k</code> (untuk Rp 20.000)\n"
                    "• <code>$1.20</code> atau <code>1.20</code> (dalam USD)",
                    reply_markup=admin_product_detail_keyboard(p, usd_rate=usd_rate),
                    parse_mode=ParseMode.HTML,
                )
                return

            await db.update_product_supplier_price(p.id, parsed_cost_usd)
            p.supplier_price = parsed_cost_usd

            cost_idr = int(round(parsed_cost_usd * usd_rate))
            cost_idr_str = f"Rp {cost_idr:,}".replace(",", ".")
            profit_idr = int(round(p.profit_per_unit * usd_rate))
            profit_sign = "+" if profit_idr >= 0 else ""
            profit_idr_str = f"{profit_sign}Rp {abs(profit_idr):,}".replace(",", ".")

            await message.answer(
                f"✅ <b>HARGA MODAL (HPP) BERHASIL DIUPDATE!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📦 Produk: <b>{html.escape(p.name)}</b>\n"
                f"💸 Modal Baru: <b>{cost_idr_str}</b> (<code>${parsed_cost_usd:.2f}</code>)\n"
                f"💰 Harga Jual: <b>Rp {int(round(p.our_price * usd_rate)):,}</b> (<code>${p.our_price:.2f}</code>)\n"
                f"📈 Keuntungan Baru: <b>{profit_idr_str}</b> (<code>{p.profit_margin:.1f}% margin</code>)\n"
                f"━━━━━━━━━━━━━━━━━━━━",
                reply_markup=admin_product_detail_keyboard(p, usd_rate=usd_rate),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "edit_name":
            prod_id = pending.get("product_id")
            p = await db.get_product(prod_id)
            if not p:
                await message.answer("❌ Produk tidak ditemukan.")
                return

            new_name = (message.text or "").strip()
            if not new_name or len(new_name) < 2:
                await message.answer("❌ Nama produk tidak boleh kosong atau terlalu pendek.")
                return

            await db.update_product_name(p.id, new_name, is_custom_name=True)
            p.name = new_name
            p.is_custom_name = True

            await message.answer(
                f"✅ <b>NAMA PRODUK BERHASIL DIUBAH SECARA PERMANEN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📦 Nama Baru: <b>{html.escape(new_name)}</b>\n"
                f"🔒 Status: <b>Nama Kustom Terkunci (Aman &amp; tidak akan ter-reset saat restok/sync)</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━",
                reply_markup=admin_product_detail_keyboard(p),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "set_menu_icon":
            icon_key = pending.get("icon_key")
            new_emoji = ""
            if message.sticker:
                if message.sticker.custom_emoji_id:
                    fallback = message.sticker.emoji or "⭐"
                    new_emoji = f'<tg-emoji emoji-id="{message.sticker.custom_emoji_id}">{fallback}</tg-emoji>'
                else:
                    new_emoji = message.sticker.emoji or "⭐"
            elif message.entities:
                for ent in message.entities:
                    if str(ent.type) in ("custom_emoji", "MessageEntityType.CUSTOM_EMOJI") and ent.custom_emoji_id:
                        fallback = (message.text or "")[ent.offset : ent.offset + ent.length] or "⭐"
                        new_emoji = f'<tg-emoji emoji-id="{ent.custom_emoji_id}">{fallback}</tg-emoji>'
                        break
            if not new_emoji:
                raw_input = (message.text or message.caption or "").strip()
                if raw_input.isdigit() and len(raw_input) >= 10:
                    new_emoji = f'<tg-emoji emoji-id="{raw_input}">⭐</tg-emoji>'
                else:
                    new_emoji = (message.html_text or message.text or "").strip()

            await db.set_setting(icon_key, new_emoji)
            invalidate_icons_cache()
            preview = format_tg_emoji(new_emoji, for_html=True)
            icons = await load_menu_icons(db)
            try:
                await message.answer(
                    f"✅ <b>IKON MENU BERHASIL DIUPDATE!</b>\n"
                    f"Menu: <code>{icon_key}</code>\n"
                    f"Ikon Baru: {preview}\n\n"
                    f"Ikon ini langsung aktif pada tombol navigasi &amp; tampilan Store Bot ⚡",
                    reply_markup=admin_menu_icons_keyboard(icons),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Error sending set_menu_icon preview: {e}")
                await message.answer(
                    f"✅ IKON MENU BERHASIL DIUPDATE!\nMenu: {icon_key}\nIkon: {clean_button_text(new_emoji)}",
                    reply_markup=admin_menu_icons_keyboard(icons),
                )
            return

        elif action == "set_welcome":
            welcome_text = (message.html_text or message.text or "").strip()
            await set_welcome_text(db, welcome_text)
            preview = safe_telegram_html(welcome_text)
            try:
                await message.answer(
                    f"✅ <b>DESKRIPSI UTAMA PANEL (WELCOME MESSAGE) BERHASIL DIUPDATE!</b>\n\n"
                    f"Pratinjau tampilan di Store Bot:\n<blockquote>{preview}</blockquote>\n\n"
                    f"Pesan ini akan langsung tampil saat pembeli membuka bot atau menekan /start ⚡",
                    reply_markup=back_to_admin_menu_keyboard(),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Error sending set_welcome preview: {e}")
                await message.answer(
                    f"✅ DESKRIPSI UTAMA BERHASIL DIUPDATE!\n\n{welcome_text}",
                    reply_markup=back_to_admin_menu_keyboard(),
                )
            return

        elif action == "edit_default_desc":
            desc_text = (message.html_text or message.text or "").strip()
            logger.info(f"[SAVE_DEFAULT_DESC] saving desc_text={repr(desc_text)}")
            if not desc_text:
                await message.answer(
                    "⚠️ Teks template deskripsi tidak boleh kosong.",
                    reply_markup=admin_default_desc_keyboard()
                )
                return

            await db.set_setting("default_product_description", desc_text)
            preview = safe_telegram_html(desc_text)
            try:
                await message.answer(
                    f"✅ <b>TEMPLATE ACUAN BERHASIL DISIMPAN!</b>\n\n"
                    f"Template acuan:\n<blockquote>{preview}</blockquote>\n\n"
                    f"🛡️ <i>Deskripsi masing-masing produk di katalog TETAP AMAN dan TIDAK diubah. Masing-masing produk tetap mempertahankan deskripsi supplier atau deskripsi khususnya.</i>",
                    reply_markup=admin_default_desc_keyboard(),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Error sending edit_default_desc preview: {e}")
                await message.answer(
                    f"✅ <b>TEMPLATE ACUAN BERHASIL DISIMPAN!</b>\n\n{desc_text}",
                    reply_markup=admin_default_desc_keyboard(),
                )
            return

        elif action == "broadcast_customers":
            safe_text = safe_telegram_html(text)
            formatted_msg = (
                f"📢 <b>PENGUMUMAN RESMI TOKO</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"{safe_text}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🛍️ <i>Silakan cek menu produk & promo terbaru kami di bot!</i>"
            )
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🛍️ Buka Toko @heyalkstore_bot", callback_data="start_menu")]
            ])

            cursor = await db.db.execute("SELECT id FROM customers WHERE is_banned = 0")
            rows = await cursor.fetchall()
            customer_ids = [r["id"] for r in rows]

            if not customer_ids:
                await message.answer("⚠️ Belum ada pelanggan terdaftar di database untuk menerima siaran.")
                return

            status_msg = await message.answer(f"⏳ Sedang menyiarkan pesan ke {len(customer_ids)} pelanggan...")

            success_count = 0
            fail_count = 0

            target_bot = order_bot or message.bot
            for cid in customer_ids:
                try:
                    await target_bot.send_message(
                        cid,
                        formatted_msg,
                        reply_markup=kb,
                        parse_mode=ParseMode.HTML
                    )
                    success_count += 1
                except Exception as e:
                    fail_count += 1
                    logger.debug(f"Could not send customer broadcast to {cid}: {e}")

            await status_msg.edit_text(
                f"✅ <b>SIARAN KE SELURUH PEMBELI SELESAI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👥 Total Target: <b>{len(customer_ids)} Pembeli</b>\n"
                f"🟢 Berhasil Terkirim: <b>{success_count}</b>\n"
                f"⚪ Tidak Terkirim/Blokir: <b>{fail_count}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"💡 <i>Pesan langsung masuk ke chat inbox masing-masing pelanggan di @heyalkstore_bot tanpa butuh channel!</i>",
                reply_markup=admin_main_keyboard(),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "broadcast":
            cfg_bc = await get_channel_gate_config(db)
            if not cfg_bc["is_configured"]:
                # Seamlessly route to customer broadcast if no channel configured!
                safe_text = safe_telegram_html(text)
                formatted_msg = (
                    f"📢 <b>PENGUMUMAN RESMI TOKO</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"{safe_text}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"🛍️ <i>Silakan cek menu produk & promo terbaru kami di bot!</i>"
                )
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🛍️ Buka Toko @heyalkstore_bot", callback_data="start_menu")]
                ])

                cursor = await db.db.execute("SELECT id FROM customers WHERE is_banned = 0")
                rows = await cursor.fetchall()
                customer_ids = [r["id"] for r in rows]

                if not customer_ids:
                    await message.answer("ℹ️ Pesan belum dapat dikirimkan karena belum ada pembeli terdaftar di database.")
                    return

                status_msg = await message.answer(f"⏳ Sedang menyiarkan pesan ke {len(customer_ids)} pelanggan...")
                success_count = 0
                fail_count = 0
                target_bot = order_bot or message.bot

                for cid in customer_ids:
                    try:
                        await target_bot.send_message(
                            cid,
                            formatted_msg,
                            reply_markup=kb,
                            parse_mode=ParseMode.HTML
                        )
                        success_count += 1
                    except Exception as e:
                        fail_count += 1
                        logger.debug(f"Could not send customer broadcast to {cid}: {e}")

                await status_msg.edit_text(
                    f"✅ <b>SIARAN KE SELURUH PEMBELI SELESAI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"👥 Total Target: <b>{len(customer_ids)} Pembeli</b>\n"
                    f"🟢 Berhasil Terkirim: <b>{success_count}</b>\n"
                    f"⚪ Tidak Terkirim/Blokir: <b>{fail_count}</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 <i>Pesan langsung masuk ke chat inbox masing-masing pelanggan di @heyalkstore_bot!</i>",
                    reply_markup=admin_main_keyboard(),
                    parse_mode=ParseMode.HTML,
                )
                return

            pin_after = bool(pending.get("pin", False))
            cta_mode = str(pending.get("cta_mode") or "none")
            if not text and not photo_bytes:
                admin_pending_input[user_id] = pending
                await message.answer("⚠️ Kirimkan pesan teks atau foto beserta caption (atau foto saja) untuk disiarkan ke channel.", parse_mode=ParseMode.HTML)
                return
            res = await send_rich_channel_broadcast(
                db,
                text=text,
                order_bot=order_bot,
                stock_bot=message.bot,
                photo_bytes=photo_bytes,
                cta_mode=cta_mode,
                pin_message=pin_after,
                wrap_header=False,
                content_is_html=True,
            )
            if res.get("success"):
                pin_note = "\n📌 <b>Status Pin:</b> Berhasil disematkan di atas channel!" if res.get("pinned") else ""
                await message.answer(
                    f"✅ <b>SIARAN BERHASIL TERKIRIM KE CHANNEL!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📡 <b>Channel:</b> <code>{html.escape(str(res.get('channel')))}</code>\n"
                    f"🤖 <b>Dikirim via:</b> {html.escape(str(res.get('bot_used')))}"
                    f"{pin_note}\n"
                    f"━━━━━━━━━━━━━━━━━━━━",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="📢 Tulis Siaran Lagi", callback_data="bc:channel_prompt")],
                        [InlineKeyboardButton(text="🎛️ Kembali ke Hub Channel", callback_data="adm:broadcast_prompt")],
                    ]),
                    parse_mode=ParseMode.HTML,
                )
            else:
                stock_uname = await get_bot_username(message.bot, "heyalk_bot")
                order_uname = await get_bot_username(order_bot, "heyalkstore_bot")
                kb_fail = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔗 +Admin Bot Utama (1-Klik)", url=build_admin_deep_link(stock_uname))],
                    [InlineKeyboardButton(text="🔗 +Admin Bot Store (1-Klik)", url=build_admin_deep_link(order_uname))],
                    [InlineKeyboardButton(text="📢 Kirim ke Semua Pembeli Bot Saja", callback_data="bc:customers_prompt")],
                    [InlineKeyboardButton(text="🎛️ Hub Channel", callback_data="adm:broadcast_prompt")],
                ])
                await message.answer(
                    f"⚠️ <b>GAGAL MENGIRIM SIARAN KE CHANNEL</b>\n\n"
                    f"Alasan: <code>{html.escape(str(res.get('error', 'Unknown')))}</code>\n\n"
                    f"💡 <b>Cara Cepat Memperbaiki:</b>\n"
                    f"1. Pastikan <b>Bot Utama</b> &amp; <b>Bot Store</b> sudah menjadi Administrator channel.\n"
                    f"2. Atau forward 1 pesan dari channel Anda ke chat bot ini!",
                    reply_markup=kb_fail,
                    parse_mode=ParseMode.HTML,
                )
            return

        elif action == "set_channel_field":
            field = pending.get("field")
            val_clean = (message.text or "").strip()
            if not val_clean:
                await message.answer("⚠️ Nilai tidak boleh kosong.", reply_markup=back_to_admin_menu_keyboard())
                return

            if field == "payment_store_channel":
                ok_v, norm_ch, err_v = validate_channel_input(val_clean)
                if not ok_v:
                    admin_pending_input[user_id] = pending
                    await message.answer(
                        f"⚠️ <b>Format Target Channel Tidak Valid</b>\n\n{html.escape(err_v)}\n\n"
                        "👉 Silakan kirim ulang <code>@username</code> / <code>-100...</code>, forward 1 pesan dari channel, atau ketik /batal.",
                        parse_mode=ParseMode.HTML,
                    )
                    return
                val_clean = norm_ch
                await db.set_setting("payment_store_channel", norm_ch)
                if norm_ch != "none":
                    await ensure_channel_invite_link(db, norm_ch, order_bot=order_bot, stock_bot=message.bot)
            elif field == "store_channel_invite_link":
                if any(ch.isspace() for ch in val_clean):
                    admin_pending_input[user_id] = pending
                    await message.answer(
                        "⚠️ <b>Link Invite tidak boleh mengandung spasi!</b>\n"
                        "Contoh: <code>https://t.me/+AbCdEfG</code> atau <code>https://t.me/namachannel</code>.",
                        parse_mode=ParseMode.HTML,
                    )
                    return
                if val_clean.startswith("t.me/"):
                    val_clean = f"https://{val_clean}"
                await db.set_setting("store_channel_invite_link", val_clean)
            elif field == "store_channel_title":
                await db.set_setting("store_channel_title", val_clean)
            elif field == "force_join_custom_note_id":
                if val_clean.lower() in ("hapus", "none", "off", "-"):
                    await db.set_setting("force_join_custom_note_id", "")
                else:
                    await db.set_setting("force_join_custom_note_id", val_clean)

            clear_verification_cache()
            await message.answer(
                f"✅ <b>PENGATURAN CHANNEL BERHASIL DIPERBARUI!</b>\n"
                f"📌 <code>{html.escape(str(field))}</code> → <code>{html.escape(val_clean)}</code>",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎛️ Buka Hub Channel & Force-Join", callback_data="adm:broadcast_prompt")],
                ]),
                parse_mode=ParseMode.HTML,
            )
            return

        elif action == "set_payment_field":
            field = pending.get("field")
            if field in ("payment_bank_account", "payment_bank_name"):
                delimiter = None
                if "|" in text:
                    delimiter = "|"
                elif " - " in text:
                    delimiter = " - "
                elif "\n" in text:
                    delimiter = "\n"

                if delimiter:
                    parts = [p.strip() for p in text.split(delimiter)]
                else:
                    parts = text.split()

                if len(parts) >= 3:
                    b_name = parts[0]
                    if not b_name.lower().startswith("bank ") and b_name.lower() in ("bca", "bri", "bni", "mandiri", "cimb", "bsi", "permata", "jago", "seabank"):
                        b_name = f"Bank {b_name.upper()}"
                    b_acc = parts[1]
                    b_holder = " ".join(parts[2:])
                    await db.set_setting("payment_bank_name", b_name)
                    await db.set_setting("payment_bank_account", b_acc)
                    await db.set_setting("payment_bank_holder", b_holder)
                    feedback = f"🏦 Bank: `{b_name}`\n🔢 Rekening: `{b_acc}`\n👤 A/N: `{b_holder}`"
                elif len(parts) == 2 and any(char.isdigit() for char in parts[1]):
                    b_name = parts[0]
                    if not b_name.lower().startswith("bank ") and b_name.lower() in ("bca", "bri", "bni", "mandiri", "cimb", "bsi", "permata", "jago", "seabank"):
                        b_name = f"Bank {b_name.upper()}"
                    b_acc = parts[1]
                    await db.set_setting("payment_bank_name", b_name)
                    await db.set_setting("payment_bank_account", b_acc)
                    feedback = f"🏦 Bank: `{b_name}`\n🔢 Rekening: `{b_acc}`"
                else:
                    clean_val = text.strip()
                    if clean_val.replace(" ", "").isdigit():
                        await db.set_setting("payment_bank_account", clean_val)
                        feedback = f"🔢 Nomor Rekening: `{clean_val}`"
                    else:
                        b_name = clean_val
                        if not b_name.lower().startswith("bank ") and b_name.lower() in ("bca", "bri", "bni", "mandiri", "cimb", "bsi", "permata", "jago", "seabank"):
                            b_name = f"Bank {b_name.upper()}"
                        await db.set_setting("payment_bank_name", b_name)
                        feedback = f"🏦 Nama Bank: `{b_name}`"

                await message.answer(
                    f"✅ *PENGATURAN BANK BERHASIL DIPERBARUI!*\n\n{feedback}",
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await db.set_setting(field, text)
                await message.answer(
                    f"✅ Pengaturan `{field}` berhasil diperbarui menjadi:\n`{text}`",
                    parse_mode=ParseMode.MARKDOWN,
                )

            settings = await db.get_payment_settings()
            await message.answer(
                "💳 *Pengaturan Pembayaran Terkini:*",
                reply_markup=admin_payment_settings_keyboard(settings),
                parse_mode=ParseMode.MARKDOWN,
            )
            return

    # Check if forwarded from a bot or channel
    if message.forward_from and message.forward_from.is_bot:
        bot_user = f"@{message.forward_from.username}" if message.forward_from.username else f"bot_{message.forward_from.id}"
        bot_name = message.forward_from.first_name or "Supplier Bot"
        await _process_add_supplier(message, bot_user, bot_name, 0.0)
        return
    elif message.forward_from_chat:
        chat = message.forward_from_chat
        ch_id = str(chat.id)
        ch_title = chat.title or "Channel"
        ch_user = f"@{chat.username}" if chat.username else ch_id

        # If forwarded from a channel, automatically connect as Store Broadcast & Force-Join Channel!
        if chat.type == "channel":
            await db.set_setting("payment_store_channel", ch_id)
            await db.set_setting("store_channel_title", ch_title)
            await db.set_setting("force_join_enabled", "1")
            invite_link = await ensure_channel_invite_link(
                db, chat.id, order_bot=order_bot, stock_bot=message.bot
            )
            clear_verification_cache()
            stock_uname = await get_bot_username(message.bot, "heyalk_bot")
            order_uname = await get_bot_username(order_bot, "heyalkstore_bot")
            link_disp = invite_link or "(Akan terisi otomatis setelah salah satu bot dijadikan Admin)"
            await message.answer(
                f"🎉 <b>CHANNEL TOKO BERHASIL TERHUBUNG OTOMATIS!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📢 <b>Nama Saluran:</b> {html.escape(ch_title)}\n"
                f"🆔 <b>ID Channel:</b> <code>{ch_id}</code>\n"
                f"🔗 <b>Username/Ref:</b> <code>{html.escape(ch_user)}</code>\n"
                f"🎟️ <b>Link Join Pembeli:</b> <code>{html.escape(link_disp)}</code>\n"
                f"🔒 <b>Wajib Join (Force-Join):</b> 🟢 <b>AKTIF</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"💡 Pastikan <b>Bot Utama</b> &amp; <b>Bot Store</b> sudah dijadikan Administrator di channel tersebut agar verifikasi &amp; siaran langsung bekerja!",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔗 +Admin Bot Utama (1-Klik)", url=build_admin_deep_link(stock_uname))],
                    [InlineKeyboardButton(text="🔗 +Admin Bot Store (1-Klik)", url=build_admin_deep_link(order_uname))],
                    [InlineKeyboardButton(text="🎛️ Buka Hub Channel & Siaran", callback_data="adm:broadcast_prompt")],
                    [InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu")],
                ]),
                parse_mode=ParseMode.HTML
            )
            return
        else:
            chat_user = f"@{chat.username}" if chat.username else chat.title
            chat_name = chat.title or "Supplier Channel"
            await _process_add_supplier(message, chat_user, chat_name, 0.0)
            return

    # Direct text shortcut to swap or insert product slots:
    # e.g. "15 tukar 1", "tukar 15 1", "15 <-> 1" OR "15 ke 1", "pindah 10 ke 1"
    plain_text = (message.text or "").strip()
    swap_match = re.match(
        r"^(?:tukar|swap)\s*#?(\d+)\s*(?:dengan|ke|and|to|<->|x)?\s*#?(\d+)$",
        plain_text,
        re.IGNORECASE,
    ) or re.match(
        r"^#?(\d+)\s*(?:tukar|swap|<->)\s*#?(\d+)$",
        plain_text,
        re.IGNORECASE,
    )
    if swap_match:
        pos_a = int(swap_match.group(1))
        pos_b = int(swap_match.group(2))
        _, reply_text, kb = await _execute_swap_by_slots(pos_a, pos_b)
        await message.answer(reply_text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    move_match = re.match(
        r"^(?:pindah|geser|sisip|urutan|move)?\s*#?(\d+)\s*(?:ke|to|->|=>)\s*#?(\d+)$",
        plain_text,
        re.IGNORECASE,
    )
    if move_match:
        from_pos = int(move_match.group(1))
        to_pos = int(move_match.group(2))
        _, reply_text, kb = await _execute_move_by_slots(from_pos, to_pos)
        await message.answer(reply_text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    # Direct photo (+ optional caption) sent directly to Bot Utama: broadcast purely to Channel!
    if photo_bytes:
        cfg_photo = await get_channel_gate_config(db)
        if cfg_photo["is_configured"]:
            res = await send_rich_channel_broadcast(
                db,
                text=text,
                order_bot=order_bot,
                stock_bot=message.bot,
                photo_bytes=photo_bytes,
                cta_mode="none",
                pin_message=False,
                wrap_header=False,
                content_is_html=True,
            )
            if res.get("success"):
                await message.answer(
                    f"✅ <b>GAMBAR &amp; PESAN LANGSUNG TERSIARKAN KE CHANNEL!</b>\n"
                    f"📡 Channel: <code>{html.escape(str(res.get('channel')))}</code>\n"
                    f"✨ Mode: <i>Murni tanpa tambahan apapun</i>",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="🎛️ Hub Channel", callback_data="adm:broadcast_prompt")],
                    ]),
                    parse_mode=ParseMode.HTML,
                )
            else:
                await message.answer(
                    f"⚠️ <b>Gagal menyiarkan gambar ke channel:</b>\n<code>{html.escape(str(res.get('error', 'Unknown')))}</code>",
                    parse_mode=ParseMode.HTML,
                )
            return

    # Check if text looks like username / format: @user | name | balance
    if "@" in text or "t.me/" in text:
        parts = [p.strip() for p in text.split("|")]
        raw_username = parts[0]
        name = parts[1] if len(parts) > 1 else ""
        balance = 0.0
        if len(parts) > 2:
            try:
                balance = float(parts[2])
            except ValueError:
                pass

        await _process_add_supplier(message, raw_username, name, balance)
    else:
        # Friendly response for unhandled text / greeting
        await message.answer(
            f"👋 *Halo Admin HeyAlk!*\n\n"
            f"Pesan `{text}` diterima. Gunakan menu kontrol atau ketik `15 ke 1` untuk atur urutan produk, atau klik tombol di bawah:",
            reply_markup=admin_main_menu_keyboard(),
            parse_mode=ParseMode.MARKDOWN,
        )


async def _process_add_supplier(message: Message, raw_username: str, name: str, balance: float):
    """Shared handler to register a supplier."""
    bot_username = _clean_bot_username(raw_username)
    if not bot_username or len(bot_username) < 3:
        await message.answer("❌ Username bot tidak valid. Masukkan format: `@NamaBot`")
        return

    sup_id = _generate_supplier_id(bot_username)
    display_name = name or bot_username.lstrip("@").replace("_", " ").title()

    existing = await db.get_supplier(sup_id)
    if existing:
        await message.answer(
            f"ℹ️ Supplier *{existing.name}* ({existing.bot_username}) sudah terdaftar sebelumnya.\n"
            f"Sisa Saldo: ${existing.deposit_balance:.2f}",
            reply_markup=supplier_detail_keyboard(existing),
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    supplier = Supplier(
        id=sup_id,
        name=display_name,
        bot_username=bot_username,
        deposit_balance=balance,
        min_balance_alert=10.0,
        currency="USD",
        status=SupplierStatus.ACTIVE,
    )

    await db.upsert_supplier(supplier)

    # Sync with config/suppliers.json
    try:
        suppliers_list = load_suppliers()
        suppliers_list.append({
            "id": supplier.id,
            "name": supplier.name,
            "bot_username": supplier.bot_username,
            "chat_id": None,
            "enabled": True,
            "scan_interval": 300,
            "deposit_balance": supplier.deposit_balance,
            "min_balance_alert": supplier.min_balance_alert,
            "currency": supplier.currency,
            "products": [],
            "menu_command": "/start",
            "balance_command": "/balance",
            "notes": "Added via Telegram admin bot",
        })
        save_suppliers(suppliers_list)
    except Exception as e:
        logger.warning(f"Could not update suppliers.json: {e}")

    success_text = (
        f"🎉 *SUPPLIER BARU BERHASIL DITAMBAHKAN!*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 *Nama:* {display_name}\n"
        f"🤖 *Username:* `{bot_username}`\n"
        f"💰 *Saldo Terdata:* ${balance:.2f}\n"
        f"🔔 *Batas Alert Minimum:* $10.00\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 Sekarang Anda dapat menambahkan produk supplier ini atau mengatur saldo."
    )
    await message.answer(
        success_text,
        reply_markup=supplier_detail_keyboard(supplier),
        parse_mode=ParseMode.MARKDOWN,
    )


# ── Callback Handlers ──────────────────────────────────────

@router.callback_query(F.data == "adm:menu")
async def cb_admin_menu(callback: CallbackQuery):
    await callback.answer()
    last_sync_str = await get_or_load_last_sync_str(db)
    text, pending_count, sync_interval_min = await _build_admin_overview_text()
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_main_menu_keyboard(
                last_sync_time=last_sync_str,
                pending_orders_count=pending_count,
                sync_interval_min=sync_interval_min,
            ),
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        logger.debug(f"Admin menu edit error: {e}")


@router.callback_query(F.data == "adm:customization_menu")
async def cb_customization_menu(callback: CallbackQuery):
    await callback.answer()
    text = (
        "🎨 <b>PENGATURAN TAMPILAN, DESKRIPSI &amp; IKON TOKO</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Kelola identitas visual dan teks Store Bot (@heyalkstore_bot):\n\n"
        "• ✨ <b>Deskripsi Panel Utama:</b> Ubah teks ucapan selamat datang / sambutan bot pembeli (mendukung emoji animasi asli Telegram).\n"
        "• 🎨 <b>Ikon Menu &amp; Navigasi:</b> Atur emoji tombol navigasi dan kategori katalog produk.\n"
        "• 📋 <b>Template Deskripsi Produk:</b> Format spesifikasi default produk ala DigitalCore.\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Silakan pilih submenu pengaturan di bawah ini:"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_customization_keyboard(),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await callback.message.edit_text(
            text,
            reply_markup=admin_customization_keyboard(),
            parse_mode=None,
        )


@router.callback_query(F.data == "adm:edit_welcome_prompt")
async def cb_edit_welcome_prompt(callback: CallbackQuery):
    await callback.answer()
    cur_welcome = get_welcome_text() or (
        "👋 <b>Selamat Datang di Heyalk Store!</b>\n\n"
        "Pusat langganan akun premium, tools AI, streaming, dan VPN termurah dengan garansi resmi & proses instan ⚡"
    )
    admin_pending_input[callback.from_user.id] = {"action": "set_welcome"}

    text = (
        f"✨ <b>ATUR TEKS / DESKRIPSI UTAMA PANEL STORE BOT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Teks Ucapan / Deskripsi Utama Saat Ini:\n<blockquote>{safe_telegram_html(cur_welcome)}</blockquote>\n\n"
        f"Silakan ketik dan kirimkan teks ucapan selamat datang / deskripsi baru ke chat ini.\n\n"
        f"💡 <b>Mendukung:</b>\n"
        f"• Emoji biasa maupun <b>Emoji Animasi Asli Telegram</b> (pilih langsung dari keyboard emoji)\n"
        f"• Format tebal, miring, kutipan, dan link Telegram\n"
        f"• Teks ini langsung tampil saat pembeli menekan /start atau membuka menu Store ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔄 Reset ke Default", callback_data="adm:reset_welcome"),
            InlineKeyboardButton(text="↩️ Menu Kustomisasi", callback_data="adm:customization_menu"),
        ],
        [
            InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu"),
        ]
    ])
    try:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=None)


@router.callback_query(F.data == "adm:reset_welcome")
async def cb_reset_welcome(callback: CallbackQuery):
    await set_welcome_text(db, "")
    await callback.answer("🔄 Deskripsi utama panel direset ke bawaan!", show_alert=True)
    await cb_edit_welcome_prompt(callback)


@router.callback_query(F.data == "adm:menu_icons_menu")
async def cb_menu_icons_menu(callback: CallbackQuery):
    await callback.answer()
    icons = await load_menu_icons(db)
    text = (
        f"🎨 <b>ATUR IKON MENU &amp; NAVIGASI STORE BOT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Pilih salah satu tombol menu di bawah untuk mengubah ikonnya.\n"
        f"Anda dapat menggunakan emoji biasa atau <b>Emoji Animasi Asli Telegram</b> langsung dari keyboard Anda!\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_menu_icons_keyboard(icons),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await callback.message.edit_text(
            text,
            reply_markup=admin_menu_icons_keyboard(icons),
            parse_mode=None,
        )


@router.callback_query(F.data.startswith("adm:set_icon:"))
async def cb_set_icon_prompt(callback: CallbackQuery):
    await callback.answer()
    icon_key = callback.data.split(":", 2)[2]
    cur_val = get_icon(icon_key)
    cur_preview = format_tg_emoji(cur_val, for_html=True)

    admin_pending_input[callback.from_user.id] = {"action": "set_menu_icon", "icon_key": icon_key}

    text = (
        f"🎨 <b>UBAH IKON MENU: <code>{icon_key}</code></b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Ikon saat ini: {cur_preview}\n\n"
        f"Silakan kirimkan emoji baru ke chat ini (pilih emoji biasa atau <b>Emoji Animasi Telegram</b> dari keyboard Anda).\n\n"
        f"Ikon ini akan langsung digunakan pada tombol dan navigasi Store Bot ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="↩️ Kembali ke Daftar Ikon", callback_data="adm:menu_icons_menu"),
            InlineKeyboardButton(text="↩️ Menu Kustomisasi", callback_data="adm:customization_menu"),
        ],
        [
            InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu"),
        ]
    ])
    try:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=None)


@router.callback_query(F.data == "adm:reset_all_icons")
async def cb_reset_all_icons(callback: CallbackQuery):
    for k in DEFAULT_ICONS.keys():
        await db.set_setting(k, "")
    invalidate_icons_cache()
    await callback.answer("🔄 Semua ikon menu direset ke default!", show_alert=True)
    await cb_menu_icons_menu(callback)


@router.callback_query(F.data == "adm:default_desc_prompt")
async def cb_default_desc_prompt(callback: CallbackQuery):
    await callback.answer()
    default_desc = await db.get_setting("default_product_description", "")
    if not default_desc.strip():
        default_desc = (
            "☑️ Activation Link\n"
            "⚡ Instant Delivery\n"
            "🌐 Global Access\n"
            "🛡️ Official & Guaranteed\n"
            "📩 24/7 Customer Support"
        )
    preview = safe_telegram_html(default_desc)

    text = (
        f"📋 <b>TEMPLATE DESKRIPSI DEFAULT PRODUK</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Template saat ini:\n<blockquote>{preview}</blockquote>\n\n"
        f"Template ini dapat diterapkan secara serentak ke semua produk seperti format DC Store (contoh: Activation Link, dsb).\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_default_desc_keyboard(),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await callback.message.edit_text(
            text,
            reply_markup=admin_default_desc_keyboard(),
            parse_mode=None,
        )


@router.callback_query(F.data == "adm:edit_default_desc_prompt")
async def cb_edit_default_desc_prompt(callback: CallbackQuery):
    await callback.answer()
    admin_pending_input[callback.from_user.id] = {"action": "edit_default_desc"}
    default_desc = await db.get_setting("default_product_description", "")
    if not default_desc.strip():
        default_desc = (
            "☑️ Activation Link\n"
            "⚡ Instant Delivery\n"
            "🌐 Global Access\n"
            "🛡️ Official & Guaranteed\n"
            "📩 24/7 Customer Support"
        )
    preview = safe_telegram_html(default_desc)

    text = (
        f"✏️ <b>UBAH TEMPLATE DESKRIPSI DEFAULT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Template saat ini:\n<blockquote>{preview}</blockquote>\n\n"
        f"Silakan ketik dan kirimkan teks template deskripsi baru ke chat ini.\n"
        f"💡 Mendukung emoji biasa, emoji animasi Telegram asli, dan format tebal/miring.\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="↩️ Batal & Kembali", callback_data="adm:default_desc_prompt"),
            InlineKeyboardButton(text="↩️ Menu Kustomisasi", callback_data="adm:customization_menu"),
        ]
    ])
    try:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=None)


@router.callback_query(F.data == "adm:restore_all_supplier_desc")
async def cb_restore_all_supplier_desc(callback: CallbackQuery):
    from core.product_utils import reset_all_products_to_supplier_descriptions
    await callback.answer("🔄 Memproses restore deskripsi semua produk ke supplier...", show_alert=False)
    updated, total = await reset_all_products_to_supplier_descriptions(
        db=db,
        dc_client=digitalcore_client,
        prime_client=prime_client,
    )
    await callback.answer(f"🎉 Berhasil me-restore deskripsi {updated} dari {total} produk ke bawaan asli supplier!", show_alert=True)
    await cb_default_desc_prompt(callback)


@router.callback_query(F.data == "adm:apply_default_desc_all_prompt")
async def cb_apply_default_desc_all_prompt(callback: CallbackQuery):
    await cb_restore_all_supplier_desc(callback)


@router.callback_query(F.data == "adm:reset_default_desc")
async def cb_reset_default_desc(callback: CallbackQuery):
    await db.set_setting("default_product_description", "")
    await callback.answer("🔄 Template deskripsi direset ke standar!", show_alert=True)
    await cb_default_desc_prompt(callback)


@router.message(Command("admin", "menu"))
async def cmd_admin(message: Message):
    if not is_admin(message.from_user.id):
        return
    await cmd_start(message)


@router.message(Command("welcome", "set_welcome"))
async def cmd_welcome(message: Message):
    if not is_admin(message.from_user.id):
        return
    cur_welcome = get_welcome_text() or (
        "👋 <b>Selamat Datang di Heyalk Store!</b>\n\n"
        "Pusat langganan akun premium, tools AI, streaming, dan VPN termurah dengan garansi resmi & proses instan ⚡"
    )
    admin_pending_input[message.from_user.id] = {"action": "set_welcome"}
    text = (
        f"✨ <b>ATUR TEKS / DESKRIPSI UTAMA PANEL STORE BOT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Teks Saat Ini:\n<blockquote>{safe_telegram_html(cur_welcome)}</blockquote>\n\n"
        f"Silakan ketik dan kirimkan teks ucapan selamat datang / deskripsi baru ke chat ini.\n"
        f"💡 Mendukung emoji animasi asli Telegram!"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")]
    ])
    await message.answer(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)


@router.message(Command("icons", "set_icon"))
async def cmd_icons(message: Message):
    if not is_admin(message.from_user.id):
        return
    icons = await load_menu_icons(db)
    text = (
        f"🎨 <b>ATUR IKON MENU &amp; NAVIGASI STORE BOT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Pilih salah satu tombol menu di bawah untuk mengubah ikonnya dengan emoji biasa atau <b>Emoji Animasi Telegram</b>:"
    )
    await message.answer(text, reply_markup=admin_menu_icons_keyboard(icons), parse_mode=ParseMode.HTML)


@router.message(Command("default_desc", "set_default_desc"))
async def cmd_default_desc(message: Message):
    if not is_admin(message.from_user.id):
        return
    default_desc = await db.get_setting("default_product_description", "")
    if not default_desc.strip():
        default_desc = (
            "☑️ Activation Link\n"
            "⚡ Instant Delivery\n"
            "🌐 Global Access\n"
            "🛡️ Official & Guaranteed\n"
            "📩 24/7 Customer Support"
        )
    preview = safe_telegram_html(default_desc)
    text = (
        f"📋 <b>TEMPLATE DESKRIPSI DEFAULT PRODUK</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Template saat ini:\n<blockquote>{preview}</blockquote>"
    )
    await message.answer(text, reply_markup=admin_default_desc_keyboard(), parse_mode=ParseMode.HTML)


# ── Promo Canva Pro Admin Management ─────────────────────────

@router.message(Command("set_canva"))
async def cmd_set_canva_stock(message: Message):
    """Update invite URL for Canva Pro: /set_canva <url>"""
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
        f"Semua member yang klaim di Order Bot sekarang akan mendapatkan link ini.",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("canva_promo", "canva_stats"))
async def cmd_canva_promo_panel(message: Message):
    """Admin interactive panel for managing Canva Pro claim campaign."""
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

    text = (
        f"🎁 <b>PENGATURAN PROMO CANVA PRO GRATIS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 <b>Status Fitur:</b> {'🟢 AKTIF (Tampil di Bot)' if is_enabled else '🔴 NONAKTIF'}\n"
        f"👁️ <b>Tampilan Menu:</b> {'Sembunyikan tombol setelah klaim' if hide_after else 'Ubah jadi [✅ Sudah Diklaim]'}\n"
        f"👥 <b>Total Member Klaim:</b> <b>{stats.get('total_claims', 0)} orang</b>\n\n"
        f"🔗 <b>Link Invite Saat Ini:</b>\n<code>{cur_link}</code>\n\n"
        f"🕒 <b>15 Member Terakhir yang Klaim:</b>\n{recent_txt}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 <i>Ketik <code>/set_canva &lt;url&gt;</code> untuk mengganti link invite secara cepat.</i>\n"
        f"💡 <i>Ketik <code>/reset_canva &lt;user_id&gt;</code> untuk me-reset status klaim akun tertentu.</i>"
    )
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🔴 Nonaktifkan Promo" if is_enabled else "🟢 Aktifkan Promo",
                callback_data="adm:toggle_canva_enabled"
            ),
            InlineKeyboardButton(
                text="👁️ Mode: Tampil Centang" if hide_after else "👁️ Mode: Sembunyi",
                callback_data="adm:toggle_canva_hide"
            ),
        ],
        [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
    ])
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data.in_(["adm:toggle_canva_enabled", "adm:toggle_canva_hide"]))
async def cb_toggle_canva_setting(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    cfg = await db.get_canva_promo_settings()
    if callback.data == "adm:toggle_canva_enabled":
        new_val = "0" if cfg.get("enabled", "1") == "1" else "1"
        await db.set_canva_promo_settings(enabled=new_val)
        await callback.answer(f"Status Promo: {'Aktif' if new_val == '1' else 'Nonaktif'}", show_alert=True)
    elif callback.data == "adm:toggle_canva_hide":
        new_val = "0" if cfg.get("hide_after_claim", "0") == "1" else "1"
        await db.set_canva_promo_settings(hide_after_claim=new_val)
        await callback.answer(f"Mode Tombol: {'Sembunyikan' if new_val == '1' else 'Tampilkan Centang'}", show_alert=True)
    await callback.message.delete()
    await cmd_canva_promo_panel(callback.message)


@router.message(Command("reset_canva"))
async def cmd_reset_canva_stock(message: Message):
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
        await message.answer(f"✅ Status klaim Canva Pro untuk User ID <code>{target_id}</code> berhasil di-reset.", parse_mode=ParseMode.HTML)
    else:
        await message.answer(f"ℹ️ User ID <code>{target_id}</code> belum pernah mengklaim atau data tidak ditemukan.", parse_mode=ParseMode.HTML)


@router.message(Command("set_capcut"))
async def cmd_set_capcut_stock(message: Message):
    """Admin command to update CapCut Pro credentials: /set_capcut email|password"""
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


@router.message(Command("capcut_promo", "capcut_stats"))
async def cmd_capcut_promo_panel(message: Message):
    """Admin interactive panel for managing CapCut Pro claim campaign."""
    if not is_admin(message.from_user.id):
        return
    stats = await db.get_promo_stats("capcut_pro")
    cfg = await db.get_capcut_promo_settings()
    cur_creds = cfg.get("credentials") or cfg.get("link", "-")
    is_enabled = cfg.get("enabled", "1") == "1"
    hide_after = cfg.get("hide_after_claim", "0") == "1"

    recent_lines = []
    for r in stats.get("recent_claims", []):
        name = r.get("first_name") or r.get("username") or str(r.get("user_id"))
        dt = (r.get("claimed_at") or "")[:16].replace("T", " ")
        recent_lines.append(f"• <code>{r.get('user_id')}</code> ({html.escape(name)}) — <i>{dt}</i>")
    recent_txt = "\n".join(recent_lines) if recent_lines else "<i>Belum ada klaim</i>"

    text = (
        f"🎬 <b>PENGATURAN PROMO CAPCUT PRO GRATIS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 <b>Status Fitur:</b> {'🟢 AKTIF (Tampil di Bot)' if is_enabled else '🔴 NONAKTIF'}\n"
        f"👁️ <b>Tampilan Menu:</b> {'Sembunyikan tombol setelah klaim' if hide_after else 'Ubah jadi [✅ Sudah Diklaim]'}\n"
        f"👥 <b>Total Member Klaim:</b> <b>{stats.get('total_claims', 0)} orang</b>\n\n"
        f"🔑 <b>Kredensial Login Saat Ini:</b>\n<code>{cur_creds}</code>\n\n"
        f"🕒 <b>15 Member Terakhir yang Klaim:</b>\n{recent_txt}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 <i>Ketik <code>/set_capcut &lt;email|password&gt;</code> untuk mengganti akun login.</i>\n"
        f"💡 <i>Ketik <code>/toggle_capcut</code> untuk on/off cepat promo kapan saja.</i>\n"
        f"💡 <i>Ketik <code>/reset_capcut &lt;user_id&gt;</code> untuk me-reset status klaim akun tertentu.</i>"
    )
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🔴 Nonaktifkan Promo" if is_enabled else "🟢 Aktifkan Promo",
                callback_data="adm:toggle_capcut_enabled"
            ),
            InlineKeyboardButton(
                text="👁️ Mode: Tampil Centang" if hide_after else "👁️ Mode: Sembunyi",
                callback_data="adm:toggle_capcut_hide"
            ),
        ],
        [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
    ])
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data.in_(["adm:toggle_capcut_enabled", "adm:toggle_capcut_hide"]))
async def cb_toggle_capcut_setting(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    cfg = await db.get_capcut_promo_settings()
    if callback.data == "adm:toggle_capcut_enabled":
        new_val = "0" if cfg.get("enabled", "1") == "1" else "1"
        await db.set_capcut_promo_settings(enabled=new_val)
        await callback.answer(f"Status CapCut Promo: {'Aktif' if new_val == '1' else 'Nonaktif'}", show_alert=True)
    elif callback.data == "adm:toggle_capcut_hide":
        new_val = "0" if cfg.get("hide_after_claim", "0") == "1" else "1"
        await db.set_capcut_promo_settings(hide_after_claim=new_val)
        await callback.answer(f"Mode Tombol: {'Sembunyikan' if new_val == '1' else 'Tampilkan Centang'}", show_alert=True)
    await callback.message.delete()
    await cmd_capcut_promo_panel(callback.message)


@router.message(Command("reset_capcut"))
async def cmd_reset_capcut_stock(message: Message):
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
        await message.answer(f"✅ Status klaim CapCut Pro untuk User ID <code>{target_id}</code> berhasil di-reset.", parse_mode=ParseMode.HTML)
    else:
        await message.answer(f"ℹ️ User ID <code>{target_id}</code> belum pernah mengklaim atau data tidak ditemukan.", parse_mode=ParseMode.HTML)


@router.message(Command("toggle_capcut", "capcut_toggle"))
async def cmd_toggle_capcut_stock(message: Message):
    if not is_admin(message.from_user.id):
        return
    cfg = await db.get_capcut_promo_settings()
    new_state = "0" if cfg.get("enabled", "1") == "1" else "1"
    await db.set_capcut_promo_settings(enabled=new_state)
    status_str = "🟢 <b>AKTIF</b> (Tampil di menu utama pembeli)" if new_state == "1" else "🔴 <b>NONAKTIF</b> (Disembunyikan dari menu)"
    await message.answer(
        f"🔄 <b>Status Promo CapCut Pro Berhasil Diubah!</b>\n\n"
        f"🔘 Status Sekarang: {status_str}\n\n"
        f"💡 <i>Ketik <code>/toggle_capcut</code> lagi untuk mengubah status kapan saja.</i>",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("toggle_canva", "canva_toggle"))
async def cmd_toggle_canva_stock(message: Message):
    if not is_admin(message.from_user.id):
        return
    cfg = await db.get_canva_promo_settings()
    new_state = "0" if cfg.get("enabled", "1") == "1" else "1"
    await db.set_canva_promo_settings(enabled=new_state)
    status_str = "🟢 <b>AKTIF</b> (Tampil di menu utama pembeli)" if new_state == "1" else "🔴 <b>NONAKTIF</b> (Disembunyikan dari menu)"
    await message.answer(
        f"🔄 <b>Status Promo Canva Pro Berhasil Diubah!</b>\n\n"
        f"🔘 Status Sekarang: {status_str}\n\n"
        f"💡 <i>Ketik <code>/toggle_canva</code> lagi untuk mengubah status kapan saja.</i>",
        parse_mode=ParseMode.HTML,
    )


@router.callback_query(F.data == "adm:products_screen")
async def cb_products_screen(callback: CallbackQuery):
    await callback.answer()
    products = await db.get_all_products(enabled_only=False)
    text = (
        "📦 *KELOLA KATALOG & HARGA JUAL PRODUK*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Ketuk salah satu produk di bawah ini untuk mengatur:\n"
        "• Menaikkan/menurunkan harga jual\n"
        "• Menambah/mengurangi stok\n"
        "• Mengaktifkan/menyembunyikan produk di Store\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_product_list_keyboard(products, page=0),
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        logger.debug(f"Products screen edit notice: {e}")


@router.callback_query(F.data.startswith("adm_ppage:"))
async def cb_adm_ppage(callback: CallbackQuery):
    try:
        page = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        page = 0

    products = await db.get_all_products(enabled_only=False)
    import math
    per_page = 8
    total_pages = max(1, math.ceil(len(products) / per_page))
    page = max(0, min(page, total_pages - 1))

    text = (
        f"📦 *KELOLA KATALOG & HARGA JUAL PRODUK* (Hal. {page + 1}/{total_pages})\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Ketuk salah satu produk di bawah ini untuk mengatur:\n"
        "• Menaikkan/menurunkan harga jual\n"
        "• Menambah/mengurangi stok\n"
        "• Mengaktifkan/menyembunyikan produk di Store\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_product_list_keyboard(products, page=page),
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        logger.debug(f"Admin product pagination notice: {e}")

    await callback.answer()


@router.callback_query(F.data == "noop")
async def cb_admin_noop(callback: CallbackQuery):
    """Silent callback for pagination pills and counters."""
    await callback.answer()



@router.callback_query(F.data.startswith("adm_prod:view:"))
async def cb_adm_prod_view(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    status_str = "🟢 Aktif di Store" if p.enabled else "⚪ Dinonaktifkan (Disembunyikan)"
    stock_badge = f"{p.stock} unit" if p.stock > 0 else "0 (Habis)"
    profit_margin = p.profit_margin
    emoji_html = format_tg_emoji(p.emoji or "📦", for_html=True)
    dur_str = f" ({html.escape(p.duration)})" if p.duration else ""
    raw_desc = (p.description or "").strip()
    if raw_desc:
        desc_snippet = safe_telegram_html(raw_desc[:100] + ("..." if len(raw_desc) > 100 else ""))
    else:
        desc_snippet = "(Belum ada deskripsi khusus)"

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    modal_idr = int(round(p.supplier_price * usd_rate))
    jual_idr = int(round(p.our_price * usd_rate))
    profit_idr = int(round(p.profit_per_unit * usd_rate))

    modal_idr_str = f"Rp {modal_idr:,}".replace(",", ".")
    jual_idr_str = f"Rp {jual_idr:,}".replace(",", ".")
    profit_sign = "+" if profit_idr >= 0 else ""
    profit_idr_str = f"{profit_sign}Rp {abs(profit_idr):,}".replace(",", ".")
    price_lock_tag = " 🔒 <b>(Kustom Terkunci)</b>" if getattr(p, "is_custom_price", False) else " ⚡ <i>(Auto-Margin)</i>"
    name_lock_tag = " 🔒 <b>(Kustom Terkunci)</b>" if getattr(p, "is_custom_name", False) else ""

    text = (
        f"⚙️ <b>PENGATURAN PRODUK</b>\n"
        f"{emoji_html} <b>{html.escape(p.name)}</b>{dur_str}{name_lock_tag}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📂 Kategori: <code>{html.escape(p.category)}</code>\n"
        f"🏢 Supplier: <code>{html.escape(p.supplier_id)}</code>\n"
        f"💸 Harga Modal: <b>{modal_idr_str}</b> <code>(${p.supplier_price:.2f})</code>\n"
        f"💰 Harga Jual: <b>{jual_idr_str}</b> <code>(${p.our_price:.2f})</code>{price_lock_tag}\n"
        f"📈 Keuntungan: <b>{profit_idr_str}</b> <code>(+${p.profit_per_unit:.2f} / {profit_margin:.1f}% margin)</code>\n"
        f"📦 Stok Tersedia: <b>{stock_badge}</b>\n"
        f"📊 Status: <b>{status_str}</b>\n"
        f"📝 Deskripsi: <i>{desc_snippet}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Gunakan tombol di bawah untuk menyesuaikan nilai secara instan:"
    )
    await callback.message.edit_text(
        text,
        reply_markup=admin_product_detail_keyboard(p, usd_rate=usd_rate),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:name_prompt:"))
async def cb_adj_name_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    admin_pending_input[callback.from_user.id] = {"action": "edit_name", "product_id": prod_id}

    text = (
        f"✏️ <b>UBAH NAMA PRODUK: {html.escape(p.name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Nama saat ini: <b>{html.escape(p.name)}</b>\n\n"
        f"Ketik nama produk baru langsung di chat ini (contoh: <code>Notion Business</code> atau <code>YouTube Premium</code>).\n\n"
        f"🔒 <i>Nama kustom ini akan dikunci permanen oleh sistem dan TIDAK AKAN pernah diubah atau ter-reset kembali oleh auto-sync restock supplier!</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:price:"))
async def cb_adj_price(callback: CallbackQuery):
    parts = callback.data.split(":")
    prod_id = int(parts[2])
    delta = float(parts[3])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    new_price = max(0.01, round(p.our_price + delta, 2))
    await db.update_product_price(p.id, new_price, is_custom_price=True)
    p.our_price = new_price
    p.is_custom_price = True

    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    new_idr = int(round(new_price * usd_rate))
    new_idr_str = f"Rp {new_idr:,}".replace(",", ".")
    profit_idr = int(round(p.profit_per_unit * usd_rate))
    profit_sign = "+" if profit_idr >= 0 else ""
    profit_idr_str = f"{profit_sign}Rp {abs(profit_idr):,}".replace(",", ".")

    await callback.answer(f"✅ Harga: {new_idr_str} (${new_price:.2f}) | Untung: {profit_idr_str} (+${p.profit_per_unit:.2f})", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:stock:"))
async def cb_adj_stock(callback: CallbackQuery):
    parts = callback.data.split(":")
    prod_id = int(parts[2])
    delta = int(parts[3])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    new_stock = max(0, p.stock + delta)
    await db.update_stock(p.supplier_id, p.supplier_product_id, new_stock)
    p.stock = new_stock
    await callback.answer(f"✅ Stok diperbarui: {new_stock} unit", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:toggle:"))
async def cb_adj_toggle(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    new_enabled = not p.enabled
    await db.update_product_status(p.id, new_enabled, reason="" if new_enabled else "manual")
    if not new_enabled:
        await db.set_product_always_enabled(p.id, False)
    p.enabled = new_enabled
    state_str = "diaktifkan kembali di Store! 🟢" if new_enabled else "disembunyikan dari Store! ⚪"
    await callback.answer(f"✅ Produk {state_str}", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:price_prompt:"))
async def cb_adj_price_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    admin_pending_input[callback.from_user.id] = {"action": "edit_price", "product_id": prod_id}
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    cur_idr = int(round(p.our_price * usd_rate))
    cur_idr_str = f"Rp {cur_idr:,}".replace(",", ".")

    text = (
        f"💵 <b>ATUR HARGA JUAL MANUAL: {html.escape(p.name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Harga saat ini: <b>{cur_idr_str}</b> <code>(${p.our_price:.2f})</code>\n\n"
        f"Ketik harga jual baru langsung di chat ini.\n\n"
        f"💡 <b>Contoh format yang didukung:</b>\n"
        f"• <code>35000</code> atau <code>35rb</code> (untuk Rp 35.000)\n"
        f"• <code>$2.50</code> atau <code>2.50</code> (untuk USD $2.50)\n\n"
        f"🔒 <i>Harga kustom ini akan dikunci permanen dan TIDAK AKAN pernah kembali/reset ke harga awal saat ada update restok atau auto-sync!</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:cost_prompt:"))
async def cb_adj_cost_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    admin_pending_input[callback.from_user.id] = {"action": "edit_cost", "product_id": prod_id}
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    cur_idr = int(round(p.supplier_price * usd_rate))
    cur_idr_str = f"Rp {cur_idr:,}".replace(",", ".")

    text = (
        f"💸 <b>ATUR HARGA MODAL (HPP): {html.escape(p.name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Modal saat ini: <b>{cur_idr_str}</b> <code>(${p.supplier_price:.2f})</code>\n"
        f"Supplier: <code>{html.escape(p.supplier_id)}</code>\n\n"
        f"Ketik modal baru langsung di chat ini.\n\n"
        f"💡 <b>Contoh format yang didukung:</b>\n"
        f"• <code>20000</code> atau <code>20rb</code> atau <code>20k</code> (untuk Rp 20.000)\n"
        f"• <code>$1.20</code> atau <code>1.20</code> (untuk USD $1.20)\n\n"
        f"<i>Harga modal ini akan diperbarui dan dijadikan dasar perhitungan margin laba.</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()



@router.callback_query(F.data.startswith("adj:emoji_prompt:"))
async def cb_emoji_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    admin_pending_input[callback.from_user.id] = {"action": "edit_emoji", "product_id": prod_id}
    cur_emoji = format_tg_emoji(p.emoji or "📦", for_html=True)

    text = (
        f"🎭 <b>ATUR IKON / EMOJI UTAMA PRODUK: {html.escape(p.name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Ikon saat ini: {cur_emoji}\n\n"
        f"Silakan kirimkan emoji baru langsung ke chat ini.\n\n"
        f"💡 <b>Mendukung:</b>\n"
        f"• Emoji Animasi Asli Telegram (pilih langsung dari keyboard Telegram Anda)\n"
        f"• Emoji Unicode biasa (contoh: ⚡, 🤖, 💎, 🔑)\n\n"
        f"Ikon ini akan muncul di daftar produk &amp; kartu rincian produk Store Bot ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:apply_default_desc:"))
async def cb_apply_default_desc_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    default_desc = await db.get_setting("default_product_description", "")
    if not default_desc.strip() or default_desc.strip() in ("⚡", "⚡️") or len(re.sub(r"[^\w\d]", "", default_desc)) < 2:
        default_desc = (
            "• Akun resmi & legal bergaransi\n"
            "• Pengiriman otomatis instan via bot\n"
            "• Akses global tanpa kendala VPN"
        )

    preview_desc = safe_telegram_html(default_desc)

    text = (
        f"📋 <b>TERAPKAN SPESIFIKASI DEFAULT (KOTAK BAWAH)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Target Produk: <b>{html.escape(p.name)}</b>\n\n"
        f"Template Spesifikasi:\n<blockquote>{preview_desc}</blockquote>\n\n"
        f"⚠️ <b>PERHATIAN:</b> Opsi ini akan mengganti rincian teks spesifikasi (kotak bawah) produk.\n"
        f"💡 <i>Jika ingin menyamakan fitur/ikon (kotak atas), gunakan tombol <b>'📋 Duplikat Fitur Atas ke Semua'</b> di menu produk.</i>\n\n"
        f"Pilih salah satu tindakan di bawah:"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎯 Terapkan ke Produk Ini Saja", callback_data=f"adj:do_apply_desc_one:{prod_id}"),
        ],
        [
            InlineKeyboardButton(text="⚡ Terapkan ke SEMUA Produk", callback_data=f"adj:do_apply_desc_all:{prod_id}"),
        ],
        [
            InlineKeyboardButton(text="↩️ Kembali ke Produk", callback_data=f"adm_prod:view:{prod_id}"),
        ]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data.startswith("adj:do_apply_desc_one:"))
async def cb_do_apply_desc_one(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    default_desc = await db.get_setting("default_product_description", "")
    if not default_desc.strip() or default_desc.strip() in ("⚡", "⚡️") or len(re.sub(r"[^\w\d]", "", default_desc)) < 2:
        default_desc = (
            "• Akun resmi & legal bergaransi\n"
            "• Pengiriman otomatis instan via bot\n"
            "• Akses global tanpa kendala VPN"
        )

    await db.update_product_description(prod_id, default_desc)
    await callback.answer("✅ Spesifikasi berhasil diterapkan ke produk ini!", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:do_apply_desc_all:"))
async def cb_do_apply_desc_all(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    default_desc = await db.get_setting("default_product_description", "")
    if not default_desc.strip() or default_desc.strip() in ("⚡", "⚡️") or len(re.sub(r"[^\w\d]", "", default_desc)) < 2:
        default_desc = (
            "• Akun resmi & legal bergaransi\n"
            "• Pengiriman otomatis instan via bot\n"
            "• Akses global tanpa kendala VPN"
        )

    products = await db.get_all_products(enabled_only=False)
    for prod in products:
        await db.update_product_description(prod.id, default_desc)

    await callback.answer(f"🎉 Berhasil menerapkan spesifikasi ke {len(products)} produk!", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:reset:"))
async def cb_adj_reset(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    await db.update_product_price(p.id, p.supplier_price, is_custom_price=False)
    p.our_price = p.supplier_price
    p.is_custom_price = False
    await callback.answer(f"✅ Harga di-reset ke modal: ${p.supplier_price:.2f}", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:reset_desc:"))
async def cb_adj_reset_desc(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    from core.product_utils import reset_product_to_supplier_description
    ok, new_desc = await reset_product_to_supplier_description(
        db=db,
        product_id=p.id,
        dc_client=digitalcore_client,
        prime_client=prime_client,
    )
    p.description = new_desc
    await callback.answer("✅ Deskripsi direset sesuai deskripsi asli supplier!", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data.startswith("adj:reset_name:"))
async def cb_adj_reset_name(callback: CallbackQuery):
    prod_id = int(callback.data.split(":")[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    from core.digitalcore_client import PRODUCT_METADATA
    orig_name = ""
    if p.supplier_id == "digitalcore":
        meta = PRODUCT_METADATA.get(p.supplier_product_id, {})
        orig_name = meta.get("name") or p.supplier_product_id.replace("_", " ").title()
    elif p.supplier_id in ("prime_digital", "nanolaroma"):
        orig_name = p.supplier_product_id.replace("_", " ").title()
    if not orig_name:
        orig_name = p.supplier_product_id.replace("_", " ").title()

    await db.update_product_name(p.id, orig_name, is_custom_name=False)
    p.name = orig_name
    p.is_custom_name = False
    await callback.answer(f"✅ Nama direset ke nama asli supplier: {orig_name}", show_alert=True)
    await cb_adm_prod_view(callback)


@router.callback_query(F.data == "adm:balance_screen")
async def cb_balance_screen(callback: CallbackQuery):
    await callback.answer("🔄 Mengecek saldo modal supplier...")

    # Ambil baseline saldo yang tersimpan di database terlebih dahulu
    suppliers = await db.get_all_suppliers()
    dc_sup = next((s for s in suppliers if s.id == "digitalcore"), None)
    prime_sup = next((s for s in suppliers if s.id == "prime_digital"), None)

    dc_bal = dc_sup.deposit_balance if dc_sup else 0.0
    prime_bal = prime_sup.deposit_balance if prime_sup else 0.0

    # Lakukan sinkronisasi ke API upstream secara paralel dengan timeout memadai
    async def fetch_dc():
        nonlocal dc_bal
        if digitalcore_client:
            try:
                me = await asyncio.wait_for(digitalcore_client.get_me(), timeout=4.0)
                if me.get("success") and "balance" in me:
                    dc_bal = float(me.get("balance", 0.0))
                    await db.update_supplier_balance("digitalcore", dc_bal, "api_sync", 0, notes="Auto sync on balance screen")
            except Exception as e:
                logger.debug(f"DC balance sync note: {e}")

    async def fetch_prime():
        nonlocal prime_bal
        if prime_client:
            try:
                p_res = await asyncio.wait_for(prime_client.get_balance(), timeout=4.0)
                if p_res.get("success") and "balance" in p_res:
                    prime_bal = float(p_res.get("balance", 0.0))
                    await db.update_supplier_balance("prime_digital", prime_bal, "api_sync", 0, notes="Auto sync on balance screen")
            except Exception as e:
                logger.debug(f"Prime balance sync note: {e}")

    await asyncio.gather(fetch_dc(), fetch_prime(), return_exceptions=True)

    # Refresh data supplier dari database setelah update
    suppliers = await db.get_all_suppliers()
    dc_sup = next((s for s in suppliers if s.id == "digitalcore"), None)
    prime_sup = next((s for s in suppliers if s.id == "prime_digital"), None)
    if dc_sup:
        dc_bal = dc_sup.deposit_balance
    if prime_sup:
        prime_bal = prime_sup.deposit_balance

    def get_status_badge(bal: float, min_alert: float = 5.0) -> str:
        if bal >= min_alert:
            return f"🟢 Siap Fulfill (${bal:.2f})"
        elif bal > 0:
            return f"🟡 Saldo Menipis (${bal:.2f})"
        else:
            return "🔴 Modal Kosong ($0.00)"

    dc_status = get_status_badge(dc_bal, dc_sup.min_balance_alert if dc_sup else 5.0)
    prime_status = get_status_badge(prime_bal, prime_sup.min_balance_alert if prime_sup else 10.0)

    text = (
        "💰 *KONTROL SALDO & MODAL SUPPLIER (REAL-TIME)*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pantau modal deposit riil pada supplier upstream Anda.\n"
        "Sistem auto-order ke supplier membutuhkan saldo deposit riil yang mencukupi.\n\n"
        f"⚡ *DigitalCore Store (@DCoreStoreBot):*\n"
        f"  • Saldo Real: *${dc_bal:.2f}*\n"
        f"  • Status: {dc_status}\n\n"
        f"💎 *Prime Digital AI (@PrimeDigitalAI):*\n"
        f"  • Saldo Real: *${prime_bal:.2f}*\n"
        f"  • Status: {prime_status}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👉 *Panduan Top-Up Real:*\n"
        "Top-up modal asli harus diselesaikan langsung di bot/web supplier masing-masing (via QRIS / Crypto / USDT). Tekan tombol [ 💳 Cara Top Up Real ] untuk petunjuk deposit."
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_balance_screen_keyboard(suppliers),
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        logger.debug(f"Balance screen edit notice: {e}")


@router.callback_query(F.data.startswith("adm_ord:verify:"))
@router.callback_query(F.data.startswith("adm_ord:retry:"))
async def cb_adm_order_verify(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    if order.status == OrderStatus.DELIVERED:
        await callback.answer("Pesanan ini sudah berhasil dikirim ke pembeli.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    prod_title = product.display_name() if product else f"Produk #{order.product_id}"

    await callback.answer("⚙️ Memverifikasi & mengecek modal supplier...", show_alert=False)

    if not engine:
        await callback.message.reply("❌ Error: Order engine belum diinisialisasi.")
        return

    res = await engine.process_verified_order(order_id)

    if res.get("success"):
        updated_order = await db.get_order(order_id)
        if updated_order and (updated_order.supplier_id == "topup" or updated_order.product_id == 0):
            text = (
                f"🎉 <b>TOP-UP SALDO BERHASIL DISETUJUI &amp; DITAMBAHKAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>ID Transaksi:</b> <code>#TOPUP-{order.id:06d}</code>\n"
                f"👤 <b>Pelanggan:</b> @{html.escape(order.customer_username or 'N/A')} (ID: <code>{order.customer_id}</code>)\n"
                f"💰 <b>Nominal Ditambahkan:</b> <b>${order.our_price:.2f} USD</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"✅ <i>Saldo telah otomatis masuk ke akun pelanggan dan notifikasi telah terkirim ke Telegram pembeli ⚡</i>"
            )
            buttons = [
                [
                    InlineKeyboardButton(text="⏳ Antrian Tertunggu", callback_data="adm:orders_pending"),
                    InlineKeyboardButton(text="📜 Riwayat Order", callback_data="adm:orders_history:0"),
                ]
            ]
            try:
                await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=ParseMode.HTML)
            except Exception:
                await callback.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=ParseMode.HTML)
            return

        creds_snippet = ""
        if updated_order and updated_order.delivery_data:
            creds_snippet = (
                f"\n\n🔑 <b>Kredensial / Akun Terkirim:</b>\n"
                f"<blockquote><pre><code>{html.escape(str(updated_order.delivery_data))}</code></pre></blockquote>"
            )
        text = (
            f"🎉 <b>PESANAN BERHASIL DIVERIFIKASI &amp; TERKIRIM!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
            f"📦 <b>Produk:</b> <b>{html.escape(prod_title)}</b>\n"
            f"👤 <b>Pembeli:</b> @{html.escape(order.customer_username or 'N/A')} (ID: <code>{order.customer_id}</code>)\n"
            f"🏢 <b>Supplier:</b> <code>{html.escape(order.supplier_id)}</code>\n"
            f"💸 <b>Modal Terpakai:</b> <b>${order.supplier_price:.2f}</b>\n"
            f"💰 <b>Keuntungan Toko:</b> <b>+${order.profit:.2f}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✅ <i>Data akun / lisensi resmi telah otomatis terkirim langsung ke chat pembeli ⚡</i>"
            f"{creds_snippet}"
        )
        buttons = [
            [
                InlineKeyboardButton(text="🔍 Rincian Pesanan", callback_data=f"adm_ord:view:{order.id}"),
                InlineKeyboardButton(text="📥 File Kredensial (.txt)", callback_data=f"adm_ord:file:{order.id}"),
            ],
            [
                InlineKeyboardButton(text="⏳ Antrian Tertunggu", callback_data="adm:orders_pending"),
                InlineKeyboardButton(text="📜 Riwayat Order", callback_data="adm:orders_history:0"),
            ]
        ]
        try:
            await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=ParseMode.HTML)

    elif res.get("reason") == "insufficient_balance":
        cur_bal = res.get("current_balance", 0.0)
        needed = res.get("needed_balance", order.supplier_price)
        sup_name = res.get("supplier_name", order.supplier_id)

        hold_text = (
            f"🚨 *ORDERAN BARU MASUK — SALDO MODAL DIPERLUKAN!*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 *ID Pesanan:* `#ORD-{order.id:06d}`\n"
            f"📦 *Produk:* *{prod_title}*\n"
            f"🏢 *Mitra Supplier:* `{order.supplier_id}` ({sup_name})\n"
            f"💸 *Modal Dibutuhkan:* *${needed:.2f} USD*\n"
            f"💰 *Saldo Modal Real Saat Ini:* *${cur_bal:.2f} USD*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⚠️ *Status Pesanan: DITAHAN (Menunggu Saldo Modal)*\n"
            f"Pembayaran pembeli berhasil diverifikasi, namun saldo modal upstream kosong/kurang sehingga auto-order ditahan sementara.\n\n"
            f"👉 *Langkah Tindakan:*\n"
            f"1. Lakukan deposit modal ke akun supplier `{sup_name}`.\n"
            f"2. Setelah deposit masuk, tekan tombol di bawah untuk proses pesanan pembeli:"
        )
        buttons = [
            [
                InlineKeyboardButton(
                    text="🔄 Cek Modal & Proses Ulang Order",
                    callback_data=f"adm_ord:retry:{order.id}"
                ),
                InlineKeyboardButton(
                    text="🧪 Selesaikan Cepat (Kirim Manual/Test)",
                    callback_data=f"adm_ord:fulfill_test:{order.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💳 Cara Top Up Real",
                    callback_data=f"adm_ord:guide:{order.supplier_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Tolak / Batalkan",
                    callback_data=f"adm_ord:reject:{order.id}"
                )
            ]
        ]

        try:
            await callback.message.edit_text(
                hold_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                parse_mode=ParseMode.MARKDOWN,
            )
        except Exception:
            await callback.message.answer(
                hold_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                parse_mode=ParseMode.MARKDOWN,
            )

        # Notify Customer on order_bot (pure store language, zero supplier mentions)
        if order_bot and order.customer_id:
            cust_text = (
                f"✅ *PEMBAYARAN ANDA TELAH DIVERIFIKASI!*\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 *ID Pesanan:* `ORD-{order.id:06d}`\n"
                f"📦 *Produk:* *{prod_title}*\n"
                f"⚙️ *Status:* *Sedang Dalam Antrian Pemrosesan...*\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Pesanan Anda telah masuk antrian prioritas dan sedang diproses otomatis oleh sistem ⚡\n\n"
                f"Data akun / lisensi resmi Anda akan *langsung terkirim ke chat ini* begitu selesai disiapkan.\n"
                f"Terima kasih atas kepercayaan Anda di HeyAlk Store! 🙏"
            )
            try:
                await order_bot.send_message(order.customer_id, cust_text, parse_mode=ParseMode.MARKDOWN)
            except Exception as e:
                logger.error(f"Failed to notify customer of verified status: {e}")

    else:
        err = res.get("error", res.get("reason", "Unknown Error"))
        fail_text = (
            f"⚠️ *GAGAL AUTO-ORDER KE SUPPLIER*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 *ID Pesanan:* `#ORD-{order.id:06d}`\n"
            f"🏢 *Supplier:* `{order.supplier_id}`\n"
            f"❌ *Pesan Error:* `{err}`\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Pesanan berstatus *DITAHAN*. Silakan periksa akun supplier Anda lalu tekan tombol coba lagi:"
        )
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        buttons = [
            [
                InlineKeyboardButton(
                    text="🔄 Coba Beli Lagi",
                    callback_data=f"adm_ord:retry:{order.id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Tolak / Batalkan",
                    callback_data=f"adm_ord:reject:{order.id}"
                )
            ]
        ]
        try:
            await callback.message.edit_text(
                fail_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                parse_mode=ParseMode.MARKDOWN,
            )
        except Exception:
            await callback.message.answer(
                fail_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                parse_mode=ParseMode.MARKDOWN,
            )


@router.callback_query(F.data.startswith("adm_ord:reject:"))
async def cb_adm_order_reject(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    await db.update_order_status(order_id, OrderStatus.CANCELLED)
    order.status = OrderStatus.CANCELLED

    await callback.message.edit_text(
        f"❌ *PESANAN DITOLAK & DIBATALKAN*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🧾 *ID Pesanan:* `#ORD-{order_id:06d}`\n"
        f"👤 *Pembeli:* `{order.customer_id}`\n"
        f"Status pesanan telah diubah menjadi dibatalkan.",
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer("Pesanan dibatalkan.", show_alert=True)

    if order_bot and order.customer_id:
        cust_msg = (
            f"❌ *PEMBAYARAN TIDAK TERVERIFIKASI*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 *ID Pesanan:* `ORD-{order_id:06d}`\n"
            f"Pesanan ini telah dibatalkan karena mutasi pembayaran tidak ditemukan atau tidak valid.\n\n"
            f"Jika Anda sudah transfer, mohon hubungi admin @heyalkaaaa disertai bukti transfer yang valid agar dapat dicek manual 🙏\n"
            f"━━━━━━━━━━━━━━━━━━━━"
        )
        try:
            await order_bot.send_message(order.customer_id, cust_msg, parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            logger.error(f"Failed to notify customer of rejected order: {e}")


@router.callback_query(F.data.startswith("adm_ord:fulfill_test:"))
async def cb_adm_order_fulfill_test(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    sample_creds = engine.generate_sample_credentials(product) if engine else "License: HEYALK-PRO-DEMO-2026"
    res = await engine.fulfill_order_manually(order_id, sample_creds) if engine else {"success": False}

    if res.get("success"):
        p_name = html.escape(product.display_name() if product else f"#{order.product_id}")
        text = (
            f"🎉 <b>PESANAN BERHASIL DISELESAIKAN &amp; KREDENSIAL TERKIRIM!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
            f"📦 <b>Produk:</b> <b>{p_name}</b>\n"
            f"👤 <b>Pembeli:</b> @{html.escape(order.customer_username or 'N/A')} (ID: <code>{order.customer_id}</code>)\n"
            f"🔑 <b>Kredensial Terkirim:</b>\n"
            f"<blockquote><pre><code>{html.escape(sample_creds)}</code></pre></blockquote>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✅ <i>Kredensial telah sukses dikirim langsung ke chat pembeli &amp; notifikasi file telah diteruskan!</i>"
        )
        buttons = [
            [
                InlineKeyboardButton(text="🔍 Rincian Pesanan", callback_data=f"adm_ord:view:{order.id}"),
                InlineKeyboardButton(text="📥 File Kredensial (.txt)", callback_data=f"adm_ord:file:{order.id}"),
            ],
            [
                InlineKeyboardButton(text="⏳ Antrian Tertunggu", callback_data="adm:orders_pending"),
                InlineKeyboardButton(text="📜 Riwayat Order", callback_data="adm:orders_history:0"),
            ]
        ]
        try:
            await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=ParseMode.HTML)
        except Exception:
            await callback.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode=ParseMode.HTML)
        await callback.answer("✅ Pesanan berhasil diselesaikan & terkirim ke pembeli!", show_alert=True)
    else:
        await callback.answer("❌ Gagal menyelesaikan pesanan.", show_alert=True)


@router.callback_query(F.data.startswith("adm_ord:guide:"))
async def cb_adm_topup_guide(callback: CallbackQuery):
    sup_id = callback.data.split(":")[2]
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    if "prime" in sup_id:
        text = (
            "💳 *PANDUAN TOP UP MODAL REAL — PRIME DIGITAL AI*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Untuk mengisi modal riil pada akun supplier Prime Digital AI:\n\n"
            "1️⃣ *Buka Akun Resmi Supplier:*\n"
            "   👉 Bot: @PrimeDigitalAI\n"
            "   👉 Web: https://prime-digital-ai.com/manual/\n\n"
            "2️⃣ *Menu Top Up Saldo Reseller:*\n"
            "   Pilih menu Deposit Saldo / Add Balance di platform supplier.\n\n"
            "3️⃣ *Pilih Metode Pembayaran:*\n"
            "   Lakukan transfer via QRIS, Bank, atau Crypto/USDT sesuai instruksi supplier.\n\n"
            "4️⃣ *Sinkronkan Saldo:*\n"
            "   Setelah deposit masuk, tekan tombol [ 🔄 Cek Saldo Real Upstream ] di panel Heyalk. Saldo modal akan terupdate seketika ⚡\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
    else:
        text = (
            "💳 *PANDUAN TOP UP MODAL REAL — DIGITALCORE*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Untuk mengisi modal riil pada akun supplier DigitalCore:\n\n"
            "1️⃣ *Buka Akun Resmi Supplier:*\n"
            "   👉 Bot: @DCoreStoreBot\n"
            "   👉 Web: https://digitalcore.top\n\n"
            "2️⃣ *Menu Top Up Saldo / Deposit:*\n"
            "   Ketik `/start` di @DCoreStoreBot lalu klik tombol `💰 Saldo / Deposit`.\n\n"
            "3️⃣ *Pilih Metode Pembayaran:*\n"
            "   Transfer via QRIS Instant, USDT (TRC20/BEP20), atau Crypto.\n\n"
            "4️⃣ *Sinkronkan Saldo:*\n"
            "   Setelah deposit terkonfirmasi di @DCoreStoreBot, kembali ke bot Heyalk dan tekan [ 🔄 Cek Saldo Real Upstream ] untuk sinkronisasi otomatis ⚡\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Cek Saldo Real Upstream", callback_data="adm:balance_screen")],
        [InlineKeyboardButton(text="🔙 Kembali", callback_data="adm:balance_screen")],
    ])
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.MARKDOWN)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.MARKDOWN)
    await callback.answer()


# ── Admin Order Queue & History Handlers ──────────────────

@router.callback_query(F.data.in_(["adm:orders_pending", "adm:orders_screen"]))
async def cb_adm_orders_pending(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    orders = await db.get_pending_orders(limit=30)
    all_prods = await db.get_all_products(enabled_only=False)
    prods_map = {p.id: p for p in all_prods}
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)

    if not orders:
        text = (
            "✅ *TIDAK ADA ORDERAN TERTUNGGU*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Semua pesanan pembeli saat ini dalam status selesai atau terverifikasi.\n"
            "Tidak ada antrian pembayaran yang menunggu tindakan Anda ⚡\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
    else:
        text = (
            f"⏳ *ANTRIAN ORDERAN MENUNGGU KONFIRMASI ({len(orders)})*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Berikut pesanan yang membutuhkan verifikasi pembayaran atau proses modal supplier.\n"
            f"Pilih salah satu pesanan di bawah untuk memeriksa rincian & verifikasi instan:\n"
            f"━━━━━━━━━━━━━━━━━━━━"
        )

    await callback.message.edit_text(
        text,
        reply_markup=admin_pending_orders_keyboard(orders, prods_map, usd_rate=usd_rate),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:orders_history:"))
async def cb_adm_orders_history(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        page = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        page = 0

    import math
    all_recent = await db.get_recent_orders(limit=100)
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    all_prods = await db.get_all_products(enabled_only=False)
    prods_map = {p.id: p for p in all_prods}

    per_page = 7
    total_pages = max(1, math.ceil(len(all_recent) / per_page))
    page = max(0, min(page, total_pages - 1))
    start = page * per_page
    page_orders = all_recent[start:start + per_page]

    text = (
        f"📜 *RIWAYAT ORDERAN TOKO* (Hal. {page + 1}/{total_pages})\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Total Riwayat: *{len(all_recent)} pesanan tercatat*\n"
        f"Ketuk pesanan untuk melihat detail produk, pembeli, dan data pengiriman lisensi:"
    )

    await callback.message.edit_text(
        text,
        reply_markup=admin_order_history_keyboard(page_orders, page=page, total_pages=total_pages, products_map=prods_map, usd_rate=usd_rate),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_ord:view:"))
async def cb_adm_order_view(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
    from core.currency import get_usd_to_idr_rate
    usd_rate = await get_usd_to_idr_rate(db)
    
    if is_topup and order.notes:
        import re
        m = re.search(r"topup_idr:(\d+)", order.notes)
        price_idr = int(m.group(1)) if m else int(round(order.our_price * usd_rate))
        supp_cost_idr = price_idr
    else:
        price_idr = int(round(order.our_price * usd_rate))
        supp_cost_idr = int(round(order.supplier_price * usd_rate))

    order_tag = f"#TOPUP-{order.id:06d}" if is_topup else f"#ORD-{order.id:06d}"
    status_labels = {
        OrderStatus.PENDING: "⏳ Menunggu Pembayaran",
        OrderStatus.AWAITING_VERIFICATION: "⏳ Menunggu Verifikasi Admin",
        OrderStatus.PROCESSING: "⚙️ Sedang Diproses Supplier",
        OrderStatus.DELIVERED: "✅ Selesai / Terkirim",
        OrderStatus.CANCELLED: "❌ Dibatalkan",
        OrderStatus.REFUNDED: "↩️ Dikembalikan (Refund)",
        OrderStatus.PENDING_SUPPLIER_BALANCE: "⚠️ Tertahan (Modal Supplier Kurang)",
        OrderStatus.FAILED: "⚠️ Gagal",
    }
    status_str = status_labels.get(order.status, order.status.value.upper())

    if order.delivery_data:
        raw_deliv = str(order.delivery_data).strip()
        preview_deliv = html.escape(raw_deliv)
        delivery_info = (
            f"\n\n🔑 <b>Data Lisensi / Akun Terkirim:</b>\n"
            f"<blockquote><pre><code>{preview_deliv}</code></pre></blockquote>"
        )
    else:
        delivery_info = ""

    time_str = order.created_at.strftime("%d/%m/%Y %H:%M WIB") if order.created_at else "-"
    idr_str = f"Rp {price_idr:,}".replace(",", ".")
    supp_idr_str = f"Rp {supp_cost_idr:,}".replace(",", ".")
    cust_disp = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"

    if is_topup:
        text = (
            f"🧾 <b>RINCIAN TOP-UP {order_tag}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Pelanggan:</b> {cust_disp} (ID: <code>{order.customer_id}</code>)\n"
            f"💳 <b>Tipe:</b> <b>💳 Top-Up Saldo Dompet</b>\n"
            f"💰 <b>Nominal Top-Up:</b> <b>{idr_str}</b> (<code>${order.our_price:.2f} USD</code>)\n"
            f"💳 <b>Metode:</b> <code>{html.escape(order.payment_method.upper())}</code>\n"
            f"📊 <b>Status:</b> <b>{status_str}</b>\n"
            f"🕒 <b>Waktu Order:</b> <code>{time_str}</code>"
            f"{delivery_info}\n"
            f"━━━━━━━━━━━━━━━━━━━━"
        )
    else:
        prod_title = html.escape(product.display_name()) if product else f"#{order.product_id}"
        text = (
            f"🧾 <b>RINCIAN PESANAN {order_tag}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Pembeli:</b> {cust_disp} (ID: <code>{order.customer_id}</code>)\n"
            f"📦 <b>Produk:</b> <b>{prod_title}</b>\n"
            f"🔢 <b>Jumlah:</b> <b>{order.quantity} unit</b>\n"
            f"🏢 <b>Supplier:</b> <code>{html.escape(order.supplier_id)}</code>\n"
            f"💰 <b>Total Jual:</b> <b>{idr_str}</b> (<code>${order.our_price:.2f}</code>)\n"
            f"💸 <b>Modal Supplier:</b> <b>{supp_idr_str}</b> (<code>${order.supplier_price:.2f}</code>)\n"
            f"📈 <b>Keuntungan Bersih:</b> <b>+${order.profit:.2f}</b>\n"
            f"💳 <b>Metode:</b> <code>{html.escape(order.payment_method.upper())}</code>\n"
            f"📊 <b>Status:</b> <b>{status_str}</b>\n"
            f"🕒 <b>Waktu Order:</b> <code>{time_str}</code>"
            f"{delivery_info}\n"
            f"━━━━━━━━━━━━━━━━━━━━"
        )

    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_order_detail_keyboard(order, order.customer_username),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await callback.message.answer(
            text,
            reply_markup=admin_order_detail_keyboard(order, order.customer_username),
            parse_mode=ParseMode.HTML,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_ord:file:"))
async def cb_adm_order_file(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    if not order.delivery_data:
        await callback.answer("⚠️ Pesanan ini belum memiliki data kredensial / produk terkirim.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    from core.order_files import build_customer_order_file_text, build_admin_order_file_text
    wib_str = order.created_at.strftime('%d/%m/%Y %H:%M:%S WIB') if order.created_at else None

    # Send the real customer .txt file that was sent to the buyer
    cust_file_text = build_customer_order_file_text(
        order=order,
        product=product,
        delivery_data=order.delivery_data,
        wib_time_str=wib_str
    )
    cust_doc = BufferedInputFile(
        cust_file_text.encode("utf-8"),
        filename=f"HeyAlkStore_ORD-{order.id:06d}.txt"
    )

    try:
        await callback.message.bot.send_document(
            callback.from_user.id,
            document=cust_doc,
            caption=(
                f"📄 <b>File Real Terkirim ke Pembeli (#ORD-{order.id:06d})</b>\n"
                f"Produk: {product.display_name() if product else f'#{order.product_id}'}\n"
                f"Pembeli: @{html.escape(order.customer_username or str(order.customer_id))}\n"
                f"<i>(File ini persis sama dengan yang diterima pembeli di Telegram)</i>"
            ),
            parse_mode=ParseMode.HTML,
        )
        await callback.answer("✅ File kredensial pesanan telah dikirimkan ke chat!", show_alert=False)
    except Exception as e:
        logger.error(f"Failed to send order file: {e}")
        await callback.answer(f"❌ Gagal mengirim file: {e}", show_alert=True)


@router.callback_query(F.data.startswith("adm_ord:copy_cred:"))
async def cb_adm_order_copy_cred(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order or not order.delivery_data:
        await callback.answer("⚠️ Tidak ada data kredensial tersimpan.", show_alert=True)
        return

    cred_msg = (
        f"🔑 <b>Salinan Kredensial Order #ORD-{order.id:06d}:</b>\n\n"
        f"<blockquote><pre><code>{html.escape(order.delivery_data)}</code></pre></blockquote>"
    )
    await callback.message.answer(cred_msg, parse_mode=ParseMode.HTML)
    await callback.answer("📋 Kredensial dikirim sebagai pesan terpisah!", show_alert=False)


@router.callback_query(F.data.startswith("adm_ord:manual_prompt:"))
async def cb_adm_order_manual_prompt(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    try:
        order_id = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        await callback.answer("ID Pesanan tidak valid.", show_alert=True)
        return

    order = await db.get_order(order_id)
    if not order:
        await callback.answer("Pesanan tidak ditemukan.", show_alert=True)
        return

    product = await db.get_product(order.product_id)
    is_replacement = bool(order.delivery_data) or order.status == OrderStatus.DELIVERED
    admin_pending_input[callback.from_user.id] = {
        "action": "manual_order_delivery",
        "order_id": order.id,
        "is_replacement": is_replacement,
    }

    prod_name = product.display_name() if product else f"Produk #{order.product_id}"
    buyer_disp = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
    mode_title = "🔄 PENGGANTIAN AKUN / KLAIM GARANSI" if is_replacement else "⚡ PENGIRIMAN MANUAL KE PEMBELI"

    prompt_text = (
        f"<b>{mode_title} (#ORD-{order.id:06d})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
        f"👤 <b>Pembeli:</b> {buyer_disp}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Silakan kirim kredensial/akun baru dengan salah satu cara berikut:\n\n"
        f"1️⃣ <b>Ketik Teks Langsung</b> (balas pesan ini):\n"
        f"<blockquote><pre><code>Email: user@example.com\nPassword: Pass123\nAkses: https://...</code></pre></blockquote>\n"
        f"2️⃣ <b>Upload File Dokumen (.txt)</b>:\n"
        f"Kirimkan dokumen <code>.txt</code> berisi kredensial asli langsung ke chat ini.\n\n"
        f"⚡ <i>Bot Utama akan otomatis memperbarui database dan meneruskan data baru beserta file .txt resmi ke chat pembeli via Store Bot.</i>\n\n"
        f"Ketik /batal atau klik tombol di bawah untuk membatalkan."
    )

    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Batalkan", callback_data=f"adm_ord:view:{order.id}")]
    ])
    await callback.message.answer(prompt_text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer("Silakan kirim teks atau upload file .txt kredensial baru.")


@router.message(Command("kirim_manual", "ganti_akun"))
async def cmd_manual_order_delivery(message: Message):
    if not is_admin(message.from_user.id):
        return

    parts = (message.text or "").strip().split(maxsplit=2)
    if len(parts) < 2:
        await message.answer(
            "ℹ️ <b>Format Perintah Pengiriman Manual / Ganti Akun:</b>\n"
            "<code>/kirim_manual &lt;id_order&gt;</code>\n"
            "Atau langsung dengan isi kredensial:\n"
            "<code>/kirim_manual &lt;id_order&gt; &lt;kredensial baru...&gt;</code>\n\n"
            "Contoh:\n"
            "• <code>/kirim_manual 19</code>\n"
            "• <code>/kirim_manual 19 Email: baru@capcut.id | Pass: baru123</code>",
            parse_mode=ParseMode.HTML
        )
        return

    try:
        clean_id_str = parts[1].replace("#", "").replace("ORD-", "").replace("ord-", "").strip()
        order_id = int(clean_id_str)
    except ValueError:
        await message.answer("❌ ID Pesanan tidak valid. Contoh: <code>/kirim_manual 19</code>", parse_mode=ParseMode.HTML)
        return

    order = await db.get_order(order_id)
    if not order:
        await message.answer(f"❌ Pesanan #ORD-{order_id:06d} tidak ditemukan.", parse_mode=ParseMode.HTML)
        return

    product = await db.get_product(order.product_id)
    is_replacement = bool(order.delivery_data) or order.status == OrderStatus.DELIVERED

    # If credentials supplied directly in the command
    if len(parts) >= 3:
        new_creds = parts[2].strip()
        from core.order_files import deliver_manual_credentials
        ok, msg = await deliver_manual_credentials(
            db=db,
            order=order,
            new_delivery_data=new_creds,
            order_bot=order_bot,
            is_replacement=is_replacement,
            admin_note="Perintah /kirim_manual"
        )
        buyer_disp = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
        prod_title = html.escape(product.display_name()) if product else f"#{order.product_id}"
        mode_str = "🔄 Penggantian Akun / Garansi" if is_replacement else "⚡ Pengiriman Manual"

        await message.answer(
            f"✅ <b>PENGIRIMAN MANUAL BERHASIL DIPROSES!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
            f"👤 <b>Pembeli:</b> {buyer_disp}\n"
            f"📦 <b>Produk:</b> <b>{prod_title}</b>\n"
            f"🏷️ <b>Status:</b> <b>{mode_str}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🔑 <b>Data Kredensial Terkirim:</b>\n"
            f"<blockquote><pre><code>{html.escape(new_creds)}</code></pre></blockquote>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⚡ <i>{msg}</i>",
            reply_markup=admin_order_detail_keyboard(order, order.customer_username),
            parse_mode=ParseMode.HTML
        )
        return

    # Otherwise enter interactive prompt
    admin_pending_input[message.from_user.id] = {
        "action": "manual_order_delivery",
        "order_id": order.id,
        "is_replacement": is_replacement,
    }
    prod_name = product.display_name() if product else f"Produk #{order.product_id}"
    buyer_disp = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
    mode_title = "🔄 PENGGANTIAN AKUN / KLAIM GARANSI" if is_replacement else "⚡ PENGIRIMAN MANUAL KE PEMBELI"
    prompt_text = (
        f"<b>{mode_title} (#ORD-{order.id:06d})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
        f"👤 <b>Pembeli:</b> {buyer_disp}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Silakan kirim kredensial/akun baru dengan salah satu cara berikut:\n\n"
        f"1️⃣ <b>Ketik Teks Langsung</b> (balas chat ini)\n"
        f"2️⃣ <b>Upload File Dokumen (.txt)</b>\n\n"
        f"Ketik /batal untuk membatalkan."
    )
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Batalkan", callback_data=f"adm_ord:view:{order.id}")]
    ])
    await message.answer(prompt_text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.message(Command("batal", "cancel"))
async def cmd_cancel_pending_action(message: Message):
    if not is_admin(message.from_user.id):
        return
    if message.from_user.id in admin_pending_input:
        popped = admin_pending_input.pop(message.from_user.id)
        act_name = popped.get("action", "input")
        await message.answer(f"❌ Tindakan <code>{act_name}</code> telah dibatalkan.", parse_mode=ParseMode.HTML)
    else:
        await message.answer("Tidak ada tindakan aktif yang sedang menunggu input.")


@router.callback_query(F.data == "adm:set_manual_prompt")
async def cb_adm_set_manual_prompt(callback: CallbackQuery):
    suppliers = await db.get_all_suppliers()
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    buttons = []
    for s in suppliers:
        buttons.append([
            InlineKeyboardButton(text=f"✏️ {s.name} (${s.deposit_balance:.2f})", callback_data=f"sup:set_balance:{s.id}")
        ])
    buttons.append([InlineKeyboardButton(text="🔙 Batal", callback_data="adm:balance_screen")])
    await callback.message.edit_text(
        "✏️ *PILIH SUPPLIER UNTUK CATAT MODAL REAL*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pilih salah satu supplier di bawah untuk mencatat saldo modal riil yang telah Anda transfer secara manual:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()



@router.callback_query(F.data == "adm:sync_interval_menu")
async def cb_sync_interval_menu(callback: CallbackQuery):
    await callback.answer()
    last_sync_str = await get_or_load_last_sync_str(db)
    sync_interval_sec = int(await db.get_setting("auto_sync_interval", "300"))
    sync_interval_min = max(1, sync_interval_sec // 60)
    per_page = 10 if (await db.get_setting("channel_stock_per_page", "5")) == "10" else 5

    text = (
        "⏱️ <b>PENGATURAN INTERVAL &amp; NOTIF STOK</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "✨ <b>Status Auto-Sync Background:</b>\n"
        f"• Status Saat Ini: 🟢 <b>Aktif Tiap {sync_interval_min} Menit</b>\n"
        f"• Tampilan Notif Stok Channel: 📊 <b>{per_page} produk / halaman</b>\n"
        "• Supplier Terhubung: 🏢 Multi-Supplier Aktif\n"
        f"• Terakhir Sync: <code>{last_sync_str}</code>\n\n"
        "Pilih interval sinkronisasi atau jumlah list notif stok (<b>5</b> / <b>10</b> per halaman):\n"
        "💡 <i>Produk notif stok otomatis urut sesuai posisi Bot Store dari Halaman 1!</i>\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_sync_interval_keyboard(sync_interval_sec, per_page=per_page),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await callback.message.answer(
            text,
            reply_markup=admin_sync_interval_keyboard(sync_interval_sec, per_page=per_page),
            parse_mode=ParseMode.HTML,
        )


@router.callback_query(F.data.startswith("adm:set_sync_interval:"))
async def cb_set_sync_interval(callback: CallbackQuery):
    try:
        sec = int(callback.data.split(":")[2])
    except (IndexError, ValueError):
        sec = 300

    min_val = max(1, sec // 60)
    await db.set_setting("auto_sync_interval", str(sec))

    # Update running timer dynamically without restart
    timer = get_global_auto_sync()
    if timer:
        timer.set_interval(sec)

    # Also update stock_batch_manager interval dynamically
    from core.stock_batcher import stock_batch_manager
    stock_batch_manager.set_interval(sec)

    await callback.answer(f"✅ Interval auto-sync diatur ke {min_val} Menit!", show_alert=True)

    last_sync_str = await get_or_load_last_sync_str(db)
    per_page = 10 if (await db.get_setting("channel_stock_per_page", "5")) == "10" else 5
    text = (
        "⏱️ <b>PENGATURAN INTERVAL &amp; NOTIF STOK</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "✨ <b>Status Auto-Sync Background:</b>\n"
        f"• Status Saat Ini: 🟢 <b>Aktif Tiap {min_val} Menit</b>\n"
        f"• Tampilan Notif Stok Channel: 📊 <b>{per_page} produk / halaman</b>\n"
        "• Supplier Terhubung: 🏢 Multi-Supplier Aktif\n"
        f"• Terakhir Sync: <code>{last_sync_str}</code>\n\n"
        "Pilih interval sinkronisasi atau jumlah list notif stok (<b>5</b> / <b>10</b> per halaman):\n"
        "💡 <i>Produk notif stok otomatis urut sesuai posisi Bot Store dari Halaman 1!</i>\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_sync_interval_keyboard(sec, per_page=per_page),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("adm:set_stock_per_page:"))
async def cb_set_stock_per_page(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    try:
        pp = 10 if int(callback.data.split(":")[2]) >= 10 else 5
    except (IndexError, ValueError):
        pp = 5

    await db.set_setting("channel_stock_per_page", str(pp))
    await callback.answer(f"✅ Tampilan notif stok Channel diatur ke {pp} produk / halaman!", show_alert=True)
    await cb_sync_interval_menu(callback)


@router.callback_query(F.data.startswith("adm:reorder_menu"))
async def cb_reorder_menu(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    admin_pending_input.pop(callback.from_user.id, None)
    parts = callback.data.split(":")
    page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    text, kb = await _build_reorder_view(page=page)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data.startswith("adm_reorder:page:"))
async def cb_reorder_page(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    parts = callback.data.split(":")
    page = int(parts[2])
    mode = parts[3] if len(parts) > 3 and parts[3] in ("move", "swap", "toggle") else "move"
    text, kb = await _build_reorder_view(page=page, mode=mode)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data.startswith("adm_reorder:mode:"))
async def cb_reorder_mode(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    parts = callback.data.split(":")
    mode = parts[2] if len(parts) > 2 and parts[2] in ("move", "swap", "toggle") else "move"
    page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
    admin_pending_input.pop(callback.from_user.id, None)
    text, kb = await _build_reorder_view(page=page, mode=mode)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    mode_toast = {
        "toggle": "⏸️ Mode Nonaktifkan Cepat aktif",
        "swap": "🔄 Mode Tukar Posisi (Swap 1-Lawan-1) aktif",
        "move": "📥 Mode Sisipkan & Geser Turun aktif",
    }.get(mode, "🔢 Mode Urutan aktif")
    await callback.answer(mode_toast)


@router.callback_query(F.data.startswith("adm_reorder:off:"))
async def cb_reorder_quick_off(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    parts = callback.data.split(":")
    prod_id = int(parts[2])
    slot_num = int(parts[3])
    page = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
    prod = await db.get_product(prod_id)
    if not prod:
        await callback.answer("❌ Produk tidak ditemukan.", show_alert=True)
        return

    await db.update_product_status(prod_id, False, reason="manual")
    await db.set_product_always_enabled(prod_id, False)
    notice = f"⏸️ <b>Dinonaktifkan:</b> Slot #{slot_num} <b>{html.escape(prod.name)}</b> (disembunyikan dari Store)"
    text, kb = await _build_reorder_view(page=page, notice=notice, mode="toggle")
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer(f"⏸️ #{slot_num} dinonaktifkan!", show_alert=False)


@router.callback_query(F.data.startswith("adm:prod_toggle_menu:"))
async def cb_prod_toggle_menu(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    parts = callback.data.split(":")
    filt = parts[2] if len(parts) > 2 and parts[2] in ("active", "off") else "active"
    page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
    text, kb = await _build_product_toggle_view(filt=filt, page=page)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data.startswith("adm_tog:switch:"))
async def cb_prod_toggle_switch(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    parts = callback.data.split(":")
    prod_id = int(parts[2])
    filt = parts[3] if len(parts) > 3 and parts[3] in ("active", "off") else "active"
    page = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0

    prod = await db.get_product(prod_id)
    if not prod:
        await callback.answer("❌ Produk tidak ditemukan.", show_alert=True)
        return

    new_enabled = not prod.enabled
    await db.update_product_status(prod.id, new_enabled, reason="" if new_enabled else "manual")
    if not new_enabled:
        await db.set_product_always_enabled(prod.id, False)

    status_badge = "🟢 Diaktifkan kembali di Store" if new_enabled else "⏸️ Dinonaktifkan (disembunyikan dari Store)"
    notice = f"{status_badge}: <b>{html.escape(prod.name)}</b>"
    text, kb = await _build_product_toggle_view(filt=filt, page=page, notice=notice)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer("✅ " + ("Diaktifkan!" if new_enabled else "Dinonaktifkan!"), show_alert=False)


@router.callback_query(F.data.startswith("adm_reorder:select:"))
async def cb_reorder_select(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    parts = callback.data.split(":")
    prod_id = int(parts[2])
    slot_num = int(parts[3])
    page = int(parts[4]) if len(parts) > 4 else 0
    mode = parts[5] if len(parts) > 5 and parts[5] in ("move", "swap") else "move"

    prod = await db.get_product(prod_id)
    if not prod:
        await callback.answer("❌ Produk tidak ditemukan.", show_alert=True)
        return

    all_prods = await db.get_all_products(enabled_only=True)
    total = len(all_prods)
    is_swap = (mode == "swap")
    admin_pending_input[callback.from_user.id] = {
        "action": "swap_product" if is_swap else "move_product",
        "product_id": prod_id,
        "from_pos": slot_num,
        "page": page,
    }
    dur = f" ({html.escape(prod.duration)})" if prod.duration else ""
    if is_swap:
        prompt_text = (
            f"🔄 <b>TUKAR POSISI PRODUK (SWAP 1-LAWAN-1)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Produk Terpilih:</b> {prod.emoji or '📦'} <b>{html.escape(prod.name)}{dur}</b>\n"
            f"📍 <b>Posisi Saat Ini:</b> <b>Slot #{slot_num}</b> (dari {total} produk)\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Ketik <b>angka slot lawan tukar</b> yang Anda inginkan (<code>1</code> s/d <code>{total}</code>):\n\n"
            f"💡 Contoh: Ketik <code>1</code> untuk menukar posisi langsung antara <b>Slot #{slot_num} ⇄ Slot #1</b> tanpa menggeser produk lain!"
        )
    else:
        prompt_text = (
            f"📥 <b>SISIPKAN &amp; GESER TURUN PRODUK</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Produk:</b> {prod.emoji or '📦'} <b>{html.escape(prod.name)}{dur}</b>\n"
            f"📍 <b>Posisi Saat Ini:</b> <b>Slot #{slot_num}</b> (dari {total} produk)\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Silakan ketik <b>angka urutan baru</b> yang Anda inginkan (<code>1</code> s/d <code>{total}</code>):\n\n"
            f"💡 Contoh: Ketik <code>1</code> untuk memasukkan produk ini ke <b>Slot #1</b> — produk sebelumnya akan otomatis bergeser turun!"
        )
    cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Batal & Kembali ke Daftar Urutan", callback_data=f"adm_reorder:page:{page}:{mode}")]
    ])
    await callback.message.answer(prompt_text, reply_markup=cancel_kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data == "adm_reorder:reset")
async def cb_reorder_reset(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    await db.set_setting("catalog_custom_pins", "[]")
    await db.set_setting("catalog_order_preset", "stock_popular")
    db.clear_products_cache()
    notice = "🔄 <b>Urutan produk berhasil di-reset ke urutan Populer Default!</b>"
    text, kb = await _build_reorder_view(page=0, notice=notice)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer("✅ Urutan di-reset!")


@router.callback_query(F.data == "adm:sync_now")
async def cb_sync_now(callback: CallbackQuery):
    await callback.answer("🔄 Sedang sinkronisasi 4 multi-supplier live...", show_alert=False)
    status_msg = await callback.message.answer(
        "🔄 <b>SEDANG MELAKUKAN SYNC 5 MULTI-SUPPLIER...</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Menghubungi API DigitalCore, Prime Digital, Blaze OTT, Nexvora &amp; Nanolaroma...\n"
        "Mohon tunggu beberapa detik ⏳",
        parse_mode=ParseMode.HTML,
    )
    try:
        stats = await _run_sync_with_channel_dispatch(callback.bot)
        res_text = _format_sync_summary_html(stats, title="SINKRONISASI 5 MULTI-SUPPLIER SELESAI!")
        sync_kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="⏱️ Atur Waktu Sync", callback_data="adm:sync_interval_menu"),
                InlineKeyboardButton(text="📦 Kelola Produk & Stok", callback_data="adm:products_screen"),
            ],
            [
                InlineKeyboardButton(text="🔢 Atur Urutan Produk", callback_data="adm:reorder_menu:0"),
                InlineKeyboardButton(text="↩️ Menu Utama Admin", callback_data="adm:menu"),
            ]
        ])
        await status_msg.edit_text(res_text, reply_markup=sync_kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"Manual sync error: {e}")
        await status_msg.edit_text(f"❌ <b>Sync Gagal:</b> {html.escape(str(e))}", parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:payments_menu")
async def cb_payments_menu(callback: CallbackQuery):
    await callback.answer()
    settings = await db.get_payment_settings()
    from core.currency import get_usd_to_idr_rate
    live_usd_rate = await get_usd_to_idr_rate(db)
    kurs_str = f"Rp {int(live_usd_rate):,}".replace(",", ".")
    text = (
        "💳 *PENGATURAN METODE PEMBAYARAN STORE*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Kelola metode checkout dan nomor/rekening pembayaran:\n\n"
        f"📱 *QRIS (Instant):* {'🟢 Aktif' if settings.get('payment_qris_active') == '1' else '🔴 Nonaktif'}\n"
        f"   Konten: `{settings.get('payment_qris_content', '')[:25]}...`\n\n"
        f"💙 *E-Wallet DANA:* {'🟢 Aktif' if settings.get('payment_dana_active') == '1' else '🔴 Nonaktif'}\n"
        f"   Nomor: `{settings.get('payment_dana_number', '')}` ({settings.get('payment_dana_name', '')})\n\n"
        f"🏦 *Transfer Bank:* {'🟢 Aktif' if settings.get('payment_bank_active') == '1' else '🔴 Nonaktif'}\n"
        f"   Rekening: `{settings.get('payment_bank_name', '')}` - `{settings.get('payment_bank_account', '')}` a/n `{settings.get('payment_bank_holder', '')}`\n\n"
        f"💱 *Kurs Konversi:* `{kurs_str} / USD` (Live Sync)\n"
        f"📢 *Channel Store:* `{settings.get('payment_store_channel', '@heyalk_store')}`\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=admin_payment_settings_keyboard(settings),
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        logger.debug(f"Payments menu edit error: {e}")


@router.callback_query(F.data.startswith("set_pay:toggle:"))
async def cb_pay_toggle(callback: CallbackQuery):
    field = callback.data.split(":", 2)[2]
    settings = await db.get_payment_settings()
    current_val = settings.get(field, "1")
    new_val = "0" if current_val == "1" else "1"
    await db.set_setting(field, new_val)
    status_label = "Diaktifkan" if new_val == "1" else "Dinonaktifkan"
    await callback.answer(f"✅ Status berhasil diubah: {status_label}", show_alert=False)
    await cb_payments_menu(callback)


@router.callback_query(F.data.startswith("set_pay:prompt:"))
async def cb_pay_prompt(callback: CallbackQuery):
    field = callback.data.split(":", 2)[2]
    user_id = callback.from_user.id
    admin_pending_input[user_id] = {"action": "set_payment_field", "field": field}

    field_instructions = {
        "payment_qris_content": (
            "📱 *UBAH KONTEN / API QRIS*\n\n"
            "Silakan kirimkan string EMVCo QRIS statis Anda (dimulai dari `000201...`) atau URL API QRIS.\n"
            "Sistem otomatis membuat QRIS dinamis ber-nominal otomatis saat pembeli checkout!"
        ),
        "payment_dana_number": (
            "💙 *UBAH NOMOR DANA*\n\n"
            "Silakan kirimkan nomor akun DANA Anda (contoh: `085786018950`)."
        ),
        "payment_bank_account": (
            "🏦 *UBAH REKENING BANK TRANSFER*\n\n"
            "Anda dapat mengirimkan salah satu format berikut:\n"
            "• *Lengkap:* `Nama Bank | Nomor Rekening | Atas Nama`\n"
            "  Contoh: `Bank BRI | 007801101726508 | Hey Alk`\n\n"
            "• *Nama Bank saja:* Contoh `BRI` atau `Bank BRI`\n"
            "• *Nomor Rekening saja:* Contoh `007801101726508`\n\n"
            "👉 Ketik dan kirimkan data baru di chat ini:"
        ),
        "payment_usd_to_idr": (
            "💱 *UBAH KURS USD KE IDR*\n\n"
            "Masukkan nilai kurs Rupiah per 1 USD (contoh: `16200` atau `16500`)."
        ),
        "payment_store_channel": (
            "📢 *UBAH TARGET CHANNEL STORE*\n\n"
            "Masukkan username channel publik Anda (contoh: `@namachannel`) atau chat ID channel (contoh: `-100xxxxxxxxxx`), atau ketik `none` untuk mematikan."
        ),
    }

    if field == "payment_store_channel":
        text = (
            "📢 <b>PENGATURAN TARGET CHANNEL STORE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Channel Store digunakan untuk memposting notifikasi restok &amp; pengumuman toko.\n\n"
            "💡 <b>Pilihan Mudah:</b>\n"
            "1. <b>1-Klik Auto Admin:</b> Klik tombol link di bawah untuk otomatis menambahkan bot sebagai Admin di Channel Anda.\n"
            "2. <b>Atau Forward:</b> Cukup teruskan (forward) pesan dari channel Anda ke bot ini.\n"
            "3. <b>Atau Ketik:</b> Kirimkan username (misal: <code>@namachannel</code>) atau ID Channel (misal: <code>-100xxxxxxxxxx</code>).\n"
            "4. <b>Atau Matikan:</b> Jika tidak ingin siaran ke channel, tekan tombol <i>Nonaktifkan</i>.\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Hubungkan Bot ke Channel (1-Klik)", url="https://t.me/heyalkstore_bot?startchannel=true&admin=post_messages+edit_messages")],
            [InlineKeyboardButton(text="🚫 Nonaktifkan Siaran Channel", callback_data="bc:disable_channel")],
            [InlineKeyboardButton(text="🔙 Kembali ke Pengaturan", callback_data="adm:payments_menu")],
        ])
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        await callback.answer()
        return

    instruction = field_instructions.get(field, f"Kirimkan nilai baru untuk `{field}`:")
    await callback.message.edit_text(
        instruction,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:desc_autogen:"))
async def cb_desc_autogen(callback: CallbackQuery):
    """On-demand regenerate product description from matching sibling products in DB."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    prod_id = int(callback.data.split(":", 2)[2])
    await callback.answer("🤖 Menganalisis produk sejenis & memperbarui deskripsi...", show_alert=False)

    from core.description_refill import regenerate_product_description_from_siblings
    res = await regenerate_product_description_from_siblings(db, prod_id)
    if not res.get("success"):
        await callback.message.answer(
            f"⚠️ <b>Auto-Generate Gagal:</b> {html.escape(str(res.get('error', 'Unknown')))}",
            reply_markup=admin_edit_desc_keyboard(prod_id),
            parse_mode=ParseMode.HTML,
        )
        return

    prod = res["product"]
    new_desc = res["new_desc"]
    source = res["source"]
    text = (
        f"✅ <b>DESKRIPSI PRODUK BERHASIL DI-GENERATE OTOMATIS!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Produk:</b> {html.escape(prod.display_name())} (<code>#{prod.id}</code>)\n"
        f"🔍 <b>Sumber Referensi:</b> <i>{html.escape(source)}</i>\n\n"
        f"<b>Hasil Deskripsi Baru (Langsung Aktif di Toko):</b>\n"
        f"<blockquote>{html.escape(new_desc)}</blockquote>\n\n"
        f"💡 <i>Jika ada bagian yang ingin disesuaikan, klik Edit Manual atau kembali ke produk:</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Edit Manual Deskripsi Ini", callback_data=f"adj:desc_prompt:{prod_id}")],
        [InlineKeyboardButton(text="↩️ Kembali ke Pengaturan Produk", callback_data=f"adm_prod:view:{prod_id}")],
        [InlineKeyboardButton(text="🏠 Menu Utama Admin", callback_data="adm:menu")],
    ])
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data.startswith("adj:desc_prompt:"))
async def cb_desc_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    admin_pending_input[callback.from_user.id] = {"action": "edit_desc", "product_id": prod_id}
    cur_desc = p.description or "(Belum ada spesifikasi khusus)"

    text = (
        f"📝 <b>ATUR SPESIFIKASI &amp; DETAIL (KOTAK BAWAH)</b>\n"
        f"Produk: <b>{html.escape(p.name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 <i>Ini adalah rincian teks pada kotak bawah 'Spesifikasi &amp; Detail' di bot pembeli.</i>\n\n"
        f"Spesifikasi saat ini:\n<blockquote>{safe_telegram_html(cur_desc)}</blockquote>\n\n"
        f"Silakan ketik dan kirimkan teks spesifikasi baru ke chat ini (format bullet • didukung).\n"
        f"Atau gunakan tombol di bawah untuk reset ke spesifikasi resmi supplier ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=admin_edit_desc_keyboard(prod_id),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:feat_prompt:"))
async def cb_feat_prompt(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    admin_pending_input[callback.from_user.id] = {"action": "edit_feat", "product_id": prod_id}
    cur_feats = "\n".join(p.features) if p.features else "🔹 Activation Link / Account\n⚡ Instant Delivery\n🌐 Global"

    text = (
        f"🔹 <b>ATUR FITUR &amp; IKON UTAMA (KOTAK ATAS)</b>\n"
        f"Produk: <b>{html.escape(p.name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 <i>Ini adalah baris ringkas berikon pada kotak atas rincian produk di bot pembeli.</i>\n\n"
        f"Fitur saat ini:\n<blockquote>{safe_telegram_html(cur_feats)}</blockquote>\n\n"
        f"Silakan ketik dan kirimkan daftar fitur &amp; ikon baru (1 baris per item).\n\n"
        f"💡 <b>Contoh Format:</b>\n"
        f"<code>🔹 Notion AI Included\n⚡ Instant Delivery\n🌐 Global</code>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=admin_edit_feat_keyboard(prod_id),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adj:copy_feats:"))
async def cb_copy_feats(callback: CallbackQuery):
    prod_id = int(callback.data.split(":", 2)[2])
    p = await db.get_product(prod_id)
    if not p:
        await callback.answer("Produk tidak ditemukan.", show_alert=True)
        return

    features = p.features or ["☑️ Activation Link", "⚡ Instant Delivery", "🌐 Global"]
    updated = await db.apply_features_to_all_products(prod_id, features)

    from core.menu_icons import safe_telegram_html
    feats_str = "\n".join([safe_telegram_html(f) for f in features])

    text = (
        f"🎉 <b>TEMPLATE IKON/FITUR BERHASIL DITERAPKAN!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Sumber Template: <b>{html.escape(p.name)}</b>\n"
        f"Jumlah Produk Terupdate: <b>{updated} produk</b>\n\n"
        f"⭐ <b>Daftar Ikon &amp; Fitur yang Disalin:</b>\n<blockquote>{feats_str}</blockquote>\n\n"
        f"🛡️ <b>PENTING:</b> Deskripsi spesifik masing-masing produk (spesifikasi, akun, ketentuan) <b>TETAP AMAN &amp; TIDAK DIUBAH!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=admin_product_detail_keyboard(p),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer("Template ikon berhasil diterapkan ke seluruh produk!", show_alert=True)


async def _build_channel_hub_screen(stock_bot_inst: Bot) -> tuple[str, InlineKeyboardMarkup]:
    """Build unified Channel Stok & Promo Informasi, Force-Join, and Broadcast Control Hub."""
    cursor = await db.db.execute("SELECT COUNT(DISTINCT id) as cnt FROM customers WHERE is_banned = 0")
    row = await cursor.fetchone()
    customer_count = row["cnt"] if row else 0

    cfg = await get_channel_gate_config(db)
    stock_uname = await get_bot_username(stock_bot_inst, "heyalk_bot")
    order_uname = await get_bot_username(order_bot, "heyalkstore_bot")

    ch_title = html.escape(cfg.get("channel_title") or DEFAULT_CHANNEL_TITLE)
    ch_target = html.escape(str(cfg.get("channel_target") or "Belum diatur"))
    invite_disp = html.escape(cfg.get("invite_link") or "(Otomatis saat bot jadi Admin / isi manual)")
    fjoin_badge = "🟢 AKTIF (User Baru & Lama)" if cfg.get("enabled") else "⚪ NONAKTIF"
    bonus_badge = "🟢 AKTIF" if cfg.get("welcome_bonus") else "⚪ NONAKTIF"
    pref_label = "Bot Utama Admin" if cfg.get("preferred_bot") == "stock_bot" else "Bot Store"
    verified_cnt = int(cfg.get("verified_count") or 0)

    status_line = "✅ <b>Siap Gate & Siaran</b>" if cfg.get("is_configured") else "⚠️ <b>Channel Belum Dihubungkan</b>"
    text = (
        f"📢 <b>HUB CHANNEL STOK &amp; PROMO + FORCE-JOIN</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📡 <b>Status Koneksi:</b> {status_line}\n"
        f"🏷️ <b>Nama Channel:</b> <code>{ch_title}</code>\n"
        f"🆔 <b>ID / @Channel:</b> <code>{ch_target}</code>\n"
        f"🔗 <b>Link Join Pembeli:</b> <code>{invite_disp}</code>\n\n"
        f"🔒 <b>Wajib Join Sebelum Start Bot:</b> {fjoin_badge}\n"
        f"🎁 <b>Sapaan Bonus Promo Lolos Verify:</b> {bonus_badge}\n"
        f"✅ <b>User Lolos Verifikasi Channel:</b> <b>{verified_cnt} Member</b>\n"
        f"🤖 <b>Bot Pengirim Siaran Utama:</b> <b>{html.escape(pref_label)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 <i>Cara cepat hubungkan channel: buat channel Telegram bernama <b>{html.escape(DEFAULT_CHANNEL_TITLE)}</b>, "
        f"lalu klik tombol <b>+Admin Bot Utama</b> &amp; <b>+Admin Bot Store</b> di bawah (atau forward pesan channel ke bot ini).</i>"
    )

    fjoin_btn = f"🔒 Wajib Join: {'ON 🟢' if cfg.get('enabled') else 'OFF ⚪'}"
    bonus_btn = f"🎁 Promo Verify: {'ON 🟢' if cfg.get('welcome_bonus') else 'OFF ⚪'}"
    pref_btn = f"🤖 Pengirim: {'Bot Utama' if cfg.get('preferred_bot') == 'stock_bot' else 'Bot Store'}"
    per_page = 10 if (await db.get_setting("channel_stock_per_page", "5")) == "10" else 5
    pp_btn = f"📊 Notif Stok: {per_page} / Hal"

    buttons = [
        [
            InlineKeyboardButton(text="📢 Tulis Siaran (Teks / Foto)", callback_data="bc:channel_prompt"),
            InlineKeyboardButton(text="📦 1-Klik Siarkan Stok Ready", callback_data="bc:auto_stock_post"),
        ],
        [
            InlineKeyboardButton(text="📌 Post & Pin Sambutan Resmi", callback_data="bc:post_welcome_pin"),
            InlineKeyboardButton(text="🔍 Cek Hak Admin Bot", callback_data="bc:check_health"),
        ],
        [
            InlineKeyboardButton(text=fjoin_btn, callback_data="bc:toggle_fjoin"),
            InlineKeyboardButton(text=bonus_btn, callback_data="bc:toggle_welcome_bonus"),
        ],
        [
            InlineKeyboardButton(text="✏️ Set ID / @Channel", callback_data="bc:set_field:payment_store_channel"),
            InlineKeyboardButton(text="🔗 Set Link Invite", callback_data="bc:set_field:store_channel_invite_link"),
        ],
        [
            InlineKeyboardButton(text="🏷️ Ubah Nama Channel", callback_data="bc:set_field:store_channel_title"),
            InlineKeyboardButton(text=pref_btn, callback_data="bc:toggle_pref_bot"),
        ],
        [
            InlineKeyboardButton(text=pp_btn, callback_data="bc:toggle_stock_per_page"),
            InlineKeyboardButton(text="⏱️ Interval Sync", callback_data="adm:sync_interval_menu"),
        ],
        [
            InlineKeyboardButton(text="🔗 +Admin Bot Utama (1-Klik)", url=build_admin_deep_link(stock_uname)),
            InlineKeyboardButton(text="🔗 +Admin Bot Store (1-Klik)", url=build_admin_deep_link(order_uname)),
        ],
        [
            InlineKeyboardButton(text=f"👥 Siaran Inbox Pembeli ({customer_count})", callback_data="bc:customers_prompt"),
        ],
        [
            InlineKeyboardButton(text="↩️ Menu Utama Admin", callback_data="adm:menu"),
        ],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(Command("channel", "fjoin"))
async def cmd_channel_hub(message: Message):
    """Shortcut command to open Channel Stok & Promo Informasi + Force-Join Hub."""
    if not is_admin(message.from_user.id):
        return
    admin_pending_input.pop(message.from_user.id, None)
    text, kb = await _build_channel_hub_screen(message.bot)
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.message(Command("siaran", "broadcast"))
async def cmd_quick_siaran(message: Message):
    """Quick command on Bot Utama (@heyalk_bot) to broadcast text/photo or open composer."""
    if not is_admin(message.from_user.id):
        return
    admin_pending_input.pop(message.from_user.id, None)
    cfg = await get_channel_gate_config(db)
    raw_content = (message.html_text if (message.text or message.caption) else "") or ""
    # Strip leading /siaran or /broadcast command prefix cleanly
    stripped = re.sub(r"^/(?:siaran|broadcast)(?:@[A-Za-z0-9_]+)?\s*", "", raw_content, count=1).strip()

    photo_bytes: bytes | None = None
    if message.photo:
        try:
            largest = message.photo[-1]
            tg_file = await message.bot.get_file(largest.file_id)
            stream = await message.bot.download_file(tg_file.file_path)
            photo_bytes = stream.read() if hasattr(stream, "read") else stream
        except Exception as e:
            logger.error(f"Error downloading photo for /siaran: {e}")

    # Direct dispatch when admin sent /siaran <pesan> or photo + /siaran
    if stripped or photo_bytes:
        if not cfg["is_configured"]:
            await message.answer(
                "⚠️ <b>Channel belum terhubung!</b> Buka /channel untuk menghubungkan channel terlebih dahulu.",
                parse_mode=ParseMode.HTML,
            )
            return
        res = await send_rich_channel_broadcast(
            db,
            text=stripped,
            order_bot=order_bot,
            stock_bot=message.bot,
            photo_bytes=photo_bytes,
            cta_mode="none",
            pin_message=False,
            wrap_header=False,
            content_is_html=True,
        )
        if res.get("success"):
            await message.answer(
                f"✅ <b>SIARAN MURNI TERKIRIM KE CHANNEL!</b>\n"
                f"📡 Channel: <code>{html.escape(str(res.get('channel')))}</code>\n"
                f"✨ Pesan dikirim murni tanpa tambahan apapun.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="📢 Tulis Siaran Lagi", callback_data="bc:channel_prompt")],
                    [InlineKeyboardButton(text="🎛️ Hub Channel", callback_data="adm:broadcast_prompt")],
                ]),
                parse_mode=ParseMode.HTML,
            )
        else:
            await message.answer(
                f"⚠️ <b>Gagal menyiarkan:</b> <code>{html.escape(str(res.get('error', 'Unknown')))}</code>",
                parse_mode=ParseMode.HTML,
            )
        return

    # Otherwise open interactive composer (supports Teks / Foto + Caption / Auto-Pin / CTA mode)
    if not cfg["is_configured"]:
        text, kb = await _build_channel_hub_screen(message.bot)
        await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    admin_pending_input[message.from_user.id] = {
        "action": "broadcast",
        "pin": False,
        "cta_mode": "none",
    }
    store_uname = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=message.bot)
    text = (
        f"📡 <b>STUDIO SIARAN BOT UTAMA → {html.escape(cfg['channel_title'].upper())}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 <b>Target Channel:</b> <code>{html.escape(str(cfg['channel_target']))}</code>\n"
        f"📌 <b>Auto-Pin:</b> ⚪ Tidak\n"
        f"✨ <b>Mode Pesan:</b> Murni (Tanpa header/footer/tombol tambahan)\n\n"
        f"Kirimkan <b>Pesan Teks</b> ATAU <b>Gambar/Foto + Caption</b> (atau Foto saja) sekarang!\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 Ketik /batal untuk membatalkan:"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📌 Aktifkan Auto-Pin", callback_data="bc:channel_prompt:1:none")],
        [InlineKeyboardButton(text="🎯 Tambah Tombol CTA (Saat Ini: Tanpa Tombol)", callback_data="bc:channel_prompt:0:favorites")],
        [InlineKeyboardButton(text="↩️ Batal & Buka Hub Channel", callback_data="adm:broadcast_prompt")],
    ])
    await message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:broadcast_prompt")
async def cb_broadcast_prompt(callback: CallbackQuery):
    admin_pending_input.pop(callback.from_user.id, None)
    text, kb = await _build_channel_hub_screen(callback.bot)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data == "bc:toggle_stock_per_page")
async def cb_bc_toggle_stock_per_page(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return
    cur = await db.get_setting("channel_stock_per_page", "5")
    new_pp = "10" if cur != "10" else "5"
    await db.set_setting("channel_stock_per_page", new_pp)
    text, kb = await _build_channel_hub_screen(callback.bot)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass
    await callback.answer(f"📊 Notif stok Channel diatur ke {new_pp} produk / halaman!", show_alert=True)


@router.callback_query(F.data == "bc:toggle_fjoin")
async def cb_bc_toggle_fjoin(callback: CallbackQuery):
    cfg = await get_channel_gate_config(db)
    new_val = "0" if cfg.get("enabled") else "1"
    await db.set_setting("force_join_enabled", new_val)
    clear_verification_cache()
    text, kb = await _build_channel_hub_screen(callback.bot)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer(
        "🔒 Wajib Join Channel: AKTIF (User Baru & Lama)" if new_val == "1" else "⚪ Wajib Join Channel: NONAKTIF",
        show_alert=True,
    )


@router.callback_query(F.data == "bc:toggle_welcome_bonus")
async def cb_bc_toggle_welcome_bonus(callback: CallbackQuery):
    cfg = await get_channel_gate_config(db)
    new_val = "0" if cfg.get("welcome_bonus") else "1"
    await db.set_setting("force_join_welcome_bonus", new_val)
    text, kb = await _build_channel_hub_screen(callback.bot)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer(
        "🎁 Sapaan Klaim Promo Gratis saat verify: AKTIF" if new_val == "1" else "⚪ Sapaan Klaim Promo saat verify: NONAKTIF",
        show_alert=False,
    )


@router.callback_query(F.data == "bc:toggle_pref_bot")
async def cb_bc_toggle_pref_bot(callback: CallbackQuery):
    cfg = await get_channel_gate_config(db)
    new_pref = "order_bot" if cfg.get("preferred_bot") == "stock_bot" else "stock_bot"
    await db.set_setting("broadcast_preferred_bot", new_pref)
    text, kb = await _build_channel_hub_screen(callback.bot)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    label = "Bot Utama Admin (@heyalk_bot)" if new_pref == "stock_bot" else "Bot Store (@heyalkstore_bot)"
    await callback.answer(f"🤖 Pengirim utama diubah ke: {label}", show_alert=False)


@router.callback_query(F.data.startswith("bc:set_field:"))
async def cb_bc_set_field(callback: CallbackQuery):
    field = callback.data.split(":", 2)[2]
    admin_pending_input[callback.from_user.id] = {"action": "set_channel_field", "field": field}

    prompts = {
        "payment_store_channel": (
            "🆔 <b>ATUR TARGET CHANNEL STORE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Kirimkan salah satu dari berikut:\n"
            "• <b>Username Channel Publik:</b> contoh <code>@heyalkstokpromo</code>\n"
            "• <b>Chat ID Channel Privat:</b> contoh <code>-1002345678901</code>\n"
            "• <b>Atau Forward</b> 1 pesan dari channel Anda ke chat ini!\n"
            "• Ketik <code>none</code> untuk menonaktifkan channel.\n\n"
            "Ketik /batal untuk membatalkan."
        ),
        "store_channel_invite_link": (
            "🔗 <b>ATUR LINK INVITE CHANNEL PEMBELI</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Kirimkan link undangan channel yang akan dibuka pembeli saat menekan tombol <i>📢 Gabung Channel</i>:\n"
            "• Contoh Publik: <code>https://t.me/heyalkstokpromo</code>\n"
            "• Contoh Privat: <code>https://t.me/+AbCdEfGhIjKl</code>\n\n"
            "Ketik /batal untuk membatalkan."
        ),
        "store_channel_title": (
            "🏷️ <b>ATUR NAMA TAMPILAN CHANNEL</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"Default rekomendasi: <code>{html.escape(DEFAULT_CHANNEL_TITLE)}</code>\n\n"
            "Kirimkan nama channel yang ingin ditampilkan pada Gate Wajib Join & Header Siaran.\n"
            "Ketik /batal untuk membatalkan."
        ),
    }
    await callback.message.edit_text(
        prompts.get(field, "Kirimkan nilai baru:"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Kembali ke Hub Channel", callback_data="adm:broadcast_prompt")],
        ]),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "bc:check_health")
async def cb_bc_check_health(callback: CallbackQuery):
    await callback.answer("🔍 Memeriksa status admin Bot Utama & Bot Store...", show_alert=False)
    report = await probe_channel_bot_health(db, order_bot=order_bot, stock_bot=callback.bot)
    chat = report["chat"]
    sb = report["stock_bot"]
    ob = report["order_bot"]

    sb_badge = "✅ Admin Siap" if sb["is_admin"] else ("⚠️ Online (Bukan Admin)" if sb["online"] else "❌ Offline")
    ob_badge = "✅ Admin Siap" if ob["is_admin"] else ("⚠️ Online (Bukan Admin)" if ob["online"] else "❌ Offline")
    warn_block = "\n".join(f"• {html.escape(w)}" for w in report["warnings"]) if report["warnings"] else "• Semua sistem terhubung sempurna! ⚡"

    text = (
        f"🔍 <b>DIAGNOSTIK KESEHATAN CHANNEL &amp; BOT ADMIN</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📡 <b>Koneksi Channel:</b> {'🟢 TERHUBUNG' if chat['connected'] else '🔴 BELUM TERHUBUNG'}\n"
        f"🏷️ <b>Judul Channel:</b> {html.escape(str(chat['title']))}\n"
        f"🆔 <b>Chat ID:</b> <code>{html.escape(str(chat['chat_id'] or '-'))}</code>\n"
        f"👥 <b>Jumlah Subscriber:</b> <b>{chat['member_count']}</b>\n"
        f"🎟️ <b>Link Invite:</b> <code>{html.escape(str(chat['invite_link'] or '-'))}</code>\n\n"
        f"🤖 <b>Bot Utama ({html.escape(sb['username'])}):</b> {sb_badge}\n"
        f"   • Post Messages: {'✅' if sb['can_post_messages'] else '❌'} | Pin: {'✅' if sb['can_pin_messages'] else '❌'} | Invite: {'✅' if sb['can_invite_users'] else '❌'}\n"
        f"🛍️ <b>Bot Store ({html.escape(ob['username'])}):</b> {ob_badge}\n"
        f"   • Post Messages: {'✅' if ob['can_post_messages'] else '❌'} | Invite: {'✅' if ob['can_invite_users'] else '❌'}\n\n"
        f"📋 <b>Catatan Sistem:</b>\n{warn_block}\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔗 +Admin Bot Utama", url=sb["admin_deep_link"]),
            InlineKeyboardButton(text="🔗 +Admin Bot Store", url=ob["admin_deep_link"]),
        ],
        [InlineKeyboardButton(text="🔄 Cek Ulang", callback_data="bc:check_health")],
        [InlineKeyboardButton(text="↩️ Kembali ke Hub Channel", callback_data="adm:broadcast_prompt")],
    ])
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "bc:auto_stock_post")
async def cb_bc_auto_stock_post(callback: CallbackQuery):
    await callback.answer("📦 Menyusun & mengirim daftar stok ready ke channel...", show_alert=False)
    store_uname = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=callback.bot)
    post_text, post_kb = await build_auto_stock_promo_broadcast(db, store_bot_username=store_uname)
    res = await send_rich_channel_broadcast(
        db,
        text=post_text,
        order_bot=order_bot,
        stock_bot=callback.bot,
        cta_mode="favorites",
        pin_message=False,
        wrap_header=False,
        content_is_html=True,
        reply_markup_override=post_kb,
    )
    if res.get("success"):
        await callback.message.answer(
            f"✅ <b>REKAP STOK READY &amp; PROMO BERHASIL DISIARKAN!</b>\n"
            f"📡 Target: <code>{html.escape(str(res.get('channel')))}</code> (via {html.escape(str(res.get('bot_used')))})",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎛️ Kembali ke Hub Channel", callback_data="adm:broadcast_prompt")],
            ]),
            parse_mode=ParseMode.HTML,
        )
    else:
        await callback.message.answer(
            f"⚠️ <b>Gagal menyiarkan stok:</b>\n<code>{html.escape(str(res.get('error', 'Unknown')))}</code>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎛️ Buka Hub Channel", callback_data="adm:broadcast_prompt")],
            ]),
            parse_mode=ParseMode.HTML,
        )


@router.callback_query(F.data == "bc:post_welcome_pin")
async def cb_bc_post_welcome_pin(callback: CallbackQuery):
    await callback.answer("📌 Memposting & menyematkan sambutan resmi channel...", show_alert=False)
    cfg = await get_channel_gate_config(db)
    pf = await get_promo_cta_flags(db)
    store_uname = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=callback.bot)
    post_text, _ = await build_welcome_pin_broadcast(cfg, store_bot_username=store_uname, promo_flags=pf)
    res = await send_rich_channel_broadcast(
        db,
        text=post_text,
        order_bot=order_bot,
        stock_bot=callback.bot,
        cta_mode="favorites",
        pin_message=True,
        wrap_header=False,
        content_is_html=True,
    )
    if res.get("success"):
        pin_desc = "dan berhasil di-PIN di atas channel! 📌" if res.get("pinned") else "(pesan terkirim; aktifkan izin 'Pin Messages' pada bot bila belum ter-pin)."
        await callback.message.answer(
            f"✅ <b>BANNER SAMBUTAN RESMI TERKIRIM</b>\n"
            f"📡 Channel: <code>{html.escape(str(res.get('channel')))}</code>\n"
            f"📌 {pin_desc}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎛️ Kembali ke Hub Channel", callback_data="adm:broadcast_prompt")],
            ]),
            parse_mode=ParseMode.HTML,
        )
    else:
        await callback.message.answer(
            f"⚠️ <b>Gagal memposting sambutan:</b>\n<code>{html.escape(str(res.get('error', 'Unknown')))}</code>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎛️ Buka Hub Channel", callback_data="adm:broadcast_prompt")],
            ]),
            parse_mode=ParseMode.HTML,
        )


@router.callback_query(F.data == "bc:customers_prompt")
async def cb_bc_customers_prompt(callback: CallbackQuery):
    cursor = await db.db.execute("SELECT COUNT(DISTINCT id) as cnt FROM customers WHERE is_banned = 0")
    row = await cursor.fetchone()
    customer_count = row["cnt"] if row else 0

    admin_pending_input[callback.from_user.id] = {"action": "broadcast_customers"}
    text = (
        f"📢 <b>SIARAN LANGSUNG KE SELURUH PEMBELI / PELANGGAN</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Target Penerima: <b>{customer_count} Pelanggan Aktif</b>\n\n"
        f"Ketik pesan pengumuman, update restok, atau voucher promo yang ingin Anda siarkan langsung ke chat pribadi pelanggan.\n\n"
        f"💡 <i>Pesan akan otomatis dikirimkan oleh @heyalkstore_bot langsung ke inbox masing-masing pelanggan beserta tombol toko!</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 Kirimkan pesan Anda di chat ini (atau ketik /batal untuk membatalkan):"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bc:channel_prompt"))
async def cb_bc_channel_prompt(callback: CallbackQuery):
    cfg = await get_channel_gate_config(db)
    if not cfg["is_configured"]:
        stock_uname = await get_bot_username(callback.bot, "heyalk_bot")
        order_uname = await get_bot_username(order_bot, "heyalkstore_bot")
        text = (
            "⚠️ <b>CHANNEL STORE BELUM DIHUBUNGKAN</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"Buat terlebih dahulu channel bernama <b>{html.escape(DEFAULT_CHANNEL_TITLE)}</b> lalu hubungkan dengan cara:\n\n"
            "1️⃣ <b>1-Klik Auto Admin:</b> Klik tombol <b>+Admin Bot Utama</b> &amp; <b>+Admin Bot Store</b> di bawah.\n"
            "2️⃣ <b>Atau Forward Pesan:</b> Teruskan (forward) 1 pesan dari channel Anda ke chat ini.\n"
            "3️⃣ <b>Atau Input Manual:</b> Masukkan <code>@username</code> / <code>-100...</code> ID channel.\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔗 +Admin Bot Utama (1-Klik)", url=build_admin_deep_link(stock_uname))],
            [InlineKeyboardButton(text="🔗 +Admin Bot Store (1-Klik)", url=build_admin_deep_link(order_uname))],
            [InlineKeyboardButton(text="✏️ Input Username/ID Channel Manual", callback_data="bc:set_field:payment_store_channel")],
            [InlineKeyboardButton(text="↩️ Kembali ke Hub Channel", callback_data="adm:broadcast_prompt")],
        ])
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        await callback.answer()
        return

    # Support format bc:channel_prompt, bc:channel_prompt:pin, or bc:channel_prompt:<0|1>:<cta_mode>
    parts = callback.data.split(":")
    pin_flag = False
    cta_mode = "none"
    if len(parts) >= 4:
        pin_flag = parts[2] == "1"
        cta_mode = parts[3] or "none"
    elif ":pin" in callback.data:
        pin_flag = True

    if cta_mode not in ("favorites", "store_only", "capcut", "none"):
        cta_mode = "none"

    cta_cycle = {
        "favorites": ("store_only", "⭐ Produk Favorit + Katalog"),
        "store_only": ("capcut", "🛍️ Katalog Saja"),
        "capcut": ("none", "🎬 Promo 2 + Katalog"),
        "none": ("favorites", "⚪ Tanpa Tombol"),
    }
    next_cta, cta_desc = cta_cycle[cta_mode]
    pin_int = "1" if pin_flag else "0"
    next_pin_int = "0" if pin_flag else "1"

    admin_pending_input[callback.from_user.id] = {
        "action": "broadcast",
        "pin": pin_flag,
        "cta_mode": cta_mode,
    }
    pin_status = "📌 YA (Auto-Pin)" if pin_flag else "⚪ Tidak"
    toggle_cb = f"bc:channel_prompt:{next_pin_int}:{cta_mode}"
    toggle_label = "📌 Matikan Auto-Pin" if pin_flag else "📌 Aktifkan Auto-Pin Pesan"
    cta_cb = f"bc:channel_prompt:{pin_int}:{next_cta}"

    store_uname = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=callback.bot)
    text = (
        f"📡 <b>STUDIO SIARAN → {html.escape(cfg['channel_title'].upper())}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Target:</b> <code>{html.escape(str(cfg['channel_target']))}</code>\n"
        f"📌 <b>Pin Setelah Kirim:</b> {pin_status}\n"
        f"🎯 <b>Tombol CTA:</b> {cta_desc} (ke @{html.escape(store_uname)})\n\n"
        f"Kirimkan <b>Pesan Teks</b> ATAU <b>Gambar/Foto + Caption</b> (atau Foto saja) di chat ini sekarang!\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 Ketik /batal untuk membatalkan:"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=toggle_label, callback_data=toggle_cb)],
        [InlineKeyboardButton(text=f"🎯 Tombol CTA: {cta_desc} (Klik Ganti)", callback_data=cta_cb)],
        [InlineKeyboardButton(text="↩️ Batal & Kembali ke Hub", callback_data="adm:broadcast_prompt")],
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data == "bc:disable_channel")
async def cb_bc_disable_channel(callback: CallbackQuery):
    await db.set_setting("payment_store_channel", "none")
    await db.set_setting("force_join_enabled", "0")
    clear_verification_cache()
    text = (
        "✅ <b>SIARAN CHANNEL &amp; GATE WAJIB JOIN TELAH DINONAKTIFKAN!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• Bot tidak lagi memblokir pembeli dengan gate channel.\n"
        "• Anda dapat menghubungkan kembali channel kapan saja melalui Hub Channel.\n"
        "• Siaran ke inbox pembeli tetap dapat digunakan kapan saja!"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Hub Channel", callback_data="adm:broadcast_prompt")],
        [InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu")],
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback.answer("Channel & Gate dinonaktifkan!", show_alert=True)


@router.callback_query(F.data.in_(["adm:key_prompt", "adm:api_keys_menu"]))
async def cb_api_keys_menu(callback: CallbackQuery):
    """Unified sub-menu for API Keys & Canva Pro Promo settings."""
    await callback.answer()
    cfg = await db.get_canva_promo_settings()
    cur_link = cfg.get("link", "-")
    is_enabled = cfg.get("enabled", "1") == "1"

    text = (
        "⚙️ <b>PUSAT PENGATURAN API KEYS &amp; CAMPAIGN PROMO</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pilih konfigurasi yang ingin Anda atur di bawah ini:\n\n"
        "🎁 <b>Promo Canva Pro Gratis (Lead Magnet):</b>\n"
        f"• Status: {'🟢 Aktif (Tampil di Bot)' if is_enabled else '🔴 Nonaktif'}\n"
        f"• Link: <code>{cur_link[:50]}...</code>\n\n"
        "🎬 <b>Promo CapCut Pro Gratis (Lead Magnet):</b>\n"
        "• Login Kredensial &amp; Akses Pro\n\n"
        "🔑 <b>Integrasi Multi-Supplier Wholesale:</b>\n"
        "• DigitalCore Reseller API\n"
        "• Prime Digital AI Reseller API\n"
        "• Blaze OTT Shop Reseller API\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<i>Ketuk tombol di bawah untuk membuka menu pengaturan masing-masing:</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎁 Promo Canva Pro", callback_data="adm:canva_settings"),
            InlineKeyboardButton(text="🎬 Promo CapCut Pro", callback_data="adm:capcut_settings"),
        ],
        [
            InlineKeyboardButton(text="🔑 API Key DigitalCore", callback_data="adm:dc_key_prompt"),
            InlineKeyboardButton(text="💎 API Key Prime Digital", callback_data="adm:prime_key_prompt"),
        ],
        [InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu")],
    ])
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:canva_settings")
async def cb_canva_settings(callback: CallbackQuery):
    """Sub-menu specifically for Canva Pro Promo campaign management."""
    await callback.answer()
    stats = await db.get_promo_stats("canva_pro")
    cfg = await db.get_canva_promo_settings()
    cur_link = cfg.get("link", "-")
    is_enabled = cfg.get("enabled", "1") == "1"
    hide_after = cfg.get("hide_after_claim", "0") == "1"
    guide_text = cfg.get("guide", "").strip() or "(Menggunakan panduan standar bot)"

    text = (
        "🎁 <b>PENGATURAN PROMO CANVA PRO GRATIS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 <b>Status Fitur:</b> {'🟢 AKTIF (Tampil di Bot)' if is_enabled else '🔴 NONAKTIF'}\n"
        f"👁️ <b>Tampilan Menu:</b> {'Sembunyikan tombol setelah klaim' if hide_after else 'Tampilkan Centang [✅ Sudah Diklaim]'}\n"
        f"👥 <b>Total Member Klaim:</b> <b>{stats.get('total_claims', 0)} orang</b>\n\n"
        f"🔗 <b>Tautan Undangan Tim (Invite Link) Aktif:</b>\n"
        f"👉 <code>{cur_link}</code>\n\n"
        f"📝 <b>Panduan Aktivasi Saat Ini:</b>\n"
        f"<blockquote>{safe_telegram_html(guide_text[:200])}</blockquote>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Ketuk tombol <b>[ 🔗 Ganti Link Invite Canva ]</b> di bawah lalu cukup paste link baru Anda di chat!</i>"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Ganti Link Invite Canva (Paste Link)", callback_data="adm:prompt_canva_link")],
        [
            InlineKeyboardButton(
                text="🔴 Nonaktifkan Promo" if is_enabled else "🟢 Aktifkan Promo",
                callback_data="adm:toggle_canva_enabled"
            ),
            InlineKeyboardButton(
                text="👁️ Mode: Tampil Centang" if hide_after else "👁️ Mode: Sembunyi",
                callback_data="adm:toggle_canva_hide"
            ),
        ],
        [
            InlineKeyboardButton(text="📝 Edit Teks Panduan", callback_data="adm:prompt_canva_guide"),
            InlineKeyboardButton(text="📊 Lihat Daftar Klaim", callback_data="adm:canva_stats_view"),
        ],
        [InlineKeyboardButton(text="↩️ Kembali ke Menu API & Promo", callback_data="adm:api_keys_menu")],
    ])

    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:prompt_canva_link")
async def cb_prompt_canva_link(callback: CallbackQuery):
    """Prompt admin to paste new Canva invite link."""
    await callback.answer()
    admin_pending_input[callback.from_user.id] = {"action": "set_canva_link"}
    cfg = await db.get_canva_promo_settings()
    cur_link = cfg.get("link", "-")

    text = (
        "🔗 <b>MASUKKAN LINK INVITE CANVA PRO BARU</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Link aktif saat ini:\n<code>{cur_link}</code>\n\n"
        "Silakan <b>paste / ketik link undangan tim Canva Pro Anda</b> ke chat ini sekarang:\n"
        "<i>(Contoh: https://www.canva.com/brand/join?token=...)</i>\n\n"
        "💡 <b>Praktis:</b> Tidak perlu ketik perintah /set_canva, langsung paste linknya ke sini."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Batal", callback_data="adm:canva_settings")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:prompt_canva_guide")
async def cb_prompt_canva_guide(callback: CallbackQuery):
    """Prompt admin to enter custom activation steps."""
    await callback.answer()
    admin_pending_input[callback.from_user.id] = {"action": "set_canva_guide"}
    text = (
        "📝 <b>EDIT TEKS PANDUAN AKTIVASI CANVA PRO</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Ketikkan teks langkah-langkah aktivasi yang ingin ditampilkan kepada pembeli.\n"
        "Atau kirim <code>reset</code> jika ingin kembali menggunakan panduan standar otomatis."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Batal", callback_data="adm:canva_settings")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:canva_stats_view")
async def cb_canva_stats_view(callback: CallbackQuery):
    """View recent claimants in a sleek callback screen."""
    await callback.answer()
    stats = await db.get_promo_stats("canva_pro")
    recent_lines = []
    for r in stats.get("recent_claims", []):
        name = r.get("first_name") or r.get("username") or str(r.get("user_id"))
        dt = (r.get("claimed_at") or "")[:16].replace("T", " ")
        recent_lines.append(f"• <code>{r.get('user_id')}</code> ({html.escape(name)}) — <i>{dt}</i>")
    recent_txt = "\n".join(recent_lines) if recent_lines else "<i>Belum ada member yang klaim</i>"

    text = (
        f"📊 <b>DAFTAR 15 MEMBER TERAKHIR KLAIM CANVA PRO</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Total Member: <b>{stats.get('total_claims', 0)} Orang</b>\n\n"
        f"{recent_txt}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Kembali ke Pengaturan Canva", callback_data="adm:canva_settings")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:capcut_settings")
async def cb_capcut_settings(callback: CallbackQuery):
    """Sub-menu specifically for CapCut Pro Promo campaign management."""
    await callback.answer()
    stats = await db.get_promo_stats("capcut_pro")
    cfg = await db.get_capcut_promo_settings()
    cur_creds = cfg.get("credentials") or cfg.get("link", "-")
    is_enabled = cfg.get("enabled", "1") == "1"
    hide_after = cfg.get("hide_after_claim", "0") == "1"
    guide_text = cfg.get("guide", "").strip() or "(Menggunakan panduan standar bot)"

    text = (
        "🎬 <b>PENGATURAN PROMO CAPCUT PRO GRATIS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🔘 <b>Status Fitur:</b> {'🟢 AKTIF (Tampil di Bot)' if is_enabled else '🔴 NONAKTIF'}\n"
        f"👁️ <b>Tampilan Menu:</b> {'Sembunyikan tombol setelah klaim' if hide_after else 'Tampilkan Centang [✅ Sudah Diklaim]'}\n"
        f"👥 <b>Total Member Klaim:</b> <b>{stats.get('total_claims', 0)} orang</b>\n\n"
        f"🔑 <b>Kredensial Login Akun CapCut Pro:</b>\n"
        f"👉 <code>{cur_creds}</code>\n\n"
        f"📝 <b>Panduan Aktivasi Saat Ini:</b>\n"
        f"<blockquote>{safe_telegram_html(guide_text[:200])}</blockquote>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Ketuk tombol <b>[ 🔑 Ganti Kredensial CapCut ]</b> di bawah lalu cukup kirim email|password di chat!</i>"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔑 Ganti Kredensial Login (email|pass)", callback_data="adm:prompt_capcut_creds")],
        [
            InlineKeyboardButton(
                text="🔴 Nonaktifkan Promo" if is_enabled else "🟢 Aktifkan Promo",
                callback_data="adm:toggle_capcut_enabled"
            ),
            InlineKeyboardButton(
                text="👁️ Mode: Tampil Centang" if hide_after else "👁️ Mode: Sembunyi",
                callback_data="adm:toggle_capcut_hide"
            ),
        ],
        [
            InlineKeyboardButton(text="📝 Edit Teks Panduan", callback_data="adm:prompt_capcut_guide"),
            InlineKeyboardButton(text="📊 Lihat Daftar Klaim", callback_data="adm:capcut_stats_view"),
        ],
        [InlineKeyboardButton(text="↩️ Kembali ke Menu API & Promo", callback_data="adm:api_keys_menu")],
    ])

    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:prompt_capcut_creds")
async def cb_prompt_capcut_creds(callback: CallbackQuery):
    """Prompt admin to paste new CapCut login credentials."""
    await callback.answer()
    admin_pending_input[callback.from_user.id] = {"action": "set_capcut_creds"}
    cfg = await db.get_capcut_promo_settings()
    cur_creds = cfg.get("credentials") or cfg.get("link", "-")

    text = (
        "🔑 <b>MASUKKAN KREDENSIAL LOGIN CAPCUT PRO BARU</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Kredensial aktif saat ini:\n<code>{cur_creds}</code>\n\n"
        "Silakan <b>ketik / paste data akun CapCut Pro Anda</b> dengan format:\n"
        "<code>email|password</code>\n\n"
        "<i>(Contoh: tidyfalconma41@capcutz.id|masuk123)</i>\n\n"
        "💡 Bot akan otomatis membagikan email dan password dengan tombol salin instan kepada pembeli!"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Batal", callback_data="adm:capcut_settings")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:prompt_capcut_guide")
async def cb_prompt_capcut_guide(callback: CallbackQuery):
    """Prompt admin to enter custom activation steps for CapCut."""
    await callback.answer()
    admin_pending_input[callback.from_user.id] = {"action": "set_capcut_guide"}
    text = (
        "📝 <b>EDIT TEKS PANDUAN AKTIVASI CAPCUT PRO</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Ketikkan teks langkah-langkah aktivasi / login yang ingin ditampilkan kepada pembeli.\n"
        "Atau kirim <code>reset</code> jika ingin kembali menggunakan panduan login standar bawaan bot."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Batal", callback_data="adm:capcut_settings")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:capcut_stats_view")
async def cb_capcut_stats_view(callback: CallbackQuery):
    """View recent CapCut claimants in a sleek callback screen."""
    await callback.answer()
    stats = await db.get_promo_stats("capcut_pro")
    recent_lines = []
    for r in stats.get("recent_claims", []):
        name = r.get("first_name") or r.get("username") or str(r.get("user_id"))
        dt = (r.get("claimed_at") or "")[:16].replace("T", " ")
        recent_lines.append(f"• <code>{r.get('user_id')}</code> ({html.escape(name)}) — <i>{dt}</i>")
    recent_txt = "\n".join(recent_lines) if recent_lines else "<i>Belum ada member yang klaim</i>"

    text = (
        f"📊 <b>DAFTAR 15 MEMBER TERAKHIR KLAIM CAPCUT PRO</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Total Member: <b>{stats.get('total_claims', 0)} Orang</b>\n\n"
        f"{recent_txt}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Kembali ke Pengaturan CapCut", callback_data="adm:capcut_settings")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:dc_key_prompt")
async def cb_dc_key_prompt(callback: CallbackQuery):
    await callback.answer()
    text = (
        "🔑 <b>PENGATURAN API KEY DIGITALCORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Untuk memperbarui API Key Reseller DigitalCore, kirimkan perintah:\n\n"
        "<code>/set_key a1b2c3d4-e5f6-7890-abcd-ef1234567890</code>\n\n"
        "💡 <i>Dapatkan Api-Key Anda di bot resmi: @DCoreStoreBot ➡️ ⚡ Reseller API</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Kembali ke Menu API & Promo", callback_data="adm:api_keys_menu")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "adm:prime_key_prompt")
async def cb_prime_key_prompt(callback: CallbackQuery):
    await callback.answer()
    text = (
        "💎 <b>PENGATURAN API KEY PRIME DIGITAL</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Untuk memperbarui API Key Reseller Prime Digital, kirimkan perintah:\n\n"
        "<code>/set_key prime psk_xxxxxxxxxxxxxxxxx</code>\n\n"
        "💡 <i>Dapatkan API Key di portal/bot resmi Prime Digital.</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Kembali ke Menu API & Promo", callback_data="adm:api_keys_menu")]
    ])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)



@router.callback_query(F.data == "sup:list")
async def cb_supplier_list(callback: CallbackQuery):
    suppliers = await db.get_all_suppliers()
    await callback.message.edit_text(
        f"🏢 *DAFTAR SUPPLIER TERDAFTAR ({len(suppliers)})*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Pilih salah satu supplier untuk melihat rincian & produknya:",
        reply_markup=supplier_list_keyboard(suppliers),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data == "sup:add_prompt")
async def cb_add_prompt(callback: CallbackQuery):
    prompt = (
        "➕ *TAMBAH SUPPLIER BARU*\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Silakan *ketik dan kirimkan username bot/channel* supplier ke chat ini.\n\n"
        "💡 *Contoh mudah:*\n"
        "`@SupplierAIBot`\n"
        "Atau:\n"
        "`@SupplierAIBot | Nama Toko | 25.00`\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        prompt,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sup:view:"))
async def cb_supplier_view(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    supplier = await db.get_supplier(sup_id)
    if not supplier:
        await callback.answer("Supplier tidak ditemukan.", show_alert=True)
        return

    products = await db.get_products_by_supplier(sup_id)
    status_str = "🟢 Aktif" if supplier.enabled else "⏸️ Dinonaktifkan"

    text = (
        f"🏢 *RINCIAN SUPPLIER: {supplier.name}*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🤖 Username: `{supplier.bot_username}`\n"
        f"💰 Saldo Deposit: *${supplier.deposit_balance:.2f}*\n"
        f"⚠️ Batas Alert Min: ${supplier.min_balance_alert:.2f}\n"
        f"📦 Total Produk: *{len(products)}* produk\n"
        f"📊 Status: {status_str}\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=supplier_detail_keyboard(supplier),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sup:toggle:"))
async def cb_supplier_toggle(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    supplier = await db.get_supplier(sup_id)
    if supplier:
        supplier.enabled = not supplier.enabled
        await db.upsert_supplier(supplier)
        state_text = "diaktifkan" if supplier.enabled else "dinonaktifkan"
        await callback.answer(f"Supplier {state_text}!", show_alert=True)
        await cb_supplier_view(callback)


@router.callback_query(F.data.startswith("sup:delete_confirm:"))
async def cb_supplier_del_confirm(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    supplier = await db.get_supplier(sup_id)
    if not supplier:
        await callback.answer("Supplier tidak ditemukan.", show_alert=True)
        return

    await callback.message.edit_text(
        f"⚠️ *KONFIRMASI HAPUS SUPPLIER*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Apakah Anda yakin ingin menghapus *{supplier.name}* ({supplier.bot_username})?\n"
        f"Seluruh produk terkait supplier ini juga akan dihapus.",
        reply_markup=supplier_delete_confirm_keyboard(sup_id),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sup:delete_do:"))
async def cb_supplier_del_do(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    await db.delete_supplier(sup_id)
    await callback.answer("✅ Supplier berhasil dihapus!", show_alert=True)
    await cb_supplier_list(callback)


@router.callback_query(F.data.startswith("sup:prods:"))
async def cb_supplier_products(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    supplier = await db.get_supplier(sup_id)
    products = await db.get_products_by_supplier(sup_id)

    lines = [
        f"📦 *PRODUK DARI {supplier.name if supplier else sup_id}*",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    if not products:
        lines.append("Belum ada produk untuk supplier ini.")
        lines.append("Gunakan tombol Tambah Produk di menu sebelumnya.")
    else:
        for p in products:
            lines.append(f"• {p.emoji} *{p.name}* ({p.duration}) — Modal ${p.supplier_price:.2f} | Jual ${p.our_price:.2f} | Stok: {p.stock}")

    lines.append("━━━━━━━━━━━━━━━━━━━━")
    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sup:add_prod:"))
async def cb_supplier_add_prod_prompt(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    supplier = await db.get_supplier(sup_id)
    bot_user = supplier.bot_username if supplier else "@bot"

    text = (
        f"➕ *TAMBAH PRODUK KE {supplier.name if supplier else sup_id}*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Kirim perintah dengan format:\n"
        f"`/tambah_produk {bot_user} Nama Produk | Durasi | Modal | Jual | Stok`\n\n"
        f"Contoh:\n"
        f"`/tambah_produk {bot_user} Canva Pro | 1 Bulan | 1.00 | 2.50 | 30`\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sup:set_balance:"))
async def cb_supplier_set_bal_prompt(callback: CallbackQuery):
    sup_id = callback.data.split(":", 2)[2]
    supplier = await db.get_supplier(sup_id)
    bot_user = supplier.bot_username if supplier else "@bot"

    text = (
        f"💰 *UPDATE SALDO {supplier.name if supplier else sup_id}*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Kirim perintah:\n"
        f"`/saldo {bot_user} 50.00`\n\n"
        f"Saldo saat ini: *${supplier.deposit_balance:.2f}*"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.MARKDOWN,
    )
    await callback.answer()


@router.callback_query(F.data == "adm:stock")
async def cb_admin_stock(callback: CallbackQuery):
    products = await db.get_all_products(enabled_only=False)
    lines = [
        "📦 <b>RINGKASAN STOK SEMUA SUPPLIER</b>",
        "<blockquote expandable>",
    ]
    for p in products:
        icon = "🟢" if p.stock > 3 else ("🟡" if p.stock > 0 else "🔴")
        pname = html.escape(p.name)
        pdur = html.escape(p.duration or "")
        dur_str = f" • {pdur}" if pdur else ""
        lines.append(f"{icon} {p.emoji} <b>{pname}</b>{dur_str}: <code>{p.stock} unit</code> (<code>${p.our_price:.2f}</code>)")
    lines.append("</blockquote>")
    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "adm:stats")
async def cb_admin_stats(callback: CallbackQuery):
    stats = await db.get_revenue_stats(30)
    rev = stats.get('total_revenue', 0.0)
    cost = stats.get('total_cost', 0.0)
    profit = stats.get('total_profit', 0.0)
    orders = stats.get('total_orders', 0)
    margin = (profit / rev * 100) if rev > 0 else 0.0
    from core.currency import _CACHED_USD_IDR
    rate = _CACHED_USD_IDR or 16300.0
    text = (
        f"📈 <b>STATISTIK PENJUALAN TOKO (30 HARI)</b>\n"
        f"<blockquote>\n"
        f"🧾 <b>Total Pesanan:</b> <code>{orders} transaksi</code>\n"
        f"💰 <b>Omset Penjualan:</b> <code>${rev:.2f}</code> <i>(~Rp {int(rev * rate):,})</i>\n"
        f"💸 <b>Total Modal:</b> <code>${cost:.2f}</code> <i>(~Rp {int(cost * rate):,})</i>\n"
        f"📈 <b>Keuntungan Bersih:</b> <code>${profit:.2f}</code> <i>(~Rp {int(profit * rate):,})</i>\n"
        f"📊 <b>Margin Keuntungan:</b> <code>{margin:.1f}%</code>\n"
        f"</blockquote>"
    )
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "adm:advice")
async def cb_admin_advice(callback: CallbackQuery):
    advice_list = await orchestrator.get_balance_distribution_advice()
    lines = [
        "🧠 <b>SARAN ALOKASI SALDO &amp; KAS AI</b>",
        "<blockquote>",
    ]
    for i, item in enumerate(advice_list):
        urgency_icon = {"critical": "🔴", "warning": "🟡", "ok": "🟢"}.get(item["urgency"], "⚪")
        sname = html.escape(item['supplier_name'])
        lines.append(f"{urgency_icon} <b>{sname}</b>")
        lines.append(f"   ├ Saldo Kas: <code>${item['current_balance']:.2f}</code>")
        lines.append(f"   ├ Rekomendasi: <code>${item['recommended_balance']:.2f}</code>")
        lines.append(f"   └ Saran Top-up: <b>+${item['topup_amount']:.2f}</b>")
        if i < len(advice_list) - 1:
            lines.append("")
    lines.append("</blockquote>")
    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "adm:report")
async def cb_admin_report(callback: CallbackQuery):
    report = await orchestrator.generate_full_report()
    text = orchestrator.format_report_html(report)
    await callback.message.edit_text(
        text,
        reply_markup=back_to_admin_menu_keyboard(),
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()


@router.callback_query(F.data == "adm:scan")
async def cb_admin_sync_now(callback: CallbackQuery):
    await cb_sync_now(callback)


@router.message(Command("scan", "sync"))
async def cmd_scan_sync(message: Message):
    if not is_admin(message.from_user.id):
        return
    status_msg = await message.answer(
        "🔄 <b>SEDANG MELAKUKAN SYNC &amp; SCAN 5 SUPPLIER REAL-TIME...</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Menghubungi API DigitalCore, Prime Digital, Blaze OTT, Nexvora &amp; Nanolaroma...\n"
        "Mohon tunggu beberapa detik ⏳",
        parse_mode=ParseMode.HTML,
    )
    try:
        stats = await _run_sync_with_channel_dispatch(message.bot)
        res_text = _format_sync_summary_html(stats, title="SINKRONISASI STOK 5 SUPPLIER SELESAI!")
        await status_msg.edit_text(res_text, reply_markup=back_to_admin_menu_keyboard(), parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"Command scan error: {e}")
        await status_msg.edit_text(f"❌ <b>Sync Gagal:</b> {html.escape(str(e))}", parse_mode=ParseMode.HTML)


# ── Notification Dispatchers (Called by Engine/Scheduler) ─

async def send_stock_update(bot: Bot, supplier_name: str, changes: list[dict]):
    """Send stock update notification to admin via batch manager or fallback."""
    if not ADMIN_USER_ID:
        return
    from core.stock_batcher import stock_batch_manager
    stock_batch_manager.add_changes(changes)


@router.callback_query(F.data.startswith("ch_qo:"))
@router.callback_query(F.data.startswith("ch_qo_close:"))
async def cb_channel_quick_order_toggle(callback: CallbackQuery):
    """Toggle 1-5 numbered Quick Order buttons on a Channel stock notification post."""
    parts = callback.data.split(":", 1)
    action = parts[0]
    batch_id = parts[1] if len(parts) > 1 else ""
    if not batch_id:
        await callback.answer()
        return

    from core.stock_batcher import stock_batch_manager
    from core.channel_gate import (
        build_stock_batch_channel_keyboard,
        get_promo_cta_flags,
        resolve_store_bot_username,
    )

    batch_data = await stock_batch_manager.get_batch(batch_id)
    if not batch_data:
        await callback.answer("⚠️ Data batch stok ini sudah kadaluarsa.", show_alert=False)
        return

    expanded = (action == "ch_qo")
    store_uname = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=callback.bot)
    promo_flags = await get_promo_cta_flags(db)
    new_kb = build_stock_batch_channel_keyboard(
        batch_id=batch_id,
        items=batch_data.get("items", []),
        store_bot_username=store_uname,
        canva_enabled=promo_flags.get("canva_enabled", True),
        expanded=expanded,
    )
    try:
        await callback.message.edit_reply_markup(reply_markup=new_kb)
    except Exception as e:
        logger.debug(f"Channel quick order markup toggle failed: {e}")
    await callback.answer("Pilih nomor 1–5 untuk langsung membuka produk di Bot Store!" if expanded else "")


@router.callback_query(F.data.startswith("stk_ch:"))
async def cb_channel_stock_page(callback: CallbackQuery):
    """Handle ◀️ / ▶️ pagination on Channel Information stock notification posts."""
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
    store_uname = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=callback.bot)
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
            logger.debug(f"Channel stock page edit notice: {e}")
    await callback.answer()


@router.callback_query(F.data.startswith("stk_pg:"))
async def cb_stock_batch_page(callback: CallbackQuery):
    """Handle 5-item pagination navigation for stock update batches."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    parts = callback.data.split(":")
    if len(parts) >= 2 and parts[1] == "noop":
        await callback.answer()
        return

    if len(parts) < 3:
        await callback.answer("Format navigasi tidak valid.", show_alert=True)
        return

    batch_id = parts[1]
    try:
        page = int(parts[2])
    except ValueError:
        await callback.answer("Halaman tidak valid.", show_alert=True)
        return

    from core.stock_batcher import stock_batch_manager
    batch_data = await stock_batch_manager.get_batch(batch_id)
    if not batch_data:
        await callback.answer("⚠️ Sesi notifikasi stok ini sudah kadaluarsa.", show_alert=True)
        return

    text, kb = stock_batch_manager.format_page(batch_data, page=page)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
        await callback.answer()
    except Exception as e:
        logger.debug(f"Error editing stock batch message page: {e}")
        await callback.answer()


@router.callback_query(F.data == "adm_cmd:sync")
async def cb_adm_cmd_sync(callback: CallbackQuery):
    """Trigger sync directly from batch notification button."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Akses khusus Administrator.", show_alert=True)
        return

    await callback.answer("🔄 Menjalankan sinkronisasi 4 multi-supplier...", show_alert=False)
    try:
        stats = await _run_sync_with_channel_dispatch(callback.bot)
        await callback.message.answer(
            _format_sync_summary_html(stats, title="SINKRONISASI 4 SUPPLIER SELESAI"),
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        logger.error(f"Error in batch sync button: {e}")
        await callback.answer(f"❌ Gagal sinkron: {e}", show_alert=True)


async def send_balance_alert(bot: Bot, supplier):
    """Send balance alert to admin."""
    if not ADMIN_USER_ID:
        return
    text = format_balance_alert(supplier)
    try:
        await bot.send_message(ADMIN_USER_ID, text, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        logger.error(f"Failed to send balance alert: {e}")


async def send_system_message(bot: Bot, text: str):
    """Send generic system message to admin."""
    if not ADMIN_USER_ID:
        return
    try:
        await bot.send_message(ADMIN_USER_ID, text, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        logger.error(f"Failed to send system message: {e}")


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_ADMIN))
async def on_stock_bot_added_as_admin(event: ChatMemberUpdated):
    """
    Automatically triggered when Bot Utama (@heyalk_bot / stock_bot) is promoted as
    Administrator of Channel Stok & Promo Informasi.
    """
    chat = event.chat
    if chat.type not in ("channel", "supergroup"):
        return

    ch_id = str(chat.id)
    ch_title = chat.title or DEFAULT_CHANNEL_TITLE
    ch_user = f"@{chat.username}" if chat.username else ch_id

    await db.set_setting("payment_store_channel", ch_id)
    await db.set_setting("store_channel_title", ch_title)
    await db.set_setting("broadcast_preferred_bot", "stock_bot")
    await db.set_setting("force_join_enabled", "1")
    invite_link = await ensure_channel_invite_link(
        db, chat.id, order_bot=order_bot, stock_bot=event.bot
    )
    clear_verification_cache()

    logger.info(
        f"Bot Utama added as Admin to {chat.type} '{ch_title}' ({ch_id}). "
        f"Force-Join enabled; invite_link={invite_link}"
    )

    if ADMIN_USER_ID:
        order_uname = await get_bot_username(order_bot, "heyalkstore_bot")
        link_disp = invite_link or "(Isi manual atau beri izin Invite Users)"
        try:
            alert_text = (
                f"🎉 <b>BOT UTAMA BERHASIL MENJADI ADMIN CHANNEL!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📢 <b>Nama Saluran:</b> {html.escape(ch_title)}\n"
                f"🆔 <b>ID Channel:</b> <code>{ch_id}</code>\n"
                f"🔗 <b>Username/Ref:</b> <code>{html.escape(ch_user)}</code>\n"
                f"🎟️ <b>Link Join Pembeli:</b> <code>{html.escape(link_disp)}</code>\n"
                f"🔒 <b>Wajib Join (User Baru &amp; Lama):</b> 🟢 <b>AKTIF OTOMATIS</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 Anda kini dapat mengirim siaran langsung dari Bot Utama atau Web Dashboard! "
                f"Pastikan <b>Bot Store (@{html.escape(order_uname)})</b> juga dijadikan Admin channel untuk cek Force-Join super cepat."
            )
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔗 +Admin Bot Store (1-Klik)", url=build_admin_deep_link(order_uname))],
                [InlineKeyboardButton(text="📌 Post & Pin Sambutan Resmi Channel", callback_data="bc:post_welcome_pin")],
                [InlineKeyboardButton(text="📦 1-Klik Siarkan Stok Ready", callback_data="bc:auto_stock_post")],
                [InlineKeyboardButton(text="🎛️ Buka Hub Channel & Siaran", callback_data="adm:broadcast_prompt")],
            ])
            await event.bot.send_message(ADMIN_USER_ID, alert_text, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.debug(f"Could not alert admin about stock_bot channel binding: {e}")


@router.channel_post()
async def on_stock_bot_channel_post_autobind(message: Message):
    """Auto-bind channel immediately if admin posts any message after promoting Bot Utama."""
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
        await db.set_setting("broadcast_preferred_bot", "stock_bot")
        await db.set_setting("force_join_enabled", "1")
        invite_link = await ensure_channel_invite_link(
            db, message.chat.id, order_bot=order_bot, stock_bot=message.bot
        )
        clear_verification_cache()
        logger.info(f"Bot Utama auto-bound channel via channel_post: '{ch_title}' ({ch_id})")
        if ADMIN_USER_ID:
            await message.bot.send_message(
                ADMIN_USER_ID,
                (
                    f"🎉 <b>CHANNEL TERHUBUNG OTOMATIS DARI POSTINGAN!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📢 <b>Nama Saluran:</b> {html.escape(ch_title)}\n"
                    f"🆔 <b>ID Channel:</b> <code>{ch_id}</code>\n"
                    f"🔗 <b>Username/Ref:</b> <code>{html.escape(ch_user)}</code>\n"
                    f"🎟️ <b>Link Join Pembeli:</b> <code>{html.escape(invite_link or '-')}</code>\n"
                    f"🔒 <b>Wajib Join Gate:</b> 🟢 <b>AKTIF</b>"
                ),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="📌 Post & Pin Sambutan Channel", callback_data="bc:post_welcome_pin")],
                    [InlineKeyboardButton(text="🎛️ Buka Hub Channel & Siaran", callback_data="adm:broadcast_prompt")],
                ]),
                parse_mode=ParseMode.HTML,
            )
    except Exception as e:
        logger.debug(f"channel_post auto-bind error (stock_bot): {e}")
