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

    # 1. Promo Canva Pro Free Claim Banner Button (stays visible after claim; only hidden if ignored or disabled)
    if canva_enabled and not has_ignored_canva:
        default_txt = "🎁 KLAIM CANVA PRO GRATIS" if lang == "id" else "🎁 CLAIM FREE CANVA PRO"
        claim_text = custom_btn_text.strip() if custom_btn_text and custom_btn_text.strip() else default_txt
        keyboard_rows.append([InlineKeyboardButton(text=claim_text, callback_data="promo:claim_canva")])

    # 2. Promo CapCut Pro Free Claim Banner Button
    if capcut_enabled and not has_ignored_capcut:
        if not has_claimed_capcut:
            default_cc_txt = "🎬 KLAIM CAPCUT PRO GRATIS" if lang == "id" else "🎬 CLAIM FREE CAPCUT PRO"
            claim_cc_text = custom_btn_text_capcut.strip() if custom_btn_text_capcut and custom_btn_text_capcut.strip() else default_cc_txt
            keyboard_rows.append([InlineKeyboardButton(text=claim_cc_text, callback_data="promo:claim_capcut")])
        # Hide after claim
        pass

    keyboard_rows.extend([
        [InlineKeyboardButton(text=store_btn, callback_data="menu:browse")],
        [
            InlineKeyboardButton(text=orders_btn, callback_data="menu:orders"),
            InlineKeyboardButton(text=balance_btn, callback_data="menu:balance"),
        ],
        [
            InlineKeyboardButton(text=notifications_btn, callback_data="menu:notifications"),
            InlineKeyboardButton(text=language_btn, callback_data="menu:lang"),
        ],
        [
            InlineKeyboardButton(text=support_btn, callback_data="menu:support"),
        ],
    ])

    return InlineKeyboardMarkup(inline_keyboard=keyboard_rows)


