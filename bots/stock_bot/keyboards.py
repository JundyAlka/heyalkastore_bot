"""
Inline keyboard builders for the Stock & Admin Dashboard Bot.
Provides interactive screen-based management matching the store bot UI.
"""
import math
from typing import Optional
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from core.models import Supplier, Product, Order, OrderStatus


def admin_main_menu_keyboard(dashboard_url: str = "https://heyalk-bot.101.32.245.240.nip.io",
                             last_sync_time: str = "",
                             pending_orders_count: int = 0,
                             sync_interval_min: int = 5) -> InlineKeyboardMarkup:
    """
    Main interactive dashboard screen for admin bot matching the store bot layout.
    """
    sync_text = f"🔄 Sync & Jadwal ({sync_interval_min}m)" if sync_interval_min else "🔄 Sync Multi-Supplier"
    orders_badge = f"⏳ Order Tertunggu ({pending_orders_count})" if pending_orders_count > 0 else "⏳ Order Tertunggu (0)"

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📦 Kelola Produk & Harga Jual", callback_data="adm:products_screen"),
            InlineKeyboardButton(text="🔢 Atur Urutan Produk", callback_data="adm:reorder_menu:0"),
        ],
        [
            InlineKeyboardButton(text="⏸️ Nonaktifkan / Aktifkan Produk", callback_data="adm:prod_toggle_menu:active:0"),
        ],
        [
            InlineKeyboardButton(text=orders_badge, callback_data="adm:orders_pending"),
            InlineKeyboardButton(text="📜 Riwayat Order", callback_data="adm:orders_history:0"),
        ],
        [
            InlineKeyboardButton(text="🏢 Mitra Supplier", callback_data="sup:list"),
            InlineKeyboardButton(text="💰 Saldo & Modal", callback_data="adm:balance_screen"),
        ],
        [
            InlineKeyboardButton(text=sync_text, callback_data="adm:sync_interval_menu"),
            InlineKeyboardButton(text="🔑 API Keys & Promo 🎁", callback_data="adm:api_keys_menu"),
        ],
        [
            InlineKeyboardButton(text="💳 Atur Pembayaran (QRIS/DANA/Bank)", callback_data="adm:payments_menu"),
            InlineKeyboardButton(text="📢 Hub Channel & Force-Join", callback_data="adm:broadcast_prompt"),
        ],
        [
            InlineKeyboardButton(text="📡 Kirim Siaran Channel (Murni)", callback_data="bc:channel_prompt"),
        ],
        [
            InlineKeyboardButton(text="🎨 Kustomisasi Tampilan & Deskripsi Toko", callback_data="adm:customization_menu"),
        ],
        [
            InlineKeyboardButton(text="👁️ Deteksi Interaksi Pembeli", callback_data="ia:sum:today"),
            InlineKeyboardButton(text="🔴 Live", callback_data="ia:live"),
        ],
        [
            InlineKeyboardButton(text="📈 Laporan Bisnis AI", callback_data="adm:report"),
            InlineKeyboardButton(text="🌐 Web Dashboard ↗", url=dashboard_url),
        ],
    ])


