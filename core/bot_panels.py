"""
Bot Panels & Sub-Menu Management Module.
Provides centralized customization for all Telegram Store Bot sub-menu panels,
including menu icons, button labels, and rich Telegram HTML panel descriptions.
"""
import re
import html
import logging
from typing import Optional, Dict, Any

from core.menu_icons import safe_telegram_html, clean_button_text, get_button_icon, DEFAULT_ICONS
from bots.common.i18n import STRINGS

logger = logging.getLogger("dropship.bot_panels")

PANEL_DEFINITIONS = {
    "main": {
        "key": "main",
        "name": "Menu Utama & Sambutan (/start)",
        "badge": "🏠 Start",
        "icon_key": "icon_menu_home",
        "default_icon": "🏠",
        "btn_key": "btn_main_menu",
        "default_btn": "Menu Utama",
        "desc_key": "bot_welcome_text",
        "default_desc": STRINGS.get("id", {}).get("welcome", ""),
        "variables": ["{name}", "{username}"],
    },
    "store": {
        "key": "store",
        "name": "Katalog Produk & Toko",
        "badge": "🛍️ Katalog",
        "icon_key": "icon_menu_store",
        "default_icon": "🛍️",
        "btn_key": "btn_menu_store",
        "default_btn": "Katalog Produk",
        "desc_key": "panel_desc_store",
        "default_desc": (
            "🛒 <b>PILIH PRODUK DIGITAL UNTUK MEMBELI:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote>• ⚡ <b>Auto-Order 24 Jam Nonstop</b>\n"
            "• 💎 <b>Full Garansi & Aktivasi</b> sesuai ketentuan masing-masing produk.\n"
            "• 👀 <b>Pantau terus stok kami</b> agar tidak kehabisan stok!\n"
            "• 📖 <b>Harap perhatikan & baca</b> deskripsi ketentuan dan panduan produk.</blockquote>\n\n"
            "Silakan pilih kategori di atas atau klik produk di bawah untuk melihat rincian & diskon grosir:"
        ),
        "variables": [],
    },
    "orders": {
        "key": "orders",
        "name": "Pesanan Saya (Riwayat Order)",
        "badge": "🧾 Orders",
        "icon_key": "icon_menu_orders",
        "default_icon": "🧾",
        "btn_key": "btn_menu_orders",
        "default_btn": "Pesanan Saya",
        "desc_key": "panel_desc_orders",
        "default_desc": (
            "📁 <b>RIWAYAT PESANAN SAYA</b> • <b>{count} Pesanan</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<i>Klik nomor pesanan di bawah ini untuk melihat detail data akun, kredensial lisensi, atau melakukan pembayaran ulang:</i>"
        ),
        "variables": ["{count}"],
    },
    "balance": {
        "key": "balance",
        "name": "Dompet & Saldo Akun",
        "badge": "💳 Saldo",
        "icon_key": "icon_menu_balance",
        "default_icon": "💳",
        "btn_key": "btn_menu_balance",
        "default_btn": "Saldo",
        "desc_key": "panel_desc_balance",
        "default_desc": (
            "💳 <b>DOMPET & SALDO HEYALK STORE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🆔 <b>ID Pelanggan:</b> <code>{user_id}</code>\n"
            "👤 <b>Nama:</b> {name}\n"
            "💰 <b>Saldo Aktif:</b> <b>{balance}</b>\n"
            "📦 <b>Total Transaksi:</b> {total_orders} pesanan selesai\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<blockquote>💡 <b>Keuntungan Menggunakan Saldo:</b>\n"
            "• Pembelian langsung 1-klik tanpa perlu transfer manual\n"
            "• Pengiriman akun & lisensi instan dalam 1 detik\n"
            "• Bebas biaya admin transfer bank</blockquote>\n\n"
            "Untuk mengisi saldo akun via QRIS, DANA, atau Bank, silakan pilih tombol di bawah:"
        ),
        "variables": ["{user_id}", "{name}", "{balance}", "{total_orders}", "{admin_username}"],
    },
    "notifications": {
        "key": "notifications",
        "name": "Pusat Notifikasi & Channel",
        "badge": "🔔 Notifikasi",
        "icon_key": "icon_menu_notifications",
        "default_icon": "🔔",
        "btn_key": "btn_menu_notifications",
        "default_btn": "Notifikasi",
        "desc_key": "panel_desc_notifications",
        "default_desc": (
            "🔔 <b>PUSAT NOTIFIKASI HEYALK STORE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Status Notifikasi: 🟢 <b>Aktif & Berjalan</b>\n\n"
            "<blockquote>Anda akan otomatis menerima pembaruan instan Telegram untuk:\n"
            "• ⚡ Pengiriman akun & lisensi produk segera setelah order\n"
            "• ✅ Konfirmasi verifikasi pembayaran QRIS / Bank\n"
            "• 📢 Update stok restock produk favorit & diskon grosir</blockquote>\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Untuk mendapatkan info promo kilat dan diskon khusus, gabung di channel resmi kami:"
        ),
        "variables": [],
    },
    "support": {
        "key": "support",
        "name": "Bantuan Admin & CS",
        "badge": "💬 Support",
        "icon_key": "icon_menu_support",
        "default_icon": "💬",
        "btn_key": "btn_menu_support",
        "default_btn": "Bantuan Admin",
        "desc_key": "panel_desc_support",
        "default_desc": (
            "👥 <b>LAYANAN BANTUAN & CUSTOMER SUPPORT</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Butuh bantuan pesanan, panduan login akun, atau konfirmasi pembayaran manual?\n\n"
            "👤 <b>Admin Utama:</b> @{admin_username}\n"
            "📢 <b>Channel Info Stok & Promo:</b> @heyalk_store\n"
            "🕒 <b>Jam Operasional:</b> 24 Jam Non-Stop\n\n"
            "<blockquote>⚡ <i>Tim kami siap melayani dan memberikan garansi penuh untuk setiap produk digital Anda!</i></blockquote>"
        ),
        "variables": ["{admin_username}"],
    },
    "reseller_api": {
        "key": "reseller_api",
        "name": "Reseller API (Kemitraan)",
        "badge": "⚡ Reseller",
        "icon_key": "icon_menu_api",
        "default_icon": "⚡",
        "btn_key": "btn_menu_api",
        "default_btn": "Reseller API",
        "desc_key": "panel_desc_reseller_api",
        "default_desc": (
            "⚙️ <b>RESELLER API — HEYALK STORE</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🚧 <b>STATUS: COMING SOON / SEGERA HADIR</b> ⚡\n\n"
            "<blockquote>✨ <b>Fitur Integrasi API Reseller Sedang Disiapkan!</b>\n"
            "Nantikan akses REST API otomatisasi berkecepatan tinggi untuk:\n"
            "• 🤖 <b>Auto-Order Bot & Instant Checkout</b>\n"
            "• 🔄 <b>Sinkronisasi Stok Multi-Supplier Real-Time</b>\n"
            "• 💳 <b>Dedicated API-Key & Saldo Terintegrasi</b>\n"
            "• 📚 <b>Dokumentasi REST API & Webhook Lengkap</b></blockquote>\n\n"
            "🕒 <i>Fitur ini sedang dalam tahap finalisasi pengembangan dan akan segera dibuka untuk seluruh mitra reseller Heyalk Store.</i>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>Tertarik menjadi mitra awal atau ingin info rilis lebih cepat? Hubungi admin kami di bawah.</i>"
        ),
        "variables": ["{admin_username}"],
    },
    "lang": {
        "key": "lang",
        "name": "Pilihan Bahasa (Language)",
        "badge": "🌐 Bahasa",
        "icon_key": "icon_menu_lang",
        "default_icon": "🌐",
        "btn_key": "btn_menu_lang",
        "default_btn": "Bahasa / Lang",
        "desc_key": "panel_desc_lang",
        "default_desc": (
            "🌐 <b>PILIH BAHASA / SELECT LANGUAGE</b>\n\n"
            "Silakan pilih bahasa antarmuka bot store yang ingin Anda gunakan:\n"
            "<i>Please select your preferred store interface language:</i>"
        ),
        "variables": [],
    },
}