def canva_promo_claim_keyboard(invite_url: str, already_claimed: bool = False, lang: str = "en") -> InlineKeyboardMarkup:
    """Keyboard for Canva Pro promo claim screen with direct invite button, ignore option, and return to dashboard."""
    btn_link = "🔗 Buka Link Invite Canva Pro" if lang == "id" else "🔗 Open Canva Pro Invite"
    btn_catalog = "🛍️ Jelajahi Produk Toko" if lang == "id" else "🛍️ Explore Store Catalog"
    btn_home = "🏠 Kembali ke Dashboard Utama" if lang == "id" else "🏠 Return to Main Dashboard"
    btn_ignore = "❌ Abaikan promo ini" if lang == "id" else "❌ Ignore this promo"

    rows = []
    if invite_url and invite_url.startswith("http"):
        rows.append([InlineKeyboardButton(text=btn_link, url=invite_url)])
    rows.append([InlineKeyboardButton(text=btn_catalog, callback_data="menu:browse")])
    rows.append([InlineKeyboardButton(text=btn_home, callback_data="menu:main")])
    rows.append([InlineKeyboardButton(text=btn_ignore, callback_data="promo:ignore_canva")])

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
        [InlineKeyboardButton(text=btn_link, url=target_url)],
        [InlineKeyboardButton(text=btn_catalog, callback_data="menu:browse")],
        [InlineKeyboardButton(text=btn_home, callback_data="menu:main")],
        [InlineKeyboardButton(text=btn_ignore, callback_data="promo:ignore_capcut")],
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

    # Category Quick Filters at top with active indicator
    ic_all = get_button_icon("icon_cat_all")
    ic_ai = get_button_icon("icon_cat_ai")
    ic_api = get_button_icon("icon_cat_api")
    ic_stream = get_button_icon("icon_cat_stream")
    ic_vpn = get_button_icon("icon_cat_vpn")
    ic_prod = get_button_icon("icon_cat_prod")
    ic_refresh = get_button_icon("icon_menu_refresh")
    ic_home = get_button_icon("icon_menu_home")

    cat_all_text = "Semua" if lang == "id" else "All"
    cat_ai_text = "Akun AI" if lang == "id" else "AI Accounts"
    cat_api_text = "API Token" if lang == "id" else "API Tokens"
    cat_stream_text = "Streaming"
    cat_vpn_text = "VPN"
    cat_prod_text = "Kantor" if lang == "id" else "Office"

    cat_row1 = [
        InlineKeyboardButton(text=f"🌟 {cat_all_text}" if active_cat == "all" else f"{ic_all} {cat_all_text}", callback_data="cat:all"),
        InlineKeyboardButton(text=f"🌟 {cat_ai_text}" if active_cat == "ai" else f"{ic_ai} {cat_ai_text}", callback_data="cat:ai"),
        InlineKeyboardButton(text=f"🌟 {cat_api_text}" if active_cat == "api" else f"{ic_api} {cat_api_text}", callback_data="cat:api"),
    ]
    cat_row2 = [
        InlineKeyboardButton(text=f"🌟 {cat_stream_text}" if active_cat == "stream" else f"{ic_stream} {cat_stream_text}", callback_data="cat:stream"),
        InlineKeyboardButton(text=f"🌟 {cat_vpn_text}" if active_cat == "vpn" else f"{ic_vpn} {cat_vpn_text}", callback_data="cat:vpn"),
        InlineKeyboardButton(text=f"🌟 {cat_prod_text}" if active_cat == "prod" else f"{ic_prod} {cat_prod_text}", callback_data="cat:prod"),
    ]
    buttons.append(cat_row1)
    buttons.append(cat_row2)

    for p in page_products:
        text = format_product_button(p, lang, usd_rate=usd_rate)
        buttons.append([
            InlineKeyboardButton(
                text=text,
                callback_data=f"prod:{p.id}:{active_cat}"
            )
        ])

    # Pagination with page counter (Prev | Page/Total | Next)
    import math
    total_pages = max(1, math.ceil(len(products) / per_page))
    if total_pages > 1:
        nav = [
            InlineKeyboardButton(
                text="👈 Prev",
                callback_data=f"page:{active_cat}:{max(0, page - 1)}" if page > 0 else "noop"
            ),
            InlineKeyboardButton(text=f"📄 {page + 1} / {total_pages}", callback_data="noop"),
            InlineKeyboardButton(
                text="Next 👉",
                callback_data=f"page:{active_cat}:{page + 1}" if end < len(products) else "noop"
            ),
        ]
        buttons.append(nav)

    # Bottom action buttons: [ 🔄 Refresh ] [ 🏠 Main Menu ]
    refresh_lbl = f"{ic_refresh} " + ("Segarkan" if lang == "id" else "Refresh")
    home_lbl = f"{ic_home} " + ("Menu Utama" if lang == "id" else "Main Menu")
    buttons.append([
        InlineKeyboardButton(text=refresh_lbl, callback_data=f"cat:{active_cat}"),
        InlineKeyboardButton(text=home_lbl, callback_data="menu:main"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def product_detail_keyboard(product: Product, lang: str = "en", usd_rate: float = 16300.0, active_cat: str = "all") -> InlineKeyboardMarkup:
    """
    Product detail layout with multi-quantity purchase buttons & discount ala Supplier DS:
    [ 🛍️ Beli 1x (Rp 19.000) ]   [ 🛍️ Beli 5x (Rp 90.000) ]
    [ 🛍️ Beli 10x (Rp 174.000) ] [ 🔢 Custom Qty ]
    [ ↩️ Kembali ke Katalog ]    [ 🏠 Menu Utama ]
    """
    import math
    from bots.common.formatters import calc_quantity_pricing
    buttons = []

    if product.stock > 0:
        p1 = calc_quantity_pricing(product, 1, usd_rate)
        p1_str = f"Rp {p1['total_idr']:,}".replace(",", ".")
        b1_text = f"🛍️ Beli 1x ({p1_str})" if lang == "id" else f"🛍️ Buy 1x ({p1_str})"

        row1 = [InlineKeyboardButton(text=b1_text, callback_data=f"buy:{product.id}:1")]

        if product.stock >= 5:
            p5 = calc_quantity_pricing(product, 5, usd_rate)
            p5_str = f"Rp {p5['total_idr']:,}".replace(",", ".")
            disc_label = f" (-{p5['discount_percent']}%)" if p5['discount_percent'] > 0 else ""
            b5_text = f"🛍️ Beli 5x ({p5_str}){disc_label}" if lang == "id" else f"🛍️ Buy 5x ({p5_str}){disc_label}"
            row1.append(InlineKeyboardButton(text=b5_text, callback_data=f"buy:{product.id}:5"))
        elif product.stock >= 2:
            p_all = calc_quantity_pricing(product, product.stock, usd_rate)
            p_all_str = f"Rp {p_all['total_idr']:,}".replace(",", ".")
            b_all_text = f"🛍️ Beli {product.stock}x ({p_all_str})" if lang == "id" else f"🛍️ Buy {product.stock}x ({p_all_str})"
            row1.append(InlineKeyboardButton(text=b_all_text, callback_data=f"buy:{product.id}:{product.stock}"))

        buttons.append(row1)

        row2 = []
        if product.stock >= 10:
            p10 = calc_quantity_pricing(product, 10, usd_rate)
            p10_str = f"Rp {p10['total_idr']:,}".replace(",", ".")
            disc10_label = f" (-{p10['discount_percent']}%)" if p10['discount_percent'] > 0 else ""
            b10_text = f"🛍️ Beli 10x ({p10_str}){disc10_label}" if lang == "id" else f"🛍️ Buy 10x ({p10_str}){disc10_label}"
            row2.append(InlineKeyboardButton(text=b10_text, callback_data=f"buy:{product.id}:10"))

        custom_text = "🔢 Custom Qty" if lang == "id" else "🔢 Custom Quantity"
        row2.append(InlineKeyboardButton(text=custom_text, callback_data=f"buy_custom:{product.id}"))
        buttons.append(row2)

    else:
        notify_text = "🔔 Beritahu Saat Ready" if lang == "id" else "🔔 Notify Me"
        buttons.append([
            InlineKeyboardButton(
                text=notify_text,
                callback_data=f"notify:{product.id}"
            )
        ])

    ic_back = get_button_icon("icon_menu_back")
    ic_home = get_button_icon("icon_menu_home")
    back_lbl = f"{ic_back} " + ("Kembali ke Katalog" if lang == "id" else "Back to Catalog")
    home_lbl = f"{ic_home} " + ("Menu Utama" if lang == "id" else "Main Menu")
    buttons.append([
        InlineKeyboardButton(text=back_lbl, callback_data=f"cat:{active_cat}"),
        InlineKeyboardButton(text=home_lbl, callback_data="menu:main"),
    ])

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
        pills_row.append(InlineKeyboardButton(text=lbl, callback_data=f"order_view:{o.id}"))
    if pills_row:
        buttons.append(pills_row)

    # Pagination row
    total_pages = max(1, math.ceil(len(orders) / per_page))
    current_page_display = f"{page + 1} / {total_pages}"

    nav_row = [
        InlineKeyboardButton(
            text="👈",
            callback_data=f"opage:{max(0, page - 1)}" if page > 0 else "noop"
        ),
        InlineKeyboardButton(text=current_page_display, callback_data="noop"),
        InlineKeyboardButton(
            text="👉",
            callback_data=f"opage:{page + 1}" if end < len(orders) else "noop"
        ),
    ]
    buttons.append(nav_row)

    # Main menu button
    buttons.append([
        InlineKeyboardButton(text=t("btn_main_menu", lang), callback_data="menu:main"),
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
                        callback_data="menu:balance"
                    ),
                    InlineKeyboardButton(
                        text="➕ Top-Up Lagi" if lang == "id" else "➕ Top-Up Again",
                        callback_data="topup:start"
                    ),
                ])
            elif order.status in (OrderStatus.PENDING, OrderStatus.AWAITING_VERIFICATION):
                pay_txt = "💳 Lanjutkan Pembayaran" if lang == "id" else "💳 Continue Payment"
                cancel_txt = "❌ Batalkan Pesanan" if lang == "id" else "❌ Cancel Order"
                buttons.append([
                    InlineKeyboardButton(text=pay_txt, callback_data=f"pay_retry:{order.id}"),
                    InlineKeyboardButton(text=cancel_txt, callback_data=f"order_cancel:{order.id}"),
                ])
            else:
                buttons.append([
                    InlineKeyboardButton(
                        text="➕ Top-Up Saldo Baru" if lang == "id" else "➕ New Top-Up",
                        callback_data="topup:start"
                    ),
                ])
        else:
            if order.status == OrderStatus.PENDING:
                pay_txt = "💳 Lanjutkan Pembayaran" if lang == "id" else "💳 Continue Payment"
                cancel_txt = "❌ Batalkan Pesanan" if lang == "id" else "❌ Cancel Order"
                buttons.append([
                    InlineKeyboardButton(text=pay_txt, callback_data=f"pay_retry:{order.id}"),
                    InlineKeyboardButton(text=cancel_txt, callback_data=f"order_cancel:{order.id}"),
                ])
            elif order.status == OrderStatus.AWAITING_VERIFICATION:
                cs_txt = "💬 Hubungi Admin untuk Konfirmasi" if lang == "id" else "💬 Contact Support for Confirmation"
                buttons.append([
                    InlineKeyboardButton(text=cs_txt, url="https://t.me/heyalkaaaa"),
                ])
            elif order.status == OrderStatus.DELIVERED:
                reorder_txt = "🛍️ Beli Produk Ini Lagi" if lang == "id" else "🛍️ Buy This Item Again"
                buttons.append([
                    InlineKeyboardButton(text=reorder_txt, callback_data=f"prod:{order.product_id}:all"),
                ])
            elif order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.FAILED):
                reorder_txt = "🛍️ Pesan Ulang Produk" if lang == "id" else "🛍️ Reorder Product"
                buttons.append([
                    InlineKeyboardButton(text=reorder_txt, callback_data=f"prod:{order.product_id}:all"),
                ])

    buttons.append([
        InlineKeyboardButton(text=f"↩️ {t('btn_back', lang)}", callback_data="menu:orders"),
        InlineKeyboardButton(text=f"🏠 {t('btn_main_menu', lang)}", callback_data="menu:main"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def language_selection_keyboard() -> InlineKeyboardMarkup:
    """Language switcher keyboard."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇸 English (Default)", callback_data="set_lang:en")],
        [InlineKeyboardButton(text="🇮🇩 Bahasa Indonesia", callback_data="set_lang:id")],
        [InlineKeyboardButton(text="↩️ Back / Kembali", callback_data="menu:main")],
    ])


def reseller_api_keyboard(lang: str = "en", admin_username: str = "heyalkaaaa") -> InlineKeyboardMarkup:
    """Reseller API sub-menu keyboard (Coming Soon)."""
    contact_text = f"💬 Hubungi Admin @{admin_username}" if lang == "id" else f"💬 Contact Admin @{admin_username}"
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=contact_text, url=f"https://t.me/{admin_username}")],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main")],
    ])


def balance_keyboard(lang: str = "en", admin_username: str = "heyalkaaaa", balance: float = 0.0) -> InlineKeyboardMarkup:
    """Balance & deposit keyboard with direct shopping CTA."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    shop_text = "🛍️ Lanjut Belanja di Katalog" if lang == "id" else "🛍️ Browse Products Catalog"
    topup_text = "➕ Isi Saldo / Top-Up Lagi" if balance > 0 else ("➕ Isi Saldo / Top-Up Sekarang" if lang == "id" else "➕ Top-Up Balance Now")
    admin_text = f"💬 Chat Admin" if lang == "id" else f"💬 Contact Admin"

    if balance > 0:
        rows = [
            [InlineKeyboardButton(text=shop_text, callback_data="menu:browse")],
            [InlineKeyboardButton(text=topup_text, callback_data="topup:start")],
            [
                InlineKeyboardButton(text=home_text, callback_data="menu:main"),
                InlineKeyboardButton(text=admin_text, url=f"https://t.me/{admin_username}"),
            ]
        ]
    else:
        rows = [
            [InlineKeyboardButton(text=topup_text, callback_data="topup:start")],
            [InlineKeyboardButton(text=shop_text, callback_data="menu:browse")],
            [
                InlineKeyboardButton(text=home_text, callback_data="menu:main"),
                InlineKeyboardButton(text=admin_text, url=f"https://t.me/{admin_username}"),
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
            InlineKeyboardButton(text="💵 Rp 20.000", callback_data="topup_amt:20000"),
            InlineKeyboardButton(text="💵 Rp 50.000", callback_data="topup_amt:50000"),
        ],
        [
            InlineKeyboardButton(text="💵 Rp 100.000", callback_data="topup_amt:100000"),
            InlineKeyboardButton(text="💵 Rp 200.000", callback_data="topup_amt:200000"),
        ],
        [
            InlineKeyboardButton(text="💵 Rp 500.000", callback_data="topup_amt:500000"),
            InlineKeyboardButton(text=custom_amt, callback_data="topup_amt:custom"),
        ],
        [
            InlineKeyboardButton(text=back_wallet, callback_data="menu:balance"),
            InlineKeyboardButton(text=home_text, callback_data="menu:main"),
        ]
    ])


def topup_methods_keyboard(order_id: int, settings: dict, lang: str = "en") -> InlineKeyboardMarkup:
    """Choose payment method keyboard for balance top-up."""
    buttons = []
    if settings.get("payment_qris_active", "1") == "1":
        buttons.append([
            InlineKeyboardButton(
                text="⚡ QRIS (⚡ Instan & Otomatis)" if lang == "id" else "⚡ QRIS (⚡ Instant & Automated)",
                callback_data=f"pay_method:{order_id}:qris"
            )
        ])
    row2 = []
    if settings.get("payment_dana_active", "1") == "1":
        row2.append(InlineKeyboardButton(text="💙 DANA", callback_data=f"pay_method:{order_id}:dana"))
    if settings.get("payment_bank_active", "1") == "1":
        bank_name = settings.get("payment_bank_name", "Transfer Bank").strip()
        row2.append(InlineKeyboardButton(text=f"🏦 {bank_name}", callback_data=f"pay_method:{order_id}:bank"))
    if row2:
        buttons.append(row2)
    cancel_text = "❌ Batalkan Top-Up" if lang == "id" else "❌ Cancel Top-Up"
    buttons.append([
        InlineKeyboardButton(text=cancel_text, callback_data=f"cancel:{order_id}")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def support_keyboard(lang: str = "en", admin_username: str = "heyalkaaaa") -> InlineKeyboardMarkup:
    """Dedicated Support keyboard with direct Admin Telegram link."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"💬 Chat Admin @{admin_username}" if lang == "id" else f"💬 Chat Admin @{admin_username}",
            url=f"https://t.me/{admin_username}"
        )],
        [InlineKeyboardButton(
            text="📢 Channel Info Stok & Promo" if lang == "id" else "📢 Stock Channel & Promo",
            url="https://t.me/heyalk_store"
        )],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main")],
    ])


def notifications_keyboard(lang: str = "en", restock_enabled: bool = True, sound_enabled: bool = True) -> InlineKeyboardMarkup:
    """Interactive notification preferences keyboard."""
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"

    # Restock toggle button
    if restock_enabled:
        btn_restock = "🔕 Nonaktifkan Notif Restok" if lang == "id" else "🔕 Disable Restock Alerts"
    else:
        btn_restock = "🔔 Nyalakan Notif Restok" if lang == "id" else "🔔 Enable Restock Alerts"

    # Loud/Sound toggle button
    if sound_enabled:
        btn_sound = "🔊 Suara Notif HP: Berdering" if lang == "id" else "🔊 Phone Alert: Loud"
    else:
        btn_sound = "🔕 Suara Notif HP: Senyap" if lang == "id" else "🔕 Phone Alert: Muted"

    btn_guide = "📱 Cara Agar Notif Bunyi di HP" if lang == "id" else "📱 How to Unmute Alerts on Phone"
    btn_channel = "📢 Gabung Channel Resmi Toko" if lang == "id" else "📢 Join Official Store Channel"

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_restock, callback_data="notif:toggle_restock")],
        [InlineKeyboardButton(text=btn_sound, callback_data="notif:toggle_sound")],
        [InlineKeyboardButton(text=btn_guide, callback_data="notif:guide_device")],
        [InlineKeyboardButton(text=btn_channel, url="https://t.me/heyalk_store")],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main")],
    ])


def notification_guide_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Back button for notification device guide screen."""
    back_text = "↩️ Kembali ke Pengaturan Notifikasi" if lang == "id" else "↩️ Back to Notifications"
    home_text = "🏠 Menu Utama" if lang == "id" else "🏠 Main Menu"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=back_text, callback_data="menu:notifications")],
        [InlineKeyboardButton(text=home_text, callback_data="menu:main")],
    ])


def payment_keyboard(order_id: int, lang: str = "en") -> InlineKeyboardMarkup:
    """Payment confirmation buttons."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=t("btn_pay_confirm", lang),
            callback_data=f"paid:{order_id}"
        )],
        [InlineKeyboardButton(
            text=t("btn_cancel", lang),
            callback_data=f"cancel:{order_id}"
        )],
    ])


def payment_methods_keyboard(order_id: int, settings: dict, lang: str = "en") -> InlineKeyboardMarkup:
    """Choose payment method keyboard."""
    buttons = []

    # QRIS with lightning icon and (⚡ Instan & Otomatis)
    if settings.get("payment_qris_active", "1") == "1":
        qris_lbl = "⚡ QRIS (⚡ Instan & Otomatis)" if lang == "id" else "⚡ QRIS (⚡ Instant & Automated)"
        buttons.append([
            InlineKeyboardButton(
                text=qris_lbl,
                callback_data=f"pay_method:{order_id}:qris"
            )
        ])

    # DANA & Bank Transfer
    row2 = []
    if settings.get("payment_dana_active", "1") == "1":
        row2.append(
            InlineKeyboardButton(
                text="💙 DANA",
                callback_data=f"pay_method:{order_id}:dana"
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
                callback_data=f"pay_method:{order_id}:bank"
            )
        )
    if row2:
        buttons.append(row2)

    # Balance 1-click checkout
    buttons.append([
        InlineKeyboardButton(
            text="💳 Bayar dengan Saldo Akun" if lang == "id" else "💳 Pay with Account Balance",
            callback_data=f"pay_method:{order_id}:balance"
        )
    ])

    # Cancel
    buttons.append([
        InlineKeyboardButton(
            text="❌ Batalkan Pesanan" if lang == "id" else "❌ Cancel Order",
            callback_data=f"cancel:{order_id}"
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
                callback_data=f"pay_method:{order_id}:qris"
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="✅ Saya Sudah Transfer / Bayar" if lang == "id" else "✅ I Have Paid",
            callback_data=f"paid:{order_id}"
        )
    ])
    buttons.append([
        InlineKeyboardButton(
            text="🔄 Ganti Metode Pembayaran" if lang == "id" else "🔄 Change Payment Method",
            callback_data=f"pay_retry:{order_id}"
        ),
        InlineKeyboardButton(
            text="❌ Batal" if lang == "id" else "❌ Cancel",
            callback_data=f"cancel:{order_id}"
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
        [InlineKeyboardButton(text=reorder_text, callback_data=reorder_cb)],
        [
            InlineKeyboardButton(text=orders_text, callback_data="menu:orders"),
            InlineKeyboardButton(text=catalog_text, callback_data="menu:browse"),
        ],
        [
            InlineKeyboardButton(text=support_text, url="https://t.me/heyalkaaaa"),
        ]
    ])
