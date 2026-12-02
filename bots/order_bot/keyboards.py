"""
Inline keyboard builders for the Order Bot.
Directly replicates the UI layout from DigitalCore Telegram bot screenshots.
"""
import math
from typing import Optional, List
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from core.models import Product, Order
from bots.common.i18n import t
from bots.common.formatters import format_product_button
from core.menu_icons import get_button_icon


def main_menu_keyboard(
    lang: str = "en",
    balance: float = 0.0,
    usd_rate: float = 16300.0,
    has_claimed_canva: bool = False,
    canva_enabled: bool = True,
    hide_after_claim: bool = False,
    custom_btn_text: str = "",
    has_ignored_canva: bool = False,
    has_claimed_capcut: bool = False,
    capcut_enabled: bool = False,
    hide_after_claim_capcut: bool = False,
    custom_btn_text_capcut: str = "",
    has_ignored_capcut: bool = False,
) -> InlineKeyboardMarkup:
    """
    Main menu layout for HeyAlk Store with support for Canva & CapCut Pro campaigns:
    [ 🎁 KLAIM CANVA PRO GRATIS ]
    [ 🎬 KLAIM CAPCUT PRO GRATIS ]
    [ 🛍️ Katalog Produk & Toko ]
    [ 🧾 Pesanan Saya ]  [ 💳 Saldo: Rp 0 ]
    [ 🔔 Notifikasi ]     [ 🌐 Bahasa / Lang ]
    [ 💬 Bantuan Admin ]
    """
    import math

    from core.bot_panels import get_panel_btn_text, get_panel_icon

    ic_store = get_panel_icon("store", for_button=True)
    ic_orders = get_panel_icon("orders", for_button=True)
    ic_balance = get_panel_icon("balance", for_button=True)
    ic_notif = get_panel_icon("notifications", for_button=True)
    ic_lang = get_panel_icon("lang", for_button=True)
    ic_support = get_panel_icon("support", for_button=True)

    lbl_store = get_panel_btn_text("store", lang=lang)
    lbl_orders = get_panel_btn_text("orders", lang=lang)
    lbl_balance = get_panel_btn_text("balance", lang=lang)
    lbl_notif = get_panel_btn_text("notifications", lang=lang)
    lbl_lang = get_panel_btn_text("lang", lang=lang)
    lbl_support = get_panel_btn_text("support", lang=lang)

    store_btn = f"{ic_store} {lbl_store}"
    orders_btn = f"{ic_orders} {lbl_orders}"
    bal_idr = int(math.ceil(balance * usd_rate / 1000.0) * 1000) if balance > 0 else 0
    balance_btn = f"{ic_balance} Rp {bal_idr:,}".replace(",", ".") if bal_idr > 0 else f"{ic_balance} {lbl_balance}: Rp 0"
    notifications_btn = f"{ic_notif} {lbl_notif}"
    language_btn = f"{ic_lang} {lbl_lang}"
    support_btn = f"{ic_support} {lbl_support}"

    keyboard_rows = []

    # 1. Promo Canva Pro Free Claim Banner Button (hanya muncul bagi member yang belum klaim)
    if canva_enabled and not has_claimed_canva and not has_ignored_canva:
        default_txt = "🎁 Claim Promo Canva Pro" if lang == "id" else "🎁 Claim Free Canva Pro"
        claim_text = custom_btn_text.strip() if custom_btn_text and custom_btn_text.strip() else default_txt
        keyboard_rows.append([InlineKeyboardButton(text=claim_text, callback_data="promo:claim_canva", style="success")])

    # 2. Promo CapCut Pro / Slot 2 Free Claim Banner Button (hanya muncul bagi member yang belum klaim)
    if capcut_enabled and not has_claimed_capcut and not has_ignored_capcut:
        default_cc_txt = "🎁 Claim Promo CapCut Pro" if lang == "id" else "🎁 Claim Free CapCut Pro"
        claim_cc_text = custom_btn_text_capcut.strip() if custom_btn_text_capcut and custom_btn_text_capcut.strip() else default_cc_txt
        keyboard_rows.append([InlineKeyboardButton(text=claim_cc_text, callback_data="promo:claim_capcut", style="success")])

    fav_btn = "⭐ Produk Favorit" if lang == "id" else "⭐ Favorite Products"
    keyboard_rows.extend([
        [
            InlineKeyboardButton(text=store_btn, callback_data="menu:browse", style="primary"),
        ],
        [
            InlineKeyboardButton(text=fav_btn, callback_data="menu:favorites", style="danger"),
        ],
        [
            InlineKeyboardButton(text=orders_btn, callback_data="menu:orders", style="primary"),
            InlineKeyboardButton(text=balance_btn, callback_data="menu:balance", style="success"),
        ],
        [
            InlineKeyboardButton(text=language_btn, callback_data="menu:lang", style="success"),
            InlineKeyboardButton(text=support_btn, callback_data="menu:support", style="primary"),
        ],
    ])

    return InlineKeyboardMarkup(inline_keyboard=keyboard_rows)