# Runtime caches
_PANELS_CACHE: Dict[str, Dict[str, str]] = {}
_CACHE_READY: bool = False


async def load_bot_panels(db) -> Dict[str, Dict[str, str]]:
    """
    Load all customized icons, button labels, and descriptions for every panel from DB.
    """
    global _PANELS_CACHE, _CACHE_READY
    panels_data = {}

    for pkey, pdef in PANEL_DEFINITIONS.items():
        icon_val = pdef["default_icon"]
        btn_val = pdef["default_btn"]
        desc_val = pdef["default_desc"]

        if db:
            try:
                raw_icon = await db.get_setting(pdef["icon_key"], "")
                if raw_icon and raw_icon.strip():
                    icon_val = raw_icon.strip()

                raw_btn = await db.get_setting(pdef["btn_key"], "")
                if raw_btn and raw_btn.strip():
                    btn_val = raw_btn.strip()

                raw_desc = await db.get_setting(pdef["desc_key"], "")
                if raw_desc and raw_desc.strip():
                    desc_val = raw_desc.strip()
            except Exception as e:
                logger.warning(f"Error loading panel {pkey} from DB: {e}")

        panels_data[pkey] = {
            "key": pkey,
            "name": pdef["name"],
            "badge": pdef["badge"],
            "icon": icon_val,
            "clean_icon": clean_button_text(icon_val) or pdef["default_icon"],
            "btn_text": btn_val,
            "description": desc_val,
            "default_icon": pdef["default_icon"],
            "default_btn": pdef["default_btn"],
            "default_desc": pdef["default_desc"],
            "variables": pdef["variables"],
        }

    _PANELS_CACHE = panels_data
    _CACHE_READY = True
    return _PANELS_CACHE