def admin_customization_keyboard() -> InlineKeyboardMarkup:
    """Sub-menu for store branding, descriptions, and icon customization."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✨ Edit Deskripsi Panel Utama", callback_data="adm:edit_welcome_prompt"),
        ],
        [
            InlineKeyboardButton(text="🎨 Edit Ikon Menu & Navigasi", callback_data="adm:menu_icons_menu"),
        ],
        [
            InlineKeyboardButton(text="📋 Template Deskripsi Default Produk", callback_data="adm:default_desc_prompt"),
        ],
        [
            InlineKeyboardButton(text="🔢 Atur Urutan Produk (Katalog)", callback_data="adm:reorder_menu:0"),
        ],
        [
            InlineKeyboardButton(text="↩️ Kembali ke Menu Utama", callback_data="adm:menu"),
        ],
    ])


def admin_pending_orders_keyboard(orders: list[Order], products_map: dict = None, usd_rate: float = 16300.0) -> InlineKeyboardMarkup:
    """Keyboard for listing pending orders that need verification."""
    import re
    products_map = products_map or {}
    buttons = []
    for o in orders:
        is_topup = getattr(o, "supplier_id", "") == "topup" or getattr(o, "product_id", 0) == 0
        if is_topup:
            price_idr = int(round(o.our_price * usd_rate))
            if o.notes:
                m = re.search(r"topup_idr:(\d+)", o.notes)
                if m:
                    price_idr = int(m.group(1))
            text = f"⏳ #TOPUP-{o.id:04d} • Top-Up Saldo • Rp {price_idr:,}".replace(",", ".")
        else:
            prod = products_map.get(o.product_id)
            prod_title = prod.name[:18] if prod else f"#{o.product_id}"
            price_idr = int(round(o.our_price * usd_rate))
            text = f"⏳ #{o.id:04d} • {prod_title} (×{o.quantity}) • Rp {price_idr:,}".replace(",", ".")
        buttons.append([
            InlineKeyboardButton(text=text, callback_data=f"adm_ord:view:{o.id}")
        ])

    buttons.append([
        InlineKeyboardButton(text="📜 Lihat Riwayat Orderan Selesai", callback_data="adm:orders_history:0"),
    ])
    buttons.append([
        InlineKeyboardButton(text="🔄 Segarkan Antrian", callback_data="adm:orders_pending"),
        InlineKeyboardButton(text="🔙 Menu Utama", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_order_detail_keyboard(order: Order, customer_username: str = "") -> InlineKeyboardMarkup:
    """Action buttons for a single order view."""
    buttons = []
    if order.status in (OrderStatus.PENDING, OrderStatus.AWAITING_VERIFICATION, OrderStatus.PENDING_SUPPLIER_BALANCE):
        buttons.append([
            InlineKeyboardButton(text="✅ Verifikasi & Kirim Otomatis", callback_data=f"adm_ord:verify:{order.id}"),
            InlineKeyboardButton(text="🧪 Kirim Manual / Test", callback_data=f"adm_ord:fulfill_test:{order.id}"),
        ])
        buttons.append([
            InlineKeyboardButton(text="❌ Tolak Pembayaran", callback_data=f"adm_ord:reject:{order.id}"),
        ])

    if order.delivery_data:
        buttons.append([
            InlineKeyboardButton(text="📥 File Kredensial (.txt)", callback_data=f"adm_ord:file:{order.id}"),
            InlineKeyboardButton(text="📋 Salin Kredensial", callback_data=f"adm_ord:copy_cred:{order.id}"),
        ])
        buttons.append([
            InlineKeyboardButton(text="🔄 Ganti Akun / Klaim Garansi", callback_data=f"adm_ord:manual_prompt:{order.id}"),
        ])
    else:
        buttons.append([
            InlineKeyboardButton(text="⚡ Kirim Manual ke Pembeli", callback_data=f"adm_ord:manual_prompt:{order.id}"),
        ])

    row_user = []
    if customer_username:
        clean_user = customer_username.lstrip("@").strip()
        if clean_user:
            row_user.append(InlineKeyboardButton(text="💬 Chat Pembeli", url=f"https://t.me/{clean_user}"))

    row_user.append(InlineKeyboardButton(text="🌐 Dashboard", url="https://heyalk-bot.101.32.245.240.nip.io/"))
    buttons.append(row_user)

    buttons.append([
        InlineKeyboardButton(text="⏳ Antrian Tertunggu", callback_data="adm:orders_pending"),
        InlineKeyboardButton(text="📜 Riwayat Order", callback_data="adm:orders_history:0"),
    ])
    buttons.append([
        InlineKeyboardButton(text="🔙 Menu Utama", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_order_history_keyboard(orders: list[Order], page: int = 0, total_pages: int = 1, products_map: dict = None, usd_rate: float = 16300.0) -> InlineKeyboardMarkup:
    """Paginated order history keyboard."""
    import re
    products_map = products_map or {}
    buttons = []
    status_icons = {
        OrderStatus.DELIVERED: "✅",
        OrderStatus.PROCESSING: "⚙️",
        OrderStatus.AWAITING_VERIFICATION: "⏳",
        OrderStatus.PENDING: "⏳",
        OrderStatus.CANCELLED: "❌",
        OrderStatus.REFUNDED: "↩️",
        OrderStatus.FAILED: "⚠️",
    }

    for o in orders:
        is_topup = getattr(o, "supplier_id", "") == "topup" or getattr(o, "product_id", 0) == 0
        if is_topup:
            icon = "💳"
            price_idr = int(round(o.our_price * usd_rate))
            if o.notes:
                m = re.search(r"topup_idr:(\d+)", o.notes)
                if m:
                    price_idr = int(m.group(1))
            btn_text = f"{icon} #TOPUP-{o.id:04d} • Top-Up Saldo • Rp {price_idr:,}".replace(",", ".")
        else:
            icon = status_icons.get(o.status, "📦")
            prod = products_map.get(o.product_id)
            prod_title = prod.name[:16] if prod else f"#{o.product_id}"
            price_idr = int(round(o.our_price * usd_rate))
            btn_text = f"{icon} #{o.id:04d} • {prod_title} (×{o.quantity}) • Rp {price_idr:,}".replace(",", ".")
        buttons.append([
            InlineKeyboardButton(text=btn_text, callback_data=f"adm_ord:view:{o.id}")
        ])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="👈 Prev", callback_data=f"adm:orders_history:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"📄 {page + 1}/{total_pages}", callback_data="noop"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="Next 👉", callback_data=f"adm:orders_history:{page + 1}"))
    buttons.append(nav)

    buttons.append([
        InlineKeyboardButton(text="⏳ Antrian Tertunggu", callback_data="adm:orders_pending"),
        InlineKeyboardButton(text="🔙 Menu Utama", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_product_list_keyboard(products: list[Product], page: int = 0,
                               per_page: int = 8) -> InlineKeyboardMarkup:
    """
    Interactive product list screen where admin can tap any product to adjust it.
    Only displays the authentic product icon without duplicate status dots.
    """
    start = page * per_page
    end = start + per_page
    page_products = products[start:end]

    buttons = []
    for p in page_products:
        dur = f" • {p.duration}" if p.duration else ""
        stock_badge = f"📦 {p.stock}" if p.stock > 0 else "❌ 0"
        disabled_tag = "" if p.enabled else " [OFF]"
        # No duplicate status dot - clean single product icon
        text = f"{p.emoji or '📦'} {p.name}{dur} | ${p.our_price:.2f} | {stock_badge}{disabled_tag}"
        buttons.append([
            InlineKeyboardButton(text=text, callback_data=f"adm_prod:view:{p.id}")
        ])

    # Pagination
    total_pages = max(1, math.ceil(len(products) / per_page))
    if len(products) > per_page:
        nav = [
            InlineKeyboardButton(
                text="👈 Prev",
                callback_data=f"adm_ppage:{max(0, page - 1)}" if page > 0 else "noop"
            ),
            InlineKeyboardButton(text=f"{page + 1} / {total_pages}", callback_data="noop"),
            InlineKeyboardButton(
                text="Next 👉",
                callback_data=f"adm_ppage:{page + 1}" if end < len(products) else "noop"
            ),
        ]
        buttons.append(nav)

    buttons.append([
        InlineKeyboardButton(text="⏱️ Atur Waktu Sync", callback_data="adm:sync_interval_menu"),
        InlineKeyboardButton(text="🔄 Sync Sekarang", callback_data="adm:sync_now"),
    ])
    buttons.append([
        InlineKeyboardButton(text="🔢 Atur Urutan Produk (Pindah Posisi)", callback_data="adm:reorder_menu:0"),
    ])
    buttons.append([
        InlineKeyboardButton(text="↩️ Menu Utama Admin", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_reorder_keyboard(
    products: list[Product],
    page: int = 0,
    per_page: int = 10,
    mode: str = "move",
    disabled_count: int = 0,
) -> InlineKeyboardMarkup:
    """
    Interactive keyboard to pick a product slot number (#1..#10 per page) to move/reorder
    or quick-disable directly, plus pagination and disabled products access.
    """
    total_pages = max(1, math.ceil(len(products) / per_page))
    page = max(0, min(page, total_pages - 1))
    start = page * per_page
    end = start + per_page
    page_products = products[start:end]

    buttons = []
    # Two rows of 5 slot buttons each
    row1 = []
    row2 = []
    for idx_in_page, p in enumerate(page_products):
        global_pos = start + idx_in_page + 1
        if mode == "toggle":
            btn = InlineKeyboardButton(
                text=f"⏸️ #{global_pos}",
                callback_data=f"adm_reorder:off:{p.id}:{global_pos}:{page}"
            )
        elif mode == "swap":
            btn = InlineKeyboardButton(
                text=f"🔄 #{global_pos}",
                callback_data=f"adm_reorder:select:{p.id}:{global_pos}:{page}:swap"
            )
        else:
            btn = InlineKeyboardButton(
                text=f"#{global_pos}",
                callback_data=f"adm_reorder:select:{p.id}:{global_pos}:{page}:move"
            )
        if idx_in_page < 5:
            row1.append(btn)
        else:
            row2.append(btn)

    if row1:
        buttons.append(row1)
    if row2:
        buttons.append(row2)

    if total_pages > 1:
        buttons.append([
            InlineKeyboardButton(
                text=f"◀️ Hal {page}" if page > 0 else "⏹️ Awal",
                callback_data=f"adm_reorder:page:{page - 1}:{mode}" if page > 0 else "noop"
            ),
            InlineKeyboardButton(text=f"📌 {page + 1} / {total_pages}", callback_data="noop"),
            InlineKeyboardButton(
                text=f"Hal {page + 2} ▶️" if end < len(products) else "⏹️ Akhir",
                callback_data=f"adm_reorder:page:{page + 1}:{mode}" if end < len(products) else "noop"
            ),
        ])

    move_lbl = "✅ 📥 Sisipkan/Turun" if mode == "move" else "📥 Sisipkan/Turun"
    swap_lbl = "✅ 🔄 Tukar (Swap)" if mode == "swap" else "🔄 Tukar Posisi"
    toggle_lbl = "✅ ⏸️ Nonaktifkan" if mode == "toggle" else "⏸️ Nonaktifkan Cepat"

    buttons.append([
        InlineKeyboardButton(text=move_lbl, callback_data=f"adm_reorder:mode:move:{page}"),
        InlineKeyboardButton(text=swap_lbl, callback_data=f"adm_reorder:mode:swap:{page}"),
    ])
    buttons.append([
        InlineKeyboardButton(text=toggle_lbl, callback_data=f"adm_reorder:mode:toggle:{page}"),
        InlineKeyboardButton(text=f"⚪ Nonaktif ({disabled_count})", callback_data="adm:prod_toggle_menu:off:0"),
    ])
    buttons.append([
        InlineKeyboardButton(text="🔄 Reset Urutan Default", callback_data="adm_reorder:reset"),
        InlineKeyboardButton(text="📦 Kelola Produk", callback_data="adm:products_screen"),
    ])
    buttons.append([
        InlineKeyboardButton(text="↩️ Menu Utama Admin", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_product_toggle_keyboard(
    items: list[tuple[Optional[int], Product]],
    filt: str = "active",
    page: int = 0,
    per_page: int = 10,
    active_count: int = 0,
    off_count: int = 0,
) -> InlineKeyboardMarkup:
    """
    1-tap enable/disable product panel for Bot Utama.
    `items` holds tuples of (1-based catalog slot or None if disabled, Product).
    """
    total_pages = max(1, math.ceil(len(items) / per_page))
    page = max(0, min(page, total_pages - 1))
    start = page * per_page
    end = start + per_page
    page_items = items[start:end]

    buttons = [
        [
            InlineKeyboardButton(
                text=f"{'✅ ' if filt == 'active' else ''}🟢 Aktif ({active_count})",
                callback_data="adm:prod_toggle_menu:active:0",
            ),
            InlineKeyboardButton(
                text=f"{'✅ ' if filt == 'off' else ''}⚪ Nonaktif ({off_count})",
                callback_data="adm:prod_toggle_menu:off:0",
            ),
        ]
    ]

    for slot_num, p in page_items:
        dur = f" {p.duration}" if p.duration else ""
        if p.enabled:
            slot_prefix = f"#{slot_num} " if slot_num else ""
            label = f"🟢 {slot_prefix}{p.emoji or '📦'} {p.name}{dur}"[:46] + " • Klik Off"
        else:
            rsn = (getattr(p, "auto_disabled_reason", "") or "")
            tag = "[Manual]" if rsn == "manual" else ("[Dup]" if rsn == "smart_router" else "[Off]")
            label = f"⚪ {tag} {p.name}{dur}"[:46] + " • Klik On"
        buttons.append([
            InlineKeyboardButton(
                text=label,
                callback_data=f"adm_tog:switch:{p.id}:{filt}:{page}",
            )
        ])

    if total_pages > 1:
        buttons.append([
            InlineKeyboardButton(
                text=f"◀️ Hal {page}" if page > 0 else "⏹️ Awal",
                callback_data=f"adm:prod_toggle_menu:{filt}:{page - 1}" if page > 0 else "noop",
            ),
            InlineKeyboardButton(text=f"📌 {page + 1} / {total_pages}", callback_data="noop"),
            InlineKeyboardButton(
                text=f"Hal {page + 2} ▶️" if end < len(items) else "⏹️ Akhir",
                callback_data=f"adm:prod_toggle_menu:{filt}:{page + 1}" if end < len(items) else "noop",
            ),
        ])

    buttons.append([
        InlineKeyboardButton(text="🔢 Atur Urutan (/urutan)", callback_data="adm:reorder_menu:0"),
        InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_sync_interval_keyboard(current_seconds: int = 300, per_page: int = 5) -> InlineKeyboardMarkup:
    """Keyboard for selecting auto-sync interval (5m, 10m, 15m, 30m, 1h, 2h) and Channel stock list size (5/10)."""
    def mark(sec: int, label: str) -> str:
        return f"✅ {label}" if current_seconds == sec else label

    pp = 10 if int(per_page or 5) >= 10 else 5

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=mark(300, "⚡ 5 Menit (Default)"), callback_data="adm:set_sync_interval:300"),
            InlineKeyboardButton(text=mark(600, "⏱️ 10 Menit"), callback_data="adm:set_sync_interval:600"),
        ],
        [
            InlineKeyboardButton(text=mark(900, "⏱️ 15 Menit"), callback_data="adm:set_sync_interval:900"),
            InlineKeyboardButton(text=mark(1800, "⏱️ 30 Menit"), callback_data="adm:set_sync_interval:1800"),
        ],
        [
            InlineKeyboardButton(text=mark(3600, "⏱️ 1 Jam (60m)"), callback_data="adm:set_sync_interval:3600"),
            InlineKeyboardButton(text=mark(7200, "⏱️ 2 Jam"), callback_data="adm:set_sync_interval:7200"),
        ],
        [
            InlineKeyboardButton(
                text="✅ 5️⃣ Notif Stok: 5 / Hal" if pp == 5 else "5️⃣ Notif Stok: 5 / Hal",
                callback_data="adm:set_stock_per_page:5",
            ),
            InlineKeyboardButton(
                text="✅ 🔟 Notif Stok: 10 / Hal" if pp == 10 else "🔟 Notif Stok: 10 / Hal",
                callback_data="adm:set_stock_per_page:10",
            ),
        ],
        [
            InlineKeyboardButton(text="🔄 Sync Multi-Supplier Sekarang", callback_data="adm:sync_now"),
        ],
        [
            InlineKeyboardButton(text="↩️ Menu Utama Admin", callback_data="adm:menu"),
        ],
    ])


def admin_product_detail_keyboard(product: Product, usd_rate: float = 18000.0) -> InlineKeyboardMarkup:
    """
    Interactive adjustment screen for a product.
    Allows adjusting prices, stock, setting custom description, and toggling active status on the fly.
    """
    from core.menu_icons import clean_button_text
    toggle_text = "⏸️ Sembunyikan dari Store" if product.enabled else "▶️ Aktifkan Kembali di Store"
    emoji_preview = clean_button_text(product.emoji) or "📦"

    rate = usd_rate if usd_rate > 1000 else 18000.0
    d1_idr = int(round(0.10 * rate))
    d2_idr = int(round(0.50 * rate))
    d1_str = f"Rp {d1_idr:,}".replace(",", ".")
    d2_str = f"Rp {d2_idr:,}".replace(",", ".")

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=f"➕ +{d1_str} (+$0.10)", callback_data=f"adj:price:{product.id}:0.10"),
            InlineKeyboardButton(text=f"➖ -{d1_str} (-$0.10)", callback_data=f"adj:price:{product.id}:-0.10"),
        ],
        [
            InlineKeyboardButton(text=f"➕ +{d2_str} (+$0.50)", callback_data=f"adj:price:{product.id}:0.50"),
            InlineKeyboardButton(text=f"➖ -{d2_str} (-$0.50)", callback_data=f"adj:price:{product.id}:-0.50"),
        ],
        [
            InlineKeyboardButton(text="💵 Ubah Harga Jual (IDR / USD)", callback_data=f"adj:price_prompt:{product.id}"),
            InlineKeyboardButton(text="💸 Ubah Modal (HPP)", callback_data=f"adj:cost_prompt:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="✏️ Ubah Nama Produk", callback_data=f"adj:name_prompt:{product.id}"),
            InlineKeyboardButton(text=f"🎭 Ubah Emoji ({emoji_preview})", callback_data=f"adj:emoji_prompt:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="📦 Stok +10", callback_data=f"adj:stock:{product.id}:10"),
            InlineKeyboardButton(text="📦 Stok -10", callback_data=f"adj:stock:{product.id}:-10"),
        ],
        [
            InlineKeyboardButton(text="🔹 Ubah Fitur (Kotak Atas)", callback_data=f"adj:feat_prompt:{product.id}"),
            InlineKeyboardButton(text="📝 Ubah Spesifikasi (Kotak Bawah)", callback_data=f"adj:desc_prompt:{product.id}"),
        ],
        [
            InlineKeyboardButton(text=toggle_text, callback_data=f"adj:toggle:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="📋 Duplikat Fitur Atas ke Semua", callback_data=f"adj:copy_feats:{product.id}"),
            InlineKeyboardButton(text="📄 Terapkan Spesifikasi Default", callback_data=f"adj:apply_default_desc:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="🤖 Auto-Generate Deskripsi (Produk Sejenis)", callback_data=f"adj:desc_autogen:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="🔄 Reset Spesifikasi Supplier", callback_data=f"adj:reset_desc:{product.id}"),
            InlineKeyboardButton(text="🔄 Reset Harga Modal", callback_data=f"adj:reset:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="🔄 Reset Nama Asli Supplier", callback_data=f"adj:reset_name:{product.id}"),
        ],
        [
            InlineKeyboardButton(text="↩️ Kembali ke Daftar Produk", callback_data="adm:products_screen"),
            InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu"),
        ],
    ])


def admin_edit_desc_keyboard(product_id: int) -> InlineKeyboardMarkup:
    """Keyboard for product specification (bottom box) editing screen."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🤖 Auto-Generate dari Produk Sejenis", callback_data=f"adj:desc_autogen:{product_id}")],
        [InlineKeyboardButton(text="🔄 Reset ke Spesifikasi Asli Supplier", callback_data=f"adj:reset_desc:{product_id}")],
        [InlineKeyboardButton(text="↩️ Kembali ke Pengaturan Produk", callback_data=f"adm_prod:view:{product_id}")],
        [InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu")],
    ])