def canva_promo_claim_keyboard(invite_url: str, already_claimed: bool = False, lang: str = "en") -> InlineKeyboardMarkup:
    """Symmetrical, clean keyboard for Canva Pro promo claim screen (hides ignore after claimed)."""
    btn_link = "🔗 Buka Link Invite Canva Pro" if lang == "id" else "🔗 Open Canva Pro Invite"
    btn_catalog = "🛍️ Katalog Toko" if lang == "id" else "🛍️ Store Catalog"
    btn_home = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    btn_ignore = "❌ Abaikan Promo Ini" if lang == "id" else "❌ Ignore This Promo"

    rows = []
    if invite_url and invite_url.startswith("http"):
        rows.append([InlineKeyboardButton(text=btn_link, url=invite_url, style="success")])
    rows.append([
        InlineKeyboardButton(text=btn_catalog, callback_data="menu:browse", style="primary"),
        InlineKeyboardButton(text=btn_home, callback_data="menu:main"),
    ])
    if not already_claimed:
        rows.append([InlineKeyboardButton(text=btn_ignore, callback_data="promo:ignore_canva", style="danger")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def capcut_promo_claim_keyboard(
    invite_url: str = "",
    already_claimed: bool = False,
    lang: str = "en",
    promo_title: str = "CapCut Pro",
) -> InlineKeyboardMarkup:
    """Keyboard for Slot-2 Promo (CapCut Pro or Custom Promo) claim screen."""
    safe_title = (promo_title or "CapCut Pro").strip()[:28]
    btn_link = f"🌐 Buka / Klaim {safe_title}" if lang == "id" else f"🌐 Open / Claim {safe_title}"
    btn_catalog = "🛍️ Jelajahi Produk Toko" if lang == "id" else "🛍️ Explore Store Catalog"
    btn_home = "🏠 Kembali ke Dashboard Utama" if lang == "id" else "🏠 Return to Main Dashboard"
    btn_ignore = "❌ Abaikan promo ini" if lang == "id" else "❌ Ignore this promo"

    target_url = invite_url if invite_url and invite_url.startswith("http") else "https://www.capcut.com/"
    rows = [
        [InlineKeyboardButton(text=btn_link, url=target_url, style="success")],
        [InlineKeyboardButton(text=btn_catalog, callback_data="menu:browse", style="primary")],
        [InlineKeyboardButton(text=btn_home, callback_data="menu:main")],
        [InlineKeyboardButton(text=btn_ignore, callback_data="promo:ignore_capcut", style="danger")],
    ]

    return InlineKeyboardMarkup(inline_keyboard=rows)


def products_keyboard(products: list[Product], page: int = 0,
                      per_page: int = 10, lang: str = "en",
                      usd_rate: float = 16300.0,
                      active_cat: str = "all") -> InlineKeyboardMarkup:
    """
    Product listing keyboard with category tabs and pagination in IDR.
    """
    start = page * per_page
    end = start + per_page
    page_products = products[start:end]

    buttons = []

    # Category Quick Filters at top (6 core categories requested: ChatGPT, Gemini, Spotify, CapCut, VPN, API Token)
    ic_api = get_button_icon("icon_cat_api")
    ic_vpn = get_button_icon("icon_cat_vpn")
    ic_refresh = get_button_icon("icon_menu_refresh")
    ic_home = get_button_icon("icon_menu_home")

    cat_row1 = [
        InlineKeyboardButton(text="🌟 ChatGPT" if active_cat == "chatgpt" else "🤖 ChatGPT", callback_data="cat:chatgpt", style="danger" if active_cat == "chatgpt" else "primary"),
        InlineKeyboardButton(text="🌟 Gemini" if active_cat == "gemini" else "✨ Gemini", callback_data="cat:gemini", style="danger" if active_cat == "gemini" else "success"),
        InlineKeyboardButton(text="🌟 Spotify" if active_cat == "spotify" else "🎵 Spotify", callback_data="cat:spotify", style="danger" if active_cat == "spotify" else "primary"),
    ]
    cat_row2 = [
        InlineKeyboardButton(text="🌟 CapCut" if active_cat == "capcut" else "🎬 CapCut", callback_data="cat:capcut", style="danger" if active_cat == "capcut" else "success"),
        InlineKeyboardButton(text="🌟 VPN" if active_cat == "vpn" else f"{ic_vpn} VPN", callback_data="cat:vpn", style="danger" if active_cat == "vpn" else "primary"),
        InlineKeyboardButton(text="🌟 API Token" if active_cat == "api" else f"{ic_api} API Token", callback_data="cat:api", style="danger" if active_cat == "api" else "success"),
    ]
    buttons.append(cat_row1)
    buttons.append(cat_row2)

    for idx, p in enumerate(page_products):
        text = format_product_button(p, lang, usd_rate=usd_rate)
        row_style = "primary" if idx % 2 == 1 else None
        buttons.append([
            InlineKeyboardButton(
                text=text,
                callback_data=f"prod:{p.id}:{active_cat}",
                style=row_style,
            )
        ])

    # Pagination with page counter (Prev | Page/Total | Next)
    import math
    total_pages = max(1, math.ceil(len(products) / per_page))
    if total_pages > 1:
        nav = [
            InlineKeyboardButton(
                text="👈 Prev",
                callback_data=f"page:{active_cat}:{max(0, page - 1)}" if page > 0 else "noop",
                style="primary" if page > 0 else None,
            ),
            InlineKeyboardButton(text=f"📄 {page + 1} / {total_pages}", callback_data="noop"),
            InlineKeyboardButton(
                text="Next 👉",
                callback_data=f"page:{active_cat}:{page + 1}" if end < len(products) else "noop",
                style="primary" if end < len(products) else None,
            ),
        ]
        buttons.append(nav)

    # When viewing a filtered category, show quick button to return to full catalog
    if active_cat != "all":
        all_lbl = "🌟 Semua Katalog" if lang == "id" else "🌟 All Catalog"
        buttons.append([InlineKeyboardButton(text=all_lbl, callback_data="cat:all", style="primary")])

    # Bottom action buttons: [ 🔄 Refresh ] [ 🏠 Main Menu ]
    refresh_lbl = f"{ic_refresh} " + ("Segarkan" if lang == "id" else "Refresh")
    home_lbl = f"{ic_home} " + ("Menu Utama" if lang == "id" else "Main Menu")
    buttons.append([
        InlineKeyboardButton(text=refresh_lbl, callback_data=f"cat:{active_cat}", style="success"),
        InlineKeyboardButton(text=home_lbl, callback_data="menu:main", style="primary"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def product_detail_keyboard(product: Product, lang: str = "en", usd_rate: float = 16300.0, active_cat: str = "all", qty: int = 1) -> InlineKeyboardMarkup:
    """
    Clean product detail keyboard with interactive Qty stepper, Buy Now, Top Up, and Back to Catalog.
    """
    from bots.common.formatters import calc_quantity_pricing
    buttons = []

    if product.stock > 0:
        max_qty = max(1, int(product.stock))
        qty = max(1, min(int(qty or 1), max_qty))

        if max_qty > 1:
            minus_qty = max(1, qty - 1)
            plus_qty = min(max_qty, qty + 1)
            buttons.append([
                InlineKeyboardButton(
                    text="➖",
                    callback_data=f"prod_qty:{product.id}:{minus_qty}:{active_cat}" if qty > 1 else "noop",
                    style="danger" if qty > 1 else None,
                ),
                InlineKeyboardButton(text=f"Qty: {qty} / {max_qty}", callback_data="noop", style="primary"),
                InlineKeyboardButton(
                    text="➕",
                    callback_data=f"prod_qty:{product.id}:{plus_qty}:{active_cat}" if qty < max_qty else "noop",
                    style="success" if qty < max_qty else None,
                ),
            ])

        p1 = calc_quantity_pricing(product, 1, usd_rate)
        total_idr = int(p1["total_idr"]) * qty
        total_str = f"Rp {total_idr:,}".replace(",", ".")
        if qty > 1:
            buy_now_text = f"⚡ Beli Sekarang (x{qty} • {total_str})" if lang == "id" else f"⚡ Buy Now (x{qty} • {total_str})"
        else:
            buy_now_text = f"⚡ Beli Sekarang ({total_str})" if lang == "id" else f"⚡ Buy Now ({total_str})"
        buttons.append([InlineKeyboardButton(text=buy_now_text, callback_data=f"buy:{product.id}:{qty}", style="success")])
    else:
        notify_text = "🔔 Beritahu Saat Ready" if lang == "id" else "🔔 Notify Me"
        buttons.append([InlineKeyboardButton(text=notify_text, callback_data=f"notify:{product.id}", style="primary")])

    topup_text = "💳 Top Up Saldo" if lang == "id" else "💳 Top Up Balance"
    buttons.append([InlineKeyboardButton(text=topup_text, callback_data="topup:start", style="primary")])

    ic_back = get_button_icon("icon_menu_back")
    back_lbl = f"{ic_back} " + ("Kembali ke Katalog" if lang == "id" else "Back to Catalog")
    buttons.append([InlineKeyboardButton(text=back_lbl, callback_data=f"cat:{active_cat}", style="danger")])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def order_history_keyboard(orders: list[Order], page: int = 0,
                           total_orders: int = 0, per_page: int = 5,
                           lang: str = "en") -> InlineKeyboardMarkup:
    """
    Order history keyboard matching Screenshot 5:
    Row 1: [ 1️⃣ ] [ 2️⃣ ] [ 3️⃣ ] [ 4️⃣ ] [ 5️⃣ ]
    Row 2: [ 👈 ] [ 1 / 1 ] [ 👉 ]
    Row 3: [ 🏠 Main Menu ]
    """
    number_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    start = page * per_page
    end = start + per_page
    page_orders = orders[start:end]

    buttons = []

    # Number pills row
    pills_row = []
    for idx, o in enumerate(page_orders, start=1):
        lbl = number_emojis[idx - 1] if idx <= len(number_emojis) else str(idx)
        pills_row.append(InlineKeyboardButton(text=lbl, callback_data=f"order_view:{o.id}", style="primary" if idx % 2 == 1 else "success"))
    if pills_row:
        buttons.append(pills_row)

    # Pagination row
    total_pages = max(1, math.ceil(len(orders) / per_page))
    current_page_display = f"{page + 1} / {total_pages}"

    nav_row = [
        InlineKeyboardButton(
            text="👈",
            callback_data=f"opage:{max(0, page - 1)}" if page > 0 else "noop",
            style="primary" if page > 0 else None,
        ),
        InlineKeyboardButton(text=current_page_display, callback_data="noop"),
        InlineKeyboardButton(
            text="👉",
            callback_data=f"opage:{page + 1}" if end < len(orders) else "noop",
            style="primary" if end < len(orders) else None,
        ),
    ]
    buttons.append(nav_row)

    # Main menu button
    buttons.append([
        InlineKeyboardButton(text=t("btn_main_menu", lang), callback_data="menu:main", style="primary"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def single_order_keyboard(order_id: int, lang: str = "en", order: Order = None) -> InlineKeyboardMarkup:
    """Single order receipt contextual actions matching order status."""
    from core.models import OrderStatus
    buttons = []

    is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0

    if order:
        if is_topup:
            if order.status == OrderStatus.DELIVERED:
                buttons.append([
                    InlineKeyboardButton(
                        text="💳 Cek Saldo Dompet" if lang == "id" else "💳 View Wallet Balance",
                        callback_data="menu:balance",
                        style="primary",
                    ),
                    InlineKeyboardButton(
                        text="➕ Top-Up Lagi" if lang == "id" else "➕ Top-Up Again",
                        callback_data="topup:start",
                        style="success",
                    ),
                ])
            elif order.status in (OrderStatus.PENDING, OrderStatus.AWAITING_VERIFICATION):
                pay_txt = "💳 Lanjutkan Pembayaran" if lang == "id" else "💳 Continue Payment"
                cancel_txt = "❌ Batalkan Pesanan" if lang == "id" else "❌ Cancel Order"
                buttons.append([
                    InlineKeyboardButton(text=pay_txt, callback_data=f"pay_retry:{order.id}", style="success"),
                    InlineKeyboardButton(text=cancel_txt, callback_data=f"order_cancel:{order.id}", style="danger"),
                ])
            else:
                buttons.append([
                    InlineKeyboardButton(
                        text="➕ Top-Up Saldo Baru" if lang == "id" else "➕ New Top-Up",
                        callback_data="topup:start",
                        style="success",
                    ),
                ])
        else:
            if order.status == OrderStatus.PENDING:
                pay_txt = "💳 Lanjutkan Pembayaran" if lang == "id" else "💳 Continue Payment"
                cancel_txt = "❌ Batalkan Pesanan" if lang == "id" else "❌ Cancel Order"
                buttons.append([
                    InlineKeyboardButton(text=pay_txt, callback_data=f"pay_retry:{order.id}", style="success"),
                    InlineKeyboardButton(text=cancel_txt, callback_data=f"order_cancel:{order.id}", style="danger"),
                ])
            elif order.status == OrderStatus.AWAITING_VERIFICATION:
                cs_txt = "💬 Hubungi Admin untuk Konfirmasi" if lang == "id" else "💬 Contact Support for Confirmation"
                buttons.append([
                    InlineKeyboardButton(text=cs_txt, url="https://t.me/heyalkaaaa", style="primary"),
                ])
            elif order.status == OrderStatus.DELIVERED:
                reorder_txt = "🛍️ Beli Produk Ini Lagi" if lang == "id" else "🛍️ Buy This Item Again"
                buttons.append([
                    InlineKeyboardButton(text=reorder_txt, callback_data=f"prod:{order.product_id}:all", style="success"),
                ])
            elif order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.FAILED):
                reorder_txt = "🛍️ Pesan Ulang Produk" if lang == "id" else "🛍️ Reorder Product"
                buttons.append([
                    InlineKeyboardButton(text=reorder_txt, callback_data=f"prod:{order.product_id}:all", style="primary"),
                ])

    buttons.append([
        InlineKeyboardButton(text=t("btn_back", lang), callback_data="menu:orders", style="primary"),
        InlineKeyboardButton(text=t("btn_main_menu", lang), callback_data="menu:main", style="success"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def language_selection_keyboard() -> InlineKeyboardMarkup:
    """Language switcher keyboard."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇸 English (Default)", callback_data="set_lang:en", style="primary")],
        [InlineKeyboardButton(text="🇮🇩 Bahasa Indonesia", callback_data="set_lang:id", style="success")],
        [InlineKeyboardButton(text="↩️ Back / Kembali", callback_data="menu:main", style="danger")],
    ])


def reseller_api_keyboard(lang: str = "en", admin_username: str = "heyalkaaaa") -> InlineKeyboardMarkup:
    """Reseller API sub-menu keyboard (Coming Soon)."""
    contact_text = f"💬 Hubungi Admin @{admin_username}" if lang == "id" else f"💬 Contact Admin @{admin_username}"
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=contact_text, url=f"https://t.me/{admin_username}", style="primary")],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main", style="success")],
    ])


def balance_keyboard(lang: str = "en", admin_username: str = "heyalkaaaa", balance: float = 0.0) -> InlineKeyboardMarkup:
    """Balance & deposit keyboard with direct shopping CTA."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    shop_text = "🛍️ Lanjut Belanja di Katalog" if lang == "id" else "🛍️ Browse Products Catalog"
    topup_text = "➕ Isi Saldo / Top-Up Lagi" if balance > 0 else ("➕ Isi Saldo / Top-Up Sekarang" if lang == "id" else "➕ Top-Up Balance Now")
    admin_text = f"💬 Chat Admin" if lang == "id" else f"💬 Contact Admin"

    if balance > 0:
        rows = [
            [InlineKeyboardButton(text=shop_text, callback_data="menu:browse", style="primary")],
            [InlineKeyboardButton(text=topup_text, callback_data="topup:start", style="success")],
            [
                InlineKeyboardButton(text=home_text, callback_data="menu:main", style="primary"),
                InlineKeyboardButton(text=admin_text, url=f"https://t.me/{admin_username}", style="success"),
            ]
        ]
    else:
        rows = [
            [InlineKeyboardButton(text=topup_text, callback_data="topup:start", style="success")],
            [InlineKeyboardButton(text=shop_text, callback_data="menu:browse", style="primary")],
            [
                InlineKeyboardButton(text=home_text, callback_data="menu:main", style="primary"),
                InlineKeyboardButton(text=admin_text, url=f"https://t.me/{admin_username}", style="success"),
            ]
        ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def topup_nominal_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Nominal selection keyboard for balance top-up."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    back_wallet = "↩️ Kembali ke Dompet" if lang == "id" else "↩️ Back to Wallet"
    custom_amt = "✏️ Nominal Kustom" if lang == "id" else "✏️ Custom Amount"
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💵 Rp 20.000", callback_data="topup_amt:20000", style="primary"),
            InlineKeyboardButton(text="💵 Rp 50.000", callback_data="topup_amt:50000", style="success"),
        ],
        [
            InlineKeyboardButton(text="💵 Rp 100.000", callback_data="topup_amt:100000", style="success"),
            InlineKeyboardButton(text="💵 Rp 200.000", callback_data="topup_amt:200000", style="primary"),
        ],
        [
            InlineKeyboardButton(text="💵 Rp 500.000", callback_data="topup_amt:500000", style="primary"),
            InlineKeyboardButton(text=custom_amt, callback_data="topup_amt:custom", style="success"),
        ],
        [
            InlineKeyboardButton(text=back_wallet, callback_data="menu:balance", style="danger"),
            InlineKeyboardButton(text=home_text, callback_data="menu:main", style="primary"),
        ]
    ])


def topup_methods_keyboard(order_id: int, settings: dict, lang: str = "en") -> InlineKeyboardMarkup:
    """Choose payment method keyboard for balance top-up."""
    buttons = []
    if settings.get("payment_qris_active", "1") == "1":
        buttons.append([
            InlineKeyboardButton(
                text="⚡ QRIS (⚡ Instan & Otomatis)" if lang == "id" else "⚡ QRIS (⚡ Instant & Automated)",
                callback_data=f"pay_method:{order_id}:qris",
                style="success",
            )
        ])
    row2 = []
    if settings.get("payment_dana_active", "1") == "1":
        row2.append(InlineKeyboardButton(text="💙 DANA", callback_data=f"pay_method:{order_id}:dana", style="primary"))
    if settings.get("payment_bank_active", "1") == "1":
        bank_name = settings.get("payment_bank_name", "Transfer Bank").strip()
        row2.append(InlineKeyboardButton(text=f"🏦 {bank_name}", callback_data=f"pay_method:{order_id}:bank", style="primary"))
    if row2:
        buttons.append(row2)
    cancel_text = "❌ Batalkan Top-Up" if lang == "id" else "❌ Cancel Top-Up"
    buttons.append([
        InlineKeyboardButton(text=cancel_text, callback_data=f"cancel:{order_id}", style="danger")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def support_keyboard(lang: str = "en", admin_username: str = "heyalkaaaa") -> InlineKeyboardMarkup:
    """Dedicated Support keyboard with direct Admin Telegram link."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"💬 Chat Admin @{admin_username}" if lang == "id" else f"💬 Chat Admin @{admin_username}",
            url=f"https://t.me/{admin_username}",
            style="primary",
        )],
        [InlineKeyboardButton(
            text="📢 Channel Info Stok & Promo" if lang == "id" else "📢 Stock Channel & Promo",
            url="https://t.me/heyalk_store",
            style="success",
        )],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main", style="primary")],
    ])


def notifications_keyboard(lang: str = "en", restock_enabled: bool = True, sound_enabled: bool = True) -> InlineKeyboardMarkup:
    """Interactive notification preferences keyboard."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"

    # Restock toggle button
    if restock_enabled:
        btn_restock = "🔕 Nonaktifkan Notif Restok" if lang == "id" else "🔕 Disable Restock Alerts"
        restock_style = "danger"
    else:
        btn_restock = "🔔 Nyalakan Notif Restok" if lang == "id" else "🔔 Enable Restock Alerts"
        restock_style = "success"

    # Loud/Sound toggle button
    if sound_enabled:
        btn_sound = "🔊 Suara Notif HP: Berdering" if lang == "id" else "🔊 Phone Alert: Loud"
        sound_style = "success"
    else:
        btn_sound = "🔕 Suara Notif HP: Senyap" if lang == "id" else "🔕 Phone Alert: Muted"
        sound_style = "danger"

    btn_guide = "📱 Cara Agar Notif Bunyi di HP" if lang == "id" else "📱 How to Unmute Alerts on Phone"
    btn_channel = "📢 Gabung Channel Resmi Toko" if lang == "id" else "📢 Join Official Store Channel"

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_restock, callback_data="notif:toggle_restock", style=restock_style)],
        [InlineKeyboardButton(text=btn_sound, callback_data="notif:toggle_sound", style=sound_style)],
        [InlineKeyboardButton(text=btn_guide, callback_data="notif:guide_device", style="primary")],
        [InlineKeyboardButton(text=btn_channel, url="https://t.me/heyalk_store", style="success")],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main", style="primary")],
    ])


def notification_guide_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Back button for notification device guide screen."""
    back_text = "↩️ Kembali ke Pengaturan Notifikasi" if lang == "id" else "↩️ Back to Notifications"
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=back_text, callback_data="menu:notifications", style="primary")],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main", style="success")],
    ])


def payment_keyboard(order_id: int, lang: str = "en") -> InlineKeyboardMarkup:
    """Payment confirmation buttons."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=t("btn_pay_confirm", lang),
            callback_data=f"paid:{order_id}",
            style="success",
        )],
        [InlineKeyboardButton(
            text=t("btn_cancel", lang),
            callback_data=f"cancel:{order_id}",
            style="danger",
        )],
    ])


def payment_methods_keyboard(
    order_id: int,
    settings: dict,
    lang: str = "en",
    balance: float = 0.0,
    order_usd: float = 0.0,
    usd_rate: float = 16300.0,
) -> InlineKeyboardMarkup:
    """Choose payment method keyboard with explicit wallet balance display."""
    import math
    buttons = []

    if settings.get("payment_qris_active", "1") == "1":
        qris_lbl = "⚡ QRIS (Instan & Otomatis)" if lang == "id" else "⚡ QRIS (Instant & Automated)"
        buttons.append([
            InlineKeyboardButton(
                text=qris_lbl,
                callback_data=f"pay_method:{order_id}:qris",
                style="success",
            )
        ])

    # DANA & Bank Transfer
    row2 = []
    if settings.get("payment_dana_active", "1") == "1":
        row2.append(
            InlineKeyboardButton(
                text="💙 DANA",
                callback_data=f"pay_method:{order_id}:dana",
                style="primary",
            )
        )
    if settings.get("payment_bank_active", "1") == "1":
        raw_b = settings.get("payment_bank_name", "Transfer Bank").strip()
        if raw_b.lower().startswith("bank "):
            b_label = raw_b
        elif raw_b.lower() in ("bca", "bri", "bni", "mandiri", "cimb", "bsi", "permata", "jago", "seabank"):
            b_label = f"Bank {raw_b.upper()}"
        else:
            b_label = raw_b if raw_b else ("Bank Transfer" if lang == "en" else "Transfer Bank")

        row2.append(
            InlineKeyboardButton(
                text=f"🏦 {b_label}",
                callback_data=f"pay_method:{order_id}:bank",
                style="primary",
            )
        )
    if row2:
        buttons.append(row2)

    # Explicit Balance checkout option (shows live wallet balance)
    bal_idr = int(math.ceil(balance * usd_rate / 1000.0) * 1000) if balance > 0 else 0
    bal_str = f"Rp {bal_idr:,}".replace(",", ".")
    bal_lbl = f"💳 Bayar Pakai Saldo (Saldo: {bal_str})" if lang == "id" else f"💳 Pay with Wallet (Bal: {bal_str})"
    buttons.append([
        InlineKeyboardButton(
            text=bal_lbl,
            callback_data=f"pay_method:{order_id}:balance",
            style="success" if balance > 0 else "primary",
        )
    ])

    # Cancel
    buttons.append([
        InlineKeyboardButton(
            text="❌ Batalkan Pesanan" if lang == "id" else "❌ Cancel Order",
            callback_data=f"cancel:{order_id}",
            style="danger",
        )
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def payment_confirm_keyboard(order_id: int, method: str, lang: str = "en") -> InlineKeyboardMarkup:
    """Payment screen with confirmation and change method buttons."""
    buttons = []
    # If customer selected DANA or Bank, give 1-click switch to QRIS
    if method in ("dana", "bank"):
        buttons.append([
            InlineKeyboardButton(
                text="⚡ Mau Instan? Bayar via QRIS (⚡ Instan)" if lang == "id" else "⚡ Want Instant? Pay via QRIS (⚡ Instant)",
                callback_data=f"pay_method:{order_id}:qris",
                style="primary",
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="✅ Saya Sudah Transfer / Bayar" if lang == "id" else "✅ I Have Paid",
            callback_data=f"paid:{order_id}",
            style="success",
        )
    ])
    buttons.append([
        InlineKeyboardButton(
            text="🔄 Ganti Metode Pembayaran" if lang == "id" else "🔄 Change Payment Method",
            callback_data=f"pay_retry:{order_id}",
            style="primary",
        ),
        InlineKeyboardButton(
            text="❌ Batal" if lang == "id" else "❌ Cancel",
            callback_data=f"cancel:{order_id}",
            style="danger",
        ),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def customer_order_delivered_keyboard(product_id: Optional[int] = None, lang: str = "en") -> InlineKeyboardMarkup:
    """
    Interactive buttons sent below order delivery matching authentic Supplier DS layout:
    [ 🔄 Beli Lagi ]
    [ 📦 Pesanan Saya ] [ 🛍️ Katalog Toko ]
    [ 💬 Hubungi Customer Service ]
    """
    reorder_text = "🔄 Beli Lagi" if lang == "id" else "🔄 Reorder"
    orders_text = "📦 Pesanan Saya" if lang == "id" else "📦 My Orders"
    catalog_text = "🛍️ Katalog Toko" if lang == "id" else "🛍️ Store Catalog"
    support_text = "💬 Bantuan CS" if lang == "id" else "💬 Customer Support"

    reorder_cb = f"prod:{product_id}" if product_id else "menu:browse"

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=reorder_text, callback_data=reorder_cb, style="success")],
        [
            InlineKeyboardButton(text=orders_text, callback_data="menu:orders", style="primary"),
            InlineKeyboardButton(text=catalog_text, callback_data="menu:browse", style="success"),
        ],
        [
            InlineKeyboardButton(text=support_text, url="https://t.me/heyalkaaaa", style="primary"),
        ]
    ])