def invalidate_panels_cache():
    """Clear memory cache so next read refreshes from DB."""
    global _CACHE_READY, _PANELS_CACHE
    _CACHE_READY = False
    _PANELS_CACHE.clear()


def get_all_panels_sync() -> Dict[str, Dict[str, str]]:
    """Return cached panel configs or factory defaults if cache not initialized."""
    if _CACHE_READY and _PANELS_CACHE:
        return _PANELS_CACHE

    res = {}
    for pkey, pdef in PANEL_DEFINITIONS.items():
        res[pkey] = {
            "key": pkey,
            "name": pdef["name"],
            "badge": pdef["badge"],
            "icon": pdef["default_icon"],
            "clean_icon": pdef["default_icon"],
            "btn_text": pdef["default_btn"],
            "description": pdef["default_desc"],
            "default_icon": pdef["default_icon"],
            "default_btn": pdef["default_btn"],
            "default_desc": pdef["default_desc"],
            "variables": pdef["variables"],
        }
    return res


def get_panel_btn_text(panel_key: str, lang: str = "en") -> str:
    """Get clean button text for inline keyboards."""
    if lang == "en":
        en_map = {
            "main": "Main Menu",
            "store": "Product Catalog",
            "orders": "My Orders",
            "balance": "Balance",
            "notifications": "Notifications",
            "support": "Customer Support",
            "reseller_api": "Reseller API",
            "lang": "Language",
        }
        return en_map.get(panel_key, PANEL_DEFINITIONS.get(panel_key, {}).get("default_btn", ""))

    panels = get_all_panels_sync()
    pdata = panels.get(panel_key)
    if pdata and pdata.get("btn_text"):
        return pdata["btn_text"]
    return PANEL_DEFINITIONS.get(panel_key, {}).get("default_btn", "")


def get_panel_icon(panel_key: str, for_button: bool = True) -> str:
    """Get panel icon (plain text for buttons, or HTML <tg-emoji> for messages)."""
    panels = get_all_panels_sync()
    pdata = panels.get(panel_key)
    raw = pdata.get("icon") if pdata else PANEL_DEFINITIONS.get(panel_key, {}).get("default_icon", "")
    if for_button:
        return clean_button_text(raw) or PANEL_DEFINITIONS.get(panel_key, {}).get("default_icon", "")
    return safe_telegram_html(raw) or PANEL_DEFINITIONS.get(panel_key, {}).get("default_icon", "")