def admin_edit_feat_keyboard(product_id: int) -> InlineKeyboardMarkup:
    """Keyboard for product features (top box) editing screen."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Kembali ke Pengaturan Produk", callback_data=f"adm_prod:view:{product_id}")],
        [InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu")],
    ])


def admin_menu_icons_keyboard(icons: dict = None) -> InlineKeyboardMarkup:
    """Keyboard for selecting which menu/navigation icon to edit."""
    icons = icons or {}
    from core.menu_icons import clean_button_text, DEFAULT_ICONS
    
    def _lbl(key, name):
        val = icons.get(key, DEFAULT_ICONS.get(key, ""))
        c = clean_button_text(val) or "⭐"
        return f"{c} {name}"

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=_lbl("icon_menu_store", "Menu Toko"), callback_data="adm:set_icon:icon_menu_store"),
            InlineKeyboardButton(text=_lbl("icon_menu_orders", "Riwayat Order"), callback_data="adm:set_icon:icon_menu_orders"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_menu_balance", "Saldo Akun"), callback_data="adm:set_icon:icon_menu_balance"),
            InlineKeyboardButton(text=_lbl("icon_menu_notifications", "Notifikasi"), callback_data="adm:set_icon:icon_menu_notifications"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_menu_lang", "Bahasa"), callback_data="adm:set_icon:icon_menu_lang"),
            InlineKeyboardButton(text=_lbl("icon_menu_support", "Bantuan CS"), callback_data="adm:set_icon:icon_menu_support"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_menu_api", "Reseller API"), callback_data="adm:set_icon:icon_menu_api"),
            InlineKeyboardButton(text=_lbl("icon_menu_home", "Tombol Home"), callback_data="adm:set_icon:icon_menu_home"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_menu_back", "Kembali"), callback_data="adm:set_icon:icon_menu_back"),
            InlineKeyboardButton(text=_lbl("icon_menu_refresh", "Refresh"), callback_data="adm:set_icon:icon_menu_refresh"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_cat_all", "Kategori Semua"), callback_data="adm:set_icon:icon_cat_all"),
            InlineKeyboardButton(text=_lbl("icon_cat_ai", "Kategori AI"), callback_data="adm:set_icon:icon_cat_ai"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_cat_stream", "Streaming"), callback_data="adm:set_icon:icon_cat_stream"),
            InlineKeyboardButton(text=_lbl("icon_cat_vpn", "VPN & Proxy"), callback_data="adm:set_icon:icon_cat_vpn"),
        ],
        [
            InlineKeyboardButton(text=_lbl("icon_cat_prod", "Produktivitas"), callback_data="adm:set_icon:icon_cat_prod"),
        ],
        [
            InlineKeyboardButton(text="🔄 Reset Semua Ikon ke Default", callback_data="adm:reset_all_icons"),
        ],
        [
            InlineKeyboardButton(text="↩️ Menu Kustomisasi", callback_data="adm:customization_menu"),
            InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu"),
        ]
    ])


def admin_default_desc_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for managing the default product description template."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✏️ Ubah Template Acuan", callback_data="adm:edit_default_desc_prompt"),
        ],
        [
            InlineKeyboardButton(text="🔄 Restore SEMUA ke Deskripsi Supplier", callback_data="adm:restore_all_supplier_desc"),
        ],
        [
            InlineKeyboardButton(text="🔄 Reset Template ke Standar", callback_data="adm:reset_default_desc"),
        ],
        [
            InlineKeyboardButton(text="↩️ Menu Kustomisasi", callback_data="adm:customization_menu"),
            InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu"),
        ]
    ])


def admin_payment_settings_keyboard(settings: dict) -> InlineKeyboardMarkup:
    """Settings keyboard for managing payment methods."""
    qris_on = settings.get("payment_qris_active", "1") == "1"
    dana_on = settings.get("payment_dana_active", "1") == "1"
    bank_on = settings.get("payment_bank_active", "1") == "1"
    rate = settings.get("payment_usd_to_idr", "16200")

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text=f"{'🟢' if qris_on else '🔴'} QRIS: {'Aktif' if qris_on else 'Nonaktif'}",
                callback_data="set_pay:toggle:payment_qris_active"
            ),
            InlineKeyboardButton(
                text="✏️ Ubah QRIS",
                callback_data="set_pay:prompt:payment_qris_content"
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"{'🟢' if dana_on else '🔴'} DANA: {'Aktif' if dana_on else 'Nonaktif'}",
                callback_data="set_pay:toggle:payment_dana_active"
            ),
            InlineKeyboardButton(
                text="✏️ Ubah No DANA",
                callback_data="set_pay:prompt:payment_dana_number"
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"{'🟢' if bank_on else '🔴'} Bank: {'Aktif' if bank_on else 'Nonaktif'}",
                callback_data="set_pay:toggle:payment_bank_active"
            ),
            InlineKeyboardButton(
                text=f"✏️ Ubah {settings.get('payment_bank_name', 'Bank')}",
                callback_data="set_pay:prompt:payment_bank_account"
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"💱 Kurs: Rp {rate}/USD",
                callback_data="set_pay:prompt:payment_usd_to_idr"
            ),
            InlineKeyboardButton(
                text="📢 Channel Store",
                callback_data="set_pay:prompt:payment_store_channel"
            ),
        ],
        [
            InlineKeyboardButton(text="🏠 Menu Utama", callback_data="adm:menu"),
        ],
    ])


def admin_balance_screen_keyboard(suppliers: list[Supplier]) -> InlineKeyboardMarkup:
    """
    Supplier balance overview keyboard showing real balances and real top-up guides.
    """
    buttons = []
    for s in suppliers:
        status_dot = "🟢" if s.deposit_balance > s.min_balance_alert else ("🟡" if s.deposit_balance > 0 else "🔴")
        text = f"{status_dot} {s.name} (${s.deposit_balance:.2f})"
        buttons.append([
            InlineKeyboardButton(text=text, callback_data=f"sup:view:{s.id}"),
            InlineKeyboardButton(text="💳 Cara Top Up Real", callback_data=f"adm_ord:guide:{s.id}"),
        ])

    buttons.append([
        InlineKeyboardButton(text="🔄 Cek Saldo Real Upstream", callback_data="adm:balance_screen"),
        InlineKeyboardButton(text="✏️ Catat Modal Real", callback_data="adm:set_manual_prompt"),
    ])
    buttons.append([
        InlineKeyboardButton(text="↩️ Menu Utama", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def supplier_list_keyboard(suppliers: list[Supplier]) -> InlineKeyboardMarkup:
    """List of all registered suppliers with action buttons."""
    buttons = []
    for s in suppliers:
        status_icon = "🟢" if s.enabled and not s.needs_deposit else ("🟡" if s.needs_deposit else "⚪")
        buttons.append([
            InlineKeyboardButton(
                text=f"{status_icon} {s.name} ({s.bot_username}) • ${s.deposit_balance:.2f}",
                callback_data=f"sup:view:{s.id}",
            )
        ])

    buttons.append([
        InlineKeyboardButton(text="➕ Tambah Supplier Baru", callback_data="sup:add_prompt"),
    ])
    buttons.append([
        InlineKeyboardButton(text="🔄 Refresh", callback_data="sup:list"),
        InlineKeyboardButton(text="🔙 Menu Utama", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def supplier_detail_keyboard(supplier: Supplier) -> InlineKeyboardMarkup:
    """Detail actions for a specific supplier."""
    toggle_text = "⏸️ Nonaktifkan" if supplier.enabled else "▶️ Aktifkan"
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="➕ Tambah Produk", callback_data=f"sup:add_prod:{supplier.id}"),
            InlineKeyboardButton(text="💰 Ubah Saldo", callback_data=f"sup:set_balance:{supplier.id}"),
        ],
        [
            InlineKeyboardButton(text="📦 Lihat Produk", callback_data=f"sup:prods:{supplier.id}"),
            InlineKeyboardButton(text=toggle_text, callback_data=f"sup:toggle:{supplier.id}"),
        ],
        [
            InlineKeyboardButton(text="🗑️ Hapus Supplier", callback_data=f"sup:delete_confirm:{supplier.id}"),
            InlineKeyboardButton(text="🔙 Kembali", callback_data="sup:list"),
        ],
    ])


def supplier_delete_confirm_keyboard(supplier_id: str) -> InlineKeyboardMarkup:
    """Confirm supplier deletion."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⚠️ Ya, Hapus Supplier", callback_data=f"sup:delete_do:{supplier_id}"),
            InlineKeyboardButton(text="❌ Batal", callback_data=f"sup:view:{supplier_id}"),
        ],
    ])


def back_to_admin_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Kembali ke Menu Utama", callback_data="adm:menu")],
    ])