def get_panel_desc(panel_key: str, lang: str = "en", **kwargs) -> str:
    """
    Get formatted description for a panel, safely interpolating kwargs and escaping HTML.
    Supports <tg-emoji>, <b>, <i>, <code>, <blockquote>.
    """
    defaults = {
        "name": "Customer" if lang == "en" else "Sobat",
        "username": "@user",
        "user_id": "",
        "balance": "Rp 0",
        "total_orders": "0",
        "count": "0",
        "admin_username": "heyalkaaaa",
    }
    for k, v in kwargs.items():
        if v is not None and str(v).strip():
            defaults[k] = str(v)

    if lang == "en":
        # Candidate lookup keys in STRINGS["en"]
        key_candidates = [panel_key, f"{panel_key}_info"]
        if panel_key == "main":
            key_candidates = ["welcome", "main", "main_info"]
        elif panel_key == "store":
            key_candidates = ["store", "store_info", "store_header"]
        elif panel_key == "orders":
            key_candidates = ["orders", "orders_info", "order_history_title"]

        for cand in key_candidates:
            en_desc = STRINGS.get("en", {}).get(cand)
            if en_desc:
                formatted = en_desc
                for k, v in defaults.items():
                    formatted = formatted.replace(f"{{{k}}}", v)
                try:
                    formatted = formatted.format(**defaults)
                except Exception:
                    pass
                return safe_telegram_html(formatted)

    panels = get_all_panels_sync()
    pdata = panels.get(panel_key)
    template = pdata.get("description") if pdata else PANEL_DEFINITIONS.get(panel_key, {}).get("default_desc", "")
    if not template or not template.strip():
        template = PANEL_DEFINITIONS.get(panel_key, {}).get("default_desc", "")

    formatted = template
    for k, v in defaults.items():
        formatted = formatted.replace(f"{{{k}}}", v)

    if lang == "en":
        from bots.common.translator import translate_to_en
        formatted = translate_to_en(formatted)

    return safe_telegram_html(formatted)


async def save_bot_panel(db, panel_key: str, icon: str, btn_text: str, description: str) -> bool:
    """Save configuration for a specific panel into DB."""
    pdef = PANEL_DEFINITIONS.get(panel_key)
    if not pdef or not db:
        return False

    if icon is not None:
        await db.set_setting(pdef["icon_key"], icon.strip())
    if btn_text is not None:
        await db.set_setting(pdef["btn_key"], btn_text.strip())
    if description is not None:
        await db.set_setting(pdef["desc_key"], description.strip())

    invalidate_panels_cache()
    await load_bot_panels(db)
    try:
        from core.menu_icons import invalidate_icons_cache, load_menu_icons
        invalidate_icons_cache()
        await load_menu_icons(db)
    except Exception as e:
        logger.warning(f"Error syncing menu_icons on save_bot_panel: {e}")
    return True


async def reset_bot_panel(db, panel_key: str) -> bool:
    """Reset a specific panel (or all if panel_key == 'all') to default."""
    if not db:
        return False

    targets = [panel_key] if panel_key in PANEL_DEFINITIONS else (list(PANEL_DEFINITIONS.keys()) if panel_key == "all" else [])
    for k in targets:
        pdef = PANEL_DEFINITIONS[k]
        await db.set_setting(pdef["icon_key"], "")
        await db.set_setting(pdef["btn_key"], "")
        await db.set_setting(pdef["desc_key"], "")

    invalidate_panels_cache()
    await load_bot_panels(db)
    try:
        from core.menu_icons import invalidate_icons_cache, load_menu_icons
        invalidate_icons_cache()
        await load_menu_icons(db)
    except Exception as e:
        logger.warning(f"Error syncing menu_icons on reset_bot_panel: {e}")
    return True
