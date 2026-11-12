"""
Text formatters and message builders for Telegram bot messages.
Provides consistent styling and layout matching DigitalCore screenshots.
"""
from datetime import datetime
import html
import re
import unicodedata
from typing import Optional, Union, Any
from core.models import Product, Order, OrderStatus, Supplier
from bots.common.i18n import t
from bots.common.translator import (
    translate_to_en,
    translate_text,
    translate_duration,
    translate_product_name,
    translate_feature_line,
    translate_description_line,
    translate_description,
    translate_category,
)
from core.menu_icons import safe_telegram_html, clean_button_text, format_tg_emoji
from config.settings import get_wib_now


def format_welcome_message(lang: str = "en", name: str = "", username: str = "") -> str:
    """Welcome message supporting rich Telegram HTML panel customization and user variables."""
    from core.bot_panels import get_panel_desc
    return get_panel_desc("main", lang=lang, name=name, username=username)


def is_preorder_product(product: Product) -> bool:
    """Return True if product uses manual Pre-Order (PO) fulfillment rather than instant automated dispatch."""
    if not product:
        return False
    sup = (getattr(product, "supplier_id", "") or "").lower()
    name_l = (getattr(product, "name", "") or "").lower()
    desc_l = (getattr(product, "description", "") or "").lower()
    return (
        sup in ("manual", "custom", "self")
        or bool(re.search(r"\bpo\b", name_l))
        or desc_l.startswith("po ")
        or "pre-order" in desc_l
        or "pre order" in desc_l
    )


def calc_quantity_pricing(product: Product, quantity: int, usd_rate: float = 16300.0) -> dict:
    """
    Calculate discounted tiered pricing for any quantity.
    Pre-Order / manual tight-margin items skip default bulk discounts so profit margin stays intact.
    Returns unit and total prices in USD and rounded IDR (thousands).
    """
    import math
    qty = max(1, quantity)
    unit_our_usd = product.our_price
    unit_supp_usd = product.supplier_price
    discount_pct = 0

    applied_tier = None
    if product.wholesale_tiers and isinstance(product.wholesale_tiers, list):
        for tier in product.wholesale_tiers:
            min_q = tier.get("minQty", 1)
            if qty >= min_q:
                if applied_tier is None or min_q > applied_tier.get("minQty", 1):
                    applied_tier = tier

    if applied_tier and applied_tier.get("minQty", 1) > 1:
        base_supp = max(0.01, product.supplier_price)
        raw_tier_p = float(applied_tier.get("price", product.supplier_price))
        ratio = min(1.0, raw_tier_p / base_supp)
        unit_our_usd = round(product.our_price * ratio, 2)
        unit_supp_usd = round(raw_tier_p, 2)
        discount_pct = int(round((1.0 - ratio) * 100))
    else:
        # Keep unit price fixed for manual / Pre-Order items without explicit wholesale tiers
        if is_preorder_product(product):
            ratio = 1.0
            discount_pct = 0
        elif qty >= 25:
            ratio = 0.88  # 12% discount
            discount_pct = 12
        elif qty >= 10:
            ratio = 0.92  # 8% discount
            discount_pct = 8
        elif qty >= 5:
            ratio = 0.95  # 5% discount
            discount_pct = 5
        else:
            ratio = 1.0
            discount_pct = 0

        unit_our_usd = round(product.our_price * ratio, 2)
        unit_supp_usd = round(product.supplier_price, 2)

    total_our_usd = round(unit_our_usd * qty, 2)
    total_supp_usd = round(unit_supp_usd * qty, 2)
    profit_usd = round(total_our_usd - total_supp_usd, 2)

    unit_idr = int(math.ceil(unit_our_usd * usd_rate / 1000.0) * 1000)
    if is_preorder_product(product) and discount_pct == 0:
        # Keep exact multiple of single-unit IDR price (e.g. 5x Rp75.000 = Rp375.000)
        total_idr = unit_idr * qty
    else:
        total_idr = int(math.ceil(total_our_usd * usd_rate / 1000.0) * 1000)

    return {
        "quantity": qty,
        "unit_our_price_usd": unit_our_usd,
        "unit_supp_price_usd": unit_supp_usd,
        "total_our_price_usd": total_our_usd,
        "total_supp_price_usd": total_supp_usd,
        "unit_idr": unit_idr,
        "total_idr": total_idr,
        "discount_percent": discount_pct,
        "profit_usd": profit_usd,
    }


def fit_product_title(name: str, duration: str = "", max_chars: int = 34, is_custom: bool = False) -> str:
    """
    Intelligently compact product title so it fits cleanly on mobile screens without '...' truncation.
    Preserves exact brand and edition names (never alters 'Business' into 'Biz' or mangles product titles).
    """
    clean = name.strip()
    clean = " ".join(clean.split())

    if not is_custom:
        # Standardize duration/units abbreviations only
        replacements = [
            ("Months", "M"), ("months", "M"), ("Month", "M"), ("month", "M"),
            ("Years", "Y"), ("years", "Y"), ("Year", "Y"), ("year", "Y"),
            ("credits", "cr"), ("Credits", "cr"),
        ]
        for old, new in replacements:
            clean = clean.replace(old, new)
    else:
        # For custom names, abbreviate long duration words if user included them in name
        for old, new in [("Months", "M"), ("months", "M"), ("Years", "Y"), ("years", "Y")]:
            clean = clean.replace(old, new)

    clean = " ".join(clean.split())

    if duration:
        d_clean = duration.strip()
        for old, new in [("Months", "M"), ("months", "M"), ("Month", "M"), ("month", "M"), ("Years", "Y"), ("years", "Y")]:
            d_clean = d_clean.replace(old, new)
        d_clean = " ".join(d_clean.split())
        # If duration not already mentioned in name, append it
        if d_clean.lower() not in clean.lower():
            clean = f"{clean} ({d_clean})"

    if len(clean) > max_chars:
        clean = clean[:max_chars - 1].rstrip() + "…"
    return clean


def format_product_button(product: Product, lang: str = "en", usd_rate: float = 16300.0) -> str:
    """
    Format product row button with clean, compact layout fitting mobile screens perfectly:
    [ ▶️ YouTube Premium 3M • 46rb [127] ]
    [ 💖 Lovable Pro 12M+300cr • 130rb [44] ]
    [ ❌ Canva Pro 2Y • 26rb [Habis] ]
    """
    import math
    price_val = product.our_price if product.our_price > 0 else (product.price_from if product.price_from > 0 else product.supplier_price * 1.5)
    price_idr = int(math.ceil(price_val * usd_rate / 1000.0) * 1000) if price_val > 0 else 0

    if price_idr >= 1000:
        price_tag = f"{int(round(price_idr / 1000))}rb"
    else:
        price_tag = f"{price_idr}"

    is_custom = getattr(product, "is_custom_name", False)
    raw_name = translate_product_name(product.name, lang=lang) if lang == "en" else product.name
    raw_dur = translate_duration(product.duration or "", lang=lang) if lang == "en" else (product.duration or "")
    title = fit_product_title(raw_name, raw_dur, max_chars=34, is_custom=is_custom)

    if product.stock <= 0:
        sold_out_txt = "Habis" if lang == "id" else "Sold Out"
        return f"❌ {title} • {price_tag} [{sold_out_txt}]"

    emoji = clean_button_text(product.emoji or "📦")
    return f"{emoji} {title} • {price_tag} [{product.stock}]"


def format_product_detail(product: Product, lang: str = "en", usd_rate: float = 16300.0) -> str:
    """
    Format product card matching authentic Telegram Supplier DS aesthetics:
    Uses native HTML blockquotes with vertical column borders, prominent IDR pricing,
    wholesale quantity tiers, and rich animated Telegram icons.
    """
    import math

    display_dur = translate_duration(product.duration, lang=lang) if (lang == "en" and product.duration) else product.duration
    dur = f" • {html.escape(display_dur)}" if display_dur else ""

    display_name = translate_product_name(product.name, lang=lang) if lang == "en" else product.name
    raw_name = html.escape(display_name)
    emoji = format_tg_emoji(product.emoji or "📦", for_html=True)
    header = f"{emoji} <b>{raw_name}{dur}</b>"

    price_idr = int(math.ceil(product.our_price * usd_rate / 1000.0) * 1000) if product.our_price > 0 else 0
    idr_str = f"Rp {price_idr:,}".replace(",", ".")

    stock_val = (f"{product.stock} Unit" if lang == "id" else f"{product.stock} Units") if product.stock > 0 else ("0 (Habis)" if lang == "id" else "0 (Sold Out)")

    price_label = "💰 <b>Harga / Price:</b>" if lang == "id" else "💰 <b>Price:</b>"
    stock_label = "📦 <b>Ketersediaan:</b>" if lang == "id" else "📦 <b>Stock:</b>"

    lines = [
        header,
        "━━━━━━━━━━━━━━━━━━━━",
        f"{price_label} <b>{idr_str}</b> / item <code>(${product.our_price:.2f} USD)</code>",
        f"{stock_label} <b>{stock_val}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
    ]

    # Wholesale Pricing based on our selling price with ribuan bulat
    wholesale_label = "📊 <b>PILIHAN HARGA GROSIR (HEMAT BANYAK):</b>" if lang == "id" else "📊 <b>WHOLESALE VOLUME PRICING:</b>"
    wholesale_lines = []
    base_supp = max(0.01, product.supplier_price)

    unit_lbl = "unit" if lang == "id" else "units"
    if product.wholesale_tiers and isinstance(product.wholesale_tiers, list) and len(product.wholesale_tiers) > 0:
        for tier in product.wholesale_tiers:
            min_q = tier.get("minQty", 1)
            raw_tier_p = float(tier.get("price", product.supplier_price))
            if min_q == 1:
                tier_usd = product.our_price
            else:
                ratio = min(1.0, raw_tier_p / base_supp)
                tier_usd = round(product.our_price * ratio, 2)

            tier_idr = int(math.ceil(tier_usd * usd_rate / 1000.0) * 1000)
            tier_idr_str = f"Rp {tier_idr:,}".replace(",", ".")
            disc_pct = int(round((1.0 - (tier_usd / max(0.01, product.our_price))) * 100))
            disc_tag = (f" <i>(Hemat {disc_pct}%)</i>" if lang == "id" else f" <i>(Save {disc_pct}%)</i>") if disc_pct > 0 else ""
            wholesale_lines.append(f"• <b>{min_q}+ {unit_lbl}</b> ➜ <b>{tier_idr_str}</b> <code>(${tier_usd:.2f})</code>{disc_tag}")
    elif product.our_price > 0 and not is_preorder_product(product):
        discounts = [(5, 0.95, 5), (10, 0.92, 8), (25, 0.88, 12)]
        for min_q, ratio, disc_pct in discounts:
            tier_usd = round(product.our_price * ratio, 2)
            tier_idr = int(math.ceil(tier_usd * usd_rate / 1000.0) * 1000)
            tier_idr_str = f"Rp {tier_idr:,}".replace(",", ".")
            save_tag = f" <i>(Hemat {disc_pct}%)</i>" if lang == "id" else f" <i>(Save {disc_pct}%)</i>"
            wholesale_lines.append(f"• <b>{min_q}+ {unit_lbl}</b> ➜ <b>{tier_idr_str}</b> <code>(${tier_usd:.2f})</code>{save_tag}")

    # Column 1: Features Blockquote with Telegram native icons ala Supplier DS
    raw_feats = product.features or []
    if isinstance(raw_feats, str):
        import json
        try:
            raw_feats = json.loads(raw_feats)
        except Exception:
            raw_feats = [f.strip() for f in raw_feats.split("\n") if f.strip()]

    clean_features = []
    if raw_feats:
        for f in raw_feats:
            f_clean = str(f).strip()
            if not f_clean:
                continue
            if lang == "en":
                f_clean = translate_feature_line(f_clean, lang="en")
            clean_features.append(safe_telegram_html(f_clean))

    if not clean_features:
        if is_preorder_product(product):
            if lang == "en":
                clean_features = [
                    "⏳ <b>Pre-Order (PO 1–3 Days):</b> Processed manually by Admin after payment",
                    "🔐 <b>Private Account:</b> Dedicated private account credentials",
                    "⏱️ <b>Login Check Warranty:</b> 10-minute initial verification upon delivery",
                    "🛡️ <b>Trusted &amp; Reliable:</b> 24/7 dedicated customer support",
                ]
            else:
                clean_features = [
                    "⏳ <b>Pre-Order (PO 1–3 Hari):</b> Diproses manual oleh Admin setelah order masuk",
                    "🔐 <b>Akun Private:</b> Akun khusus pribadi (Email—Pass—2FA)",
                    "⏱️ <b>Garansi Cek Awal:</b> Garansi 10 menit saat produk terkirim",
                    "🛡️ <b>Amanah &amp; Terpercaya:</b> Layanan bantuan customer support 24/7",
                ]
        elif lang == "en":
            clean_features = [
                "💎 <b>100% Legal &amp; Private:</b> Official warranty during active period",
                "⚡ <b>Instant Delivery:</b> Automated credentials delivery within seconds",
                "🌐 <b>Global Access:</b> No VPN required &amp; multi-device supported",
                "🛡️ <b>Trusted &amp; Reliable:</b> 24/7 dedicated customer support",
            ]
        else:
            clean_features = [
                "💎 <b>100% Legal &amp; Private:</b> Bergaransi resmi selama masa aktif",
                "⚡ <b>Pengiriman Kilat:</b> Data akun langsung dikirim otomatis sub-detik",
                "🌐 <b>Akses Global Bebas IP:</b> Tanpa VPN &amp; support multi-device",
                "🛡️ <b>Amanah &amp; Terpercaya:</b> Layanan bantuan customer support 24/7",
            ]

    lines.append("<blockquote>" + "\n".join(clean_features) + "</blockquote>")
    lines.append("")

    # Column 2: Detailed description bullets
    raw_desc = (product.description or "").strip()
    if raw_desc:
        raw_desc = re.sub(
            r"\s*\bvia\s+(?:nexvora|blaze(?:\s+ott)?|prime(?:\s+digital(?:\s+ai)?)?|digitalcore)(?:\s+digital|\s+shop)?(?:\s+api)?\b",
            "",
            raw_desc,
            flags=re.IGNORECASE,
        ).strip()
        raw_desc = raw_desc.replace(" .", ".")

    # If raw_desc is empty or dummy symbol, try authentic supplier terms
    if not raw_desc or raw_desc in ("⚡", "⚡️") or len(re.sub(r"[^\w\d]", "", raw_desc)) < 2:
        if product.supplier_id == "digitalcore":
            from core.digitalcore_client import PRODUCT_METADATA
            meta = PRODUCT_METADATA.get(product.supplier_product_id)
            if meta and meta.get("terms"):
                raw_desc = "\n".join(meta["terms"])
        elif product.supplier_id == "prime_digital":
            raw_desc = f"{product.name} ({product.duration})".strip() if product.duration else product.name

    if raw_desc:
        desc_lines = [l.strip() for l in raw_desc.split("\n") if l.strip()]
        clean_desc = [
            l for l in desc_lines
            if "garansi selama masa aktif" not in l.lower()
            and "layanan support 24/7" not in l.lower()
            and len(re.sub(r"[^\w\d]", "", l)) >= 2
        ]
        if clean_desc:
            desc_bullets = []
            raw_symbols = ("•", "-", "*", "+", ">", "–", "—")

            for l in clean_desc:
                line_text = l.strip()
                if not line_text:
                    continue

                # Strip leading raw bullet symbols (- * • + >)
                cleaned = True
                while cleaned and line_text:
                    cleaned = False
                    for sym in raw_symbols:
                        if line_text.startswith(sym):
                            line_text = line_text[len(sym):].strip()
                            cleaned = True
                            break

                if not line_text:
                    continue

                if lang == "en":
                    line_text = translate_description_line(line_text, lang="en")

                # If line already starts with an animated tg-emoji or unicode emoji/symbol, preserve it
                has_emoji = False
                if line_text.startswith(("<tg-emoji", "[emoji:", "tg:")):
                    desc_bullets.append(safe_telegram_html(line_text))
                    has_emoji = True
                else:
                    first_char = line_text[0]
                    cat = unicodedata.category(first_char)
                    # Unicode symbols, emoji pictographs, or math/modifier symbols
                    if cat in ("So", "Sk", "Sm") or ord(first_char) > 0x2000:
                        desc_bullets.append(safe_telegram_html(line_text))
                        has_emoji = True

                if not has_emoji:
                    desc_bullets.append(f"• {safe_telegram_html(line_text)}")

            if desc_bullets:
                spec_title = "<b>📝 Spesifikasi &amp; Detail:</b>" if lang == "id" else "<b>📝 Specifications &amp; Details:</b>"
                lines.append(f"<blockquote expandable>{spec_title}\n" + "\n".join(desc_bullets) + "</blockquote>")
                lines.append("")

    if wholesale_lines:
        lines.append(wholesale_label)
        lines.append("<blockquote>" + "\n".join(wholesale_lines) + "</blockquote>")
        lines.append("")

    # Stock Note / Auto delivery or Pre-Order note
    if product.stock <= 0:
        notify_msg = "🔔 <b>Dapatkan notifikasi otomatis saat produk ini restock kembali.</b>" if lang == "id" else "🔔 <b>Get notified automatically when this product restocks.</b>"
        lines.append(notify_msg)
    elif is_preorder_product(product):
        po_msg = (
            "⏳ <i>Produk Sistem Pre-Order (PO 1–3 Hari): Pesanan diproses manual oleh Admin setelah pembayaran diverifikasi.</i>"
            if lang == "id" else
            "⏳ <i>Pre-Order Item (PO 1–3 Days): Order is manually processed and delivered by Admin after payment verification.</i>"
        )
        lines.append(po_msg)
    else:
        delivered_msg = "⚡ <i>Data akun dikirim otomatis ke Telegram Anda segera setelah pembayaran diverifikasi.</i>" if lang == "id" else "⚡ <i>Account details sent automatically to this chat right after payment verification.</i>"
        lines.append(delivered_msg)

    return "\n".join(lines)


def format_payment_selection_message(order: Order, product: Product, usd_rate: float = 16200.0, lang: str = "en") -> str:
    """Message prompting customer to select payment method."""
    import math
    import re
    is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
    order_id_code = f"TOPUP-{order.id:06d}" if is_topup else f"ORD-{order.id:06d}"

    if is_topup and order.notes:
        m = re.search(r"topup_idr:(\d+)", order.notes)
        price_idr = int(m.group(1)) if m else int(math.ceil(order.our_price * usd_rate / 1000.0) * 1000)
    else:
        price_idr = int(math.ceil(order.our_price * usd_rate / 1000.0) * 1000)

    idr_str = f"Rp {price_idr:,}".replace(",", ".")

    if is_topup:
        prod_name = "Heyalk Store Wallet Top-Up" if lang == "en" else "Top-Up Saldo Dompet Heyalk"
        footer_note = "⚡ <i>Wallet balance will automatically be updated right after payment verification.</i>" if lang == "en" else "⚡ <i>Saldo dompet akan otomatis bertambah segera setelah pembayaran diverifikasi.</i>"
    else:
        raw_prod_name = product.display_name() if product else f"Produk #{order.product_id}"
        prod_name = translate_product_name(raw_prod_name, lang=lang) if lang == "en" else raw_prod_name
        prod_name = html.escape(prod_name)
        footer_note = "⚡ <i>Account details sent automatically within seconds after payment verification.</i>" if lang == "en" else "⚡ <i>Data akun dikirim otomatis sub-detik segera setelah pembayaran Anda diverifikasi.</i>"

    if lang == "en":
        return (
            f"🧾 <b>SELECT PAYMENT METHOD</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Product:</b> {prod_name}\n"
            f"🏷️ <b>Order ID:</b> <code>{order_id_code}</code>\n"
            f"💰 <b>Total Due:</b> <b>{idr_str}</b> <code>(${order.our_price:.2f} USD)</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Please choose a payment method below:\n\n"
            f"<blockquote>📱 <b>QRIS</b> (All E-Wallets &amp; Mobile Banking Apps)\n"
            f"💙 <b>DANA</b> (Instant E-Wallet Transfer)\n"
            f"🏦 <b>Bank Transfer</b> (BCA / Mandiri / BRI)\n"
            f"💳 <b>Account Balance</b> (Instant 1-Click Checkout)</blockquote>\n\n"
            f"{footer_note}"
        )
    else:
        return (
            f"🧾 <b>PILIH METODE PEMBAYARAN</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Produk:</b> {prod_name}\n"
            f"🏷️ <b>ID Pesanan:</b> <code>{order_id_code}</code>\n"
            f"💰 <b>Total Bayar:</b> <b>{idr_str}</b> <code>(${order.our_price:.2f} USD)</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Silakan pilih metode pembayaran di bawah ini:\n\n"
            f"<blockquote>📱 <b>QRIS</b> (Semua E-Wallet / Mobile Banking)\n"
            f"💙 <b>DANA</b> (Transfer E-Wallet Instan)\n"
            f"🏦 <b>Transfer Bank</b> (BCA / Mandiri / BRI)\n"
            f"💳 <b>Saldo Akun</b> (Checkout 1-Klik Instan)</blockquote>\n\n"
            f"{footer_note}"
        )


def format_payment_details_instruction(order: Order, product: Optional[Product], method: str, settings: dict, lang: str = "en") -> str:
    """Detailed payment instructions per method (QRIS, DANA, Bank) in native Telegram HTML."""
    import math
    import re
    is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
    order_id_code = f"TOPUP-{order.id:06d}" if is_topup else f"ORD-{order.id:06d}"
    usd_rate = float(settings.get("payment_usd_to_idr", "16200"))
    price_idr = int(math.ceil(order.our_price * usd_rate / 1000.0) * 1000)
    if order.notes:
        m = re.search(r"topup_idr:(\d+)", order.notes)
        if m:
            price_idr = int(m.group(1))

    idr_str = f"Rp {price_idr:,}".replace(",", ".")
    if is_topup:
        prod_name = "Heyalk Store Wallet Top-Up" if lang == "en" else "Top-Up Saldo Dompet Heyalk Store"
    else:
        raw_name = product.display_name() if product else f"Produk #{order.product_id}"
        prod_name = translate_product_name(raw_name, lang=lang) if lang == "en" else raw_name
        prod_name = html.escape(prod_name)

    if lang == "en":
        lines = [
            f"💳 <b>PAYMENT INSTRUCTIONS</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"📦 <b>Product:</b> {prod_name}",
            f"🏷️ <b>Order ID:</b> <code>{order_id_code}</code>",
            f"💰 <b>Transfer Amount:</b> <b>{idr_str}</b> <code>(${order.our_price:.2f} USD)</code>",
            "━━━━━━━━━━━━━━━━━━━━",
        ]

        if method == "qris":
            qris_name = html.escape(settings.get("payment_qris_name", "Heyalk Store QRIS"))
            lines.extend([
                f"📱 <b>METHOD: QRIS (AUTO-SCAN)</b>",
                f"<blockquote>🏪 <b>Merchant Name:</b> {qris_name}\n"
                f"1. Open your mobile banking or e-wallet app (DANA, GoPay, OVO, ShopeePay, BCA, Mandiri, BRI, etc.).\n"
                f"2. Scan the QRIS code sent below (amount is already precise).\n"
                f"3. Complete the payment in your app.\n"
                f"4. Once transferred, click the <b>I Have Paid</b> button below.</blockquote>",
            ])
        elif method == "dana":
            dana_num = html.escape(settings.get("payment_dana_number", "085786018950"))
            dana_name = html.escape(settings.get("payment_dana_name", "Hey Alk"))
            lines.extend([
                f"💙 <b>METHOD: DANA E-WALLET</b>",
                f"<blockquote>📱 <b>DANA Number:</b> <code>{dana_num}</code>\n"
                f"👤 <b>Account Name:</b> <b>{dana_name}</b>\n\n"
                f"1. Open DANA app ➜ Send / Transfer.\n"
                f"2. Enter destination number: <code>{dana_num}</code>\n"
                f"3. Send exact amount: <code>{idr_str}</code>\n"
                f"4. Enter transfer note/remark: <code>{order_id_code}</code>\n"
                f"5. Once transferred, click <b>I Have Paid</b> button below.\n\n"
                f"⚠️ <i>DANA requires manual admin verification (1–15 mins).\n"
                f"⚡ Want INSTANT sub-second delivery? Use <b>QRIS (⚡ Instant)</b>!</i></blockquote>",
            ])
        else:  # bank
            bank_name = html.escape(settings.get("payment_bank_name", "Bank BRI"))
            bank_acc = html.escape(settings.get("payment_bank_account", "0078 0110 1726 508"))
            bank_holder = html.escape(settings.get("payment_bank_holder", "Hey Alk"))
            lines.extend([
                f"🏦 <b>METHOD: BANK TRANSFER</b>",
                f"<blockquote>🏛️ <b>Bank:</b> <b>{bank_name}</b>\n"
                f"🔢 <b>Account Number:</b> <code>{bank_acc}</code>\n"
                f"👤 <b>Account Holder:</b> <b>{bank_holder}</b>\n\n"
                f"1. Transfer exact amount: <code>{idr_str}</code>\n"
                f"2. Enter transfer remark: <code>{order_id_code}</code>\n"
                f"3. Once transferred, click <b>I Have Paid</b> button below.\n\n"
                f"⚠️ <i>Bank transfer requires manual admin verification (1–15 mins).\n"
                f"⚡ Want INSTANT sub-second delivery? Use <b>QRIS (⚡ Instant)</b>!</i></blockquote>",
            ])

        if not product or order.product_id == 0 or order.supplier_id == "topup":
            footer = "⚡ <i>Wallet balance will automatically be updated right after payment verification.</i>"
        else:
            footer = "⚡ <i>Account details sent automatically to this chat right after payment verification.</i>"

    else:
        lines = [
            f"💳 <b>INSTRUKSI PEMBAYARAN</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"📦 <b>Produk:</b> {prod_name}",
            f"🏷️ <b>ID Pesanan:</b> <code>{order_id_code}</code>",
            f"💰 <b>Nominal Transfer:</b> <b>{idr_str}</b> <code>(${order.our_price:.2f} USD)</code>",
            "━━━━━━━━━━━━━━━━━━━━",
        ]

        if method == "qris":
            qris_name = html.escape(settings.get("payment_qris_name", "Heyalk Store QRIS"))
            lines.extend([
                f"📱 <b>METODE: QRIS (AUTO-SCAN)</b>",
                f"<blockquote>🏪 <b>Nama Merchant:</b> {qris_name}\n"
                f"1. Buka aplikasi e-wallet / m-banking Anda (DANA, GoPay, OVO, ShopeePay, BCA, Mandiri, BRI, dll).\n"
                f"2. Scan kode QRIS yang dikirimkan (nominal transfer sudah otomatis presisi).\n"
                f"3. Selesaikan pembayaran di aplikasi Anda.\n"
                f"4. Setelah transfer berhasil, klik tombol <b>Saya Sudah Bayar</b> di bawah.</blockquote>",
            ])
        elif method == "dana":
            dana_num = html.escape(settings.get("payment_dana_number", "085786018950"))
            dana_name = html.escape(settings.get("payment_dana_name", "Hey Alk"))
            lines.extend([
                f"💙 <b>METODE: E-WALLET DANA</b>",
                f"<blockquote>📱 <b>Nomor DANA:</b> <code>{dana_num}</code>\n"
                f"👤 <b>Atas Nama:</b> <b>{dana_name}</b>\n\n"
                f"1. Buka aplikasi DANA ➜ Kirim / Transfer.\n"
                f"2. Masukkan nomor tujuan: <code>{dana_num}</code>\n"
                f"3. Kirim nominal pas: <code>{idr_str}</code>\n"
                f"4. Masukkan catatan transfer: <code>{order_id_code}</code>\n"
                f"5. Setelah transfer berhasil, klik tombol <b>Saya Sudah Bayar</b> di bawah.\n\n"
                f"⚠️ <i>Metode DANA memerlukan verifikasi manual oleh Admin (1–15 menit).\n"
                f"⚡ Mau pesanan / saldo masuk INSTAN dalam 5 detik? Gunakan <b>QRIS (⚡ Instan)</b>!</i></blockquote>",
            ])
        else:  # bank
            bank_name = html.escape(settings.get("payment_bank_name", "Bank BRI"))
            bank_acc = html.escape(settings.get("payment_bank_account", "0078 0110 1726 508"))
            bank_holder = html.escape(settings.get("payment_bank_holder", "Hey Alk"))
            lines.extend([
                f"🏦 <b>METODE: TRANSFER BANK</b>",
                f"<blockquote>🏛️ <b>Bank:</b> <b>{bank_name}</b>\n"
                f"🔢 <b>Nomor Rekening:</b> <code>{bank_acc}</code>\n"
                f"👤 <b>Atas Nama:</b> <b>{bank_holder}</b>\n\n"
                f"1. Transfer nominal tepat: <code>{idr_str}</code>\n"
                f"2. Berikan berita transfer: <code>{order_id_code}</code>\n"
                f"3. Setelah transfer berhasil, klik tombol <b>Saya Sudah Bayar</b> di bawah.\n\n"
                f"⚠️ <i>Metode Transfer Bank memerlukan verifikasi manual oleh Admin (1–15 menit).\n"
                f"⚡ Mau pesanan / saldo masuk INSTAN dalam 5 detik? Gunakan <b>QRIS (⚡ Instan)</b>!</i></blockquote>",
            ])

        if not product or order.product_id == 0 or order.supplier_id == "topup":
            footer = "⚡ <i>Saldo dompet akan otomatis bertambah segera setelah pembayaran diverifikasi.</i>"
        else:
            footer = "⚡ <i>Data akun dikirim otomatis ke Telegram Anda segera setelah pembayaran diverifikasi.</i>"
    lines.extend([
        "",
        footer,
    ])
    return "\n".join(lines)


def format_restock_broadcast_message(product: Product, diff: int, new_stock: int, usd_rate: float = 16200.0) -> str:
    """
    Format per-product stock alert for Bot Tele Store & Channel matching Screenshot 2.
    NO SUPPLIER INFO is displayed to maintain store confidentiality.
    Example:
    ✨ Gemini Pro • 3 Months
    ➕ +131 new items added
    📦 Current Stock: 171

    💰 Price: from Rp 25.000 (~$1.50 USD)
    """
    import math
    dur = f" • {html.escape(product.duration)}" if product.duration else ""
    prod_name = html.escape(product.name)
    price_idr = int(math.ceil(product.our_price * usd_rate / 1000.0) * 1000) if product.our_price > 0 else 0
    idr_str = f"Rp {price_idr:,}".replace(",", ".")
    emoji = product.emoji or "✨"

    if diff > 0:
        action_line = f"➕ <b>+{diff} new items added</b>"
    else:
        action_line = f"⚡ <b>Update Stok Ketersediaan</b>"

    return (
        f"{emoji} <b>{prod_name}{dur}</b>\n"
        f"{action_line}\n"
        f"📦 <b>Current Stock:</b> <b>{new_stock}</b>\n\n"
        f"💰 <b>Price: from {idr_str}</b> <code>(~${product.our_price:.2f} USD)</code>"
    )



def format_order_history_header(total_count: int, lang: str = "en") -> str:
    """Header for order history list matching Screenshot 5."""
    return t("order_history_title", lang, count=total_count)


def format_order_item_card(idx: int, order: Order, product_name: str, lang: str = "en", usd_rate: float = 16300.0) -> str:
    """Format single order in history list with status badges and clear status notes."""
    number_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    emoji_idx = number_emojis[idx - 1] if 1 <= idx <= len(number_emojis) else f"{idx}."

    date_str = order.created_at.strftime("%b %d, %H:%M WIB") if order.created_at else get_wib_now().strftime("%b %d, %H:%M WIB")
    is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
    order_id_code = f"TOPUP-{order.id:06d}" if is_topup else f"ORD-{order.id:06d}"
    if is_topup:
        product_name = "Heyalk Store Wallet Top-Up" if lang == "en" else "Top-Up Saldo Dompet"
    else:
        product_name = translate_product_name(product_name, lang=lang) if lang == "en" else product_name

    # Informative status badge mapping
    if lang == "en":
        status_info = {
            OrderStatus.PENDING: ("🟡 Awaiting Payment", "Unpaid"),
            OrderStatus.AWAITING_VERIFICATION: ("⏳ Awaiting Confirmation", "Admin Verification"),
            OrderStatus.PROCESSING: ("🔄 Processing", "Supplier Fulfillment"),
            OrderStatus.PENDING_SUPPLIER_BALANCE: ("⌛ In Allocation Queue", "Waiting Allocation"),
            OrderStatus.DELIVERED: ("🟢 Completed / Delivered", "Account Delivered"),
            OrderStatus.PAID: ("🟢 Paid", "Payment Confirmed"),
            OrderStatus.CANCELLED: ("🔴 Cancelled", "Order Cancelled"),
            OrderStatus.REFUNDED: ("🔵 Refunded", "Payment Refunded"),
            OrderStatus.FAILED: ("⚠️ Failed", "Transaction Failed"),
        }
        method_map = {
            "qris": "QRIS",
            "dana": "DANA Wallet",
            "bank": "Bank Transfer",
            "balance": "Account Balance",
            "manual": "Manual Transfer"
        }
        status_label = "Status:"
    else:
        status_info = {
            OrderStatus.PENDING: ("🟡 Menunggu Pembayaran", "Belum dibayar"),
            OrderStatus.AWAITING_VERIFICATION: ("⏳ Menunggu Konfirmasi", "Verifikasi Admin"),
            OrderStatus.PROCESSING: ("🔄 Sedang Diproses", "Proses Suplier"),
            OrderStatus.PENDING_SUPPLIER_BALANCE: ("⌛ Antrian Modal", "Menunggu Alokasi"),
            OrderStatus.DELIVERED: ("🟢 Selesai / Terkirim", "Akun Terkirim"),
            OrderStatus.PAID: ("🟢 Terbayar", "Pembayaran Berhasil"),
            OrderStatus.CANCELLED: ("🔴 Dibatalkan", "Pesanan Dibatalkan"),
            OrderStatus.REFUNDED: ("🔵 Dikembalikan", "Dana Direfund"),
            OrderStatus.FAILED: ("⚠️ Gagal", "Transaksi Gagal"),
        }
        method_map = {
            "qris": "QRIS",
            "dana": "DANA",
            "bank": "Transfer Bank",
            "balance": "Saldo Akun",
            "manual": "Manual Transfer"
        }
        status_label = "Status:"

    status_badge, _ = status_info.get(order.status, (f"⚪ {order.status.value.upper()}", ""))
    method_str = method_map.get(order.payment_method, order.payment_method.upper() if order.payment_method else ("Method -" if lang == "en" else "Metode -"))

    if is_topup and order.notes:
        m = re.search(r"topup_idr:(\d+)", order.notes)
        price_idr = int(m.group(1)) if m else int(round(order.our_price * usd_rate))
    else:
        price_idr = int(round(order.our_price * usd_rate))
    price_str = f"Rp {price_idr:,}".replace(",", ".") if is_topup else (f"${order.our_price:.2f} (~Rp {price_idr:,})".replace(",", ".") if price_idr > 0 else f"${order.our_price:.2f}")

    lines = [
        f"{emoji_idx} <b>{html.escape(product_name)}</b>",
        f"🏷️ ID: <code>{order_id_code}</code>",
        f"📊 <b>{status_label}</b> <b>{status_badge}</b>",
        f"💵 <b>{price_str}</b> • Qty ×{order.quantity} (<i>{method_str}</i>)",
        f"🕒 {date_str}",
    ]

    if lang == "en":
        if order.status == OrderStatus.PENDING:
            lines.append(f"👉 <i>Click button <b>[ {idx} ]</b> or type <b>{idx}</b> below to pay now</i>")
        elif order.status == OrderStatus.AWAITING_VERIFICATION:
            lines.append(f"👉 <i>Click button <b>[ {idx} ]</b> or type <b>{idx}</b> to check confirmation status</i>")
        elif order.status == OrderStatus.DELIVERED:
            lines.append(f"👉 <i>Click button <b>[ {idx} ]</b> or type <b>{idx}</b> to view balance details</i>" if is_topup else f"👉 <i>Click button <b>[ {idx} ]</b> or type <b>{idx}</b> to view license/account</i>")
    else:
        if order.status == OrderStatus.PENDING:
            lines.append(f"👉 <i>Klik tombol <b>[ {idx} ]</b> atau ketik <b>{idx}</b> di bawah untuk bayar sekarang</i>")
        elif order.status == OrderStatus.AWAITING_VERIFICATION:
            lines.append(f"👉 <i>Klik tombol <b>[ {idx} ]</b> atau ketik <b>{idx}</b> untuk cek konfirmasi admin</i>")
        elif order.status == OrderStatus.DELIVERED:
            lines.append(f"👉 <i>Klik tombol <b>[ {idx} ]</b> atau ketik <b>{idx}</b> untuk melihat rincian saldo</i>" if is_topup else f"👉 <i>Klik tombol <b>[ {idx} ]</b> atau ketik <b>{idx}</b> untuk melihat lisensi/akun</i>")

    return "\n".join(lines)


def format_order_detail_view(order: Order, product: Product = None, lang: str = "en", usd_rate: float = 16300.0) -> str:
    """Full detail view of an order with credentials, status explanation, and actions."""
    is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
    if is_topup:
        prod_name = "Heyalk Store Wallet Top-Up" if lang == "en" else "Top-Up Saldo Dompet"
        order_id_code = f"TOPUP-{order.id:06d}"
    else:
        raw_name = product.display_name() if product else f"Produk #{order.product_id}"
        prod_name = translate_product_name(raw_name, lang=lang) if lang == "en" else raw_name
        prod_name = html.escape(prod_name)
        order_id_code = f"ORD-{order.id:06d}"
    date_str = order.created_at.strftime("%d/%m/%Y %H:%M WIB") if order.created_at else "-"

    if is_topup and order.notes:
        m = re.search(r"topup_idr:(\d+)", order.notes)
        price_idr = int(m.group(1)) if m else int(round(order.our_price * usd_rate))
    else:
        price_idr = int(round(order.our_price * usd_rate))
    price_str = f"Rp {price_idr:,}".replace(",", ".") if is_topup else (f"${order.our_price:.2f} (~Rp {price_idr:,})".replace(",", ".") if price_idr > 0 else f"${order.our_price:.2f}")

    if lang == "en":
        status_titles = {
            OrderStatus.PENDING: (
                "🟡 <b>AWAITING PAYMENT</b>",
                "Order is unpaid. Please complete payment so it can be processed automatically ⚡"
            ),
            OrderStatus.AWAITING_VERIFICATION: (
                "⏳ <b>AWAITING ADMIN CONFIRMATION</b>",
                "Your payment notification was received and is being verified. Account/license will be delivered automatically here right after verification!"
            ),
            OrderStatus.PROCESSING: (
                "🔄 <b>PROCESSING SUPPLIER ORDER</b>",
                "Payment confirmed! System is issuing your license from official suppliers."
            ),
            OrderStatus.PENDING_SUPPLIER_BALANCE: (
                "⌛ <b>IN ALLOCATION QUEUE</b>",
                "Order is queued in allocation. Admin team is preparing your credentials as fast as possible."
            ),
            OrderStatus.DELIVERED: (
                "🟢 <b>ORDER DELIVERED &amp; COMPLETED</b>",
                "Your license credentials have been delivered successfully to your chat. Thank you for shopping with us!"
            ),
            OrderStatus.PAID: (
                "🟢 <b>PAYMENT RECEIVED</b>",
                "Payment verified, preparing delivery."
            ),
            OrderStatus.CANCELLED: (
                "🔴 <b>ORDER CANCELLED</b>",
                "This order was cancelled. You can place a new order anytime via the Product Catalog."
            ),
            OrderStatus.REFUNDED: (
                "🔵 <b>ORDER REFUNDED</b>",
                "This order was refunded. Please contact customer support if you have any questions."
            ),
            OrderStatus.FAILED: (
                "⚠️ <b>TRANSACTION FAILED</b>",
                "Transaction could not be processed. Please contact customer service."
            ),
        }
        method_map = {
            "qris": "QRIS (Dynamic Barcode)",
            "dana": "DANA E-Wallet",
            "bank": "Bank Transfer",
            "balance": "HeyAlk Account Balance",
            "manual": "Manual Transfer",
        }
        receipt_header = f"🧾 <b>ORDER DETAILS <code>{order_id_code}</code></b>"
        label_product = "Product:"
        label_total = "Total Due / Paid:"
        label_method = "Payment Method:"
        label_status = "Status:"
        label_date = "Created At:"
        label_creds = "🔑 <b>Account Credentials / Official License:</b>"
        footer_advice = "💡 <i>Please verify and store your credentials safely. Contact CS @heyalkaaaa if you need help with initial login.</i>"
    else:
        status_titles = {
            OrderStatus.PENDING: (
                "🟡 <b>MENUNGGU PEMBAYARAN</b>",
                "Pesanan belum dibayar. Silakan lakukan pembayaran agar pesanan dapat segera diproses otomatis ⚡"
            ),
            OrderStatus.AWAITING_VERIFICATION: (
                "⏳ <b>MENUNGGU KONFIRMASI ADMIN</b>",
                "Konfirmasi pembayaran Anda telah diterima dan sedang diverifikasi admin. Akun/lisensi akan dikirim otomatis ke chat ini segera setelah diverifikasi!"
            ),
            OrderStatus.PROCESSING: (
                "🔄 <b>SEDANG DIPROSES SUPLIER</b>",
                "Pembayaran telah diverifikasi! Sistem sedang menerbitkan lisensi akun dari suplier resmi."
            ),
            OrderStatus.PENDING_SUPPLIER_BALANCE: (
                "⌛ <b>ANTRIAN ALOKASI SUPLIER</b>",
                "Pesanan dalam antrian alokasi stok suplier. Tim admin sedang menyiapkan akun pesanan Anda secepat mungkin."
            ),
            OrderStatus.DELIVERED: (
                "🟢 <b>PESANAN SELESAI &amp; TERKIRIM</b>",
                "Kredensial lisensi/akun telah berhasil dikirim ke akun Anda. Terima kasih atas kepercayaan Anda!"
            ),
            OrderStatus.PAID: (
                "🟢 <b>PEMBAYARAN DITERIMA</b>",
                "Pembayaran terverifikasi, menyiapkan pengiriman."
            ),
            OrderStatus.CANCELLED: (
                "🔴 <b>PESANAN DIBATALKAN</b>",
                "Pesanan ini telah dibatalkan. Anda dapat membuat pesanan baru kapan saja melalui Katalog Produk."
            ),
            OrderStatus.REFUNDED: (
                "🔵 <b>PESANAN DIKEMBALIKAN (REFUND)</b>",
                "Pesanan ini telah direfund. Silakan hubungi admin jika ada kendala seputar transaksi Anda."
            ),
            OrderStatus.FAILED: (
                "⚠️ <b>TRANSAKSI GAGAL</b>",
                "Transaksi tidak dapat diproses oleh sistem. Silakan hubungi customer service kami."
            ),
        }
        method_map = {
            "qris": "QRIS (Barcode Dinamis)",
            "dana": "E-Wallet DANA",
            "bank": "Transfer Bank (BCA)",
            "balance": "Saldo Akun HeyAlk",
            "manual": "Manual Transfer",
        }
        receipt_header = f"🧾 <b>RINCIAN PESANAN <code>{order_id_code}</code></b>"
        label_product = "Produk:"
        label_total = "Total Biaya:"
        label_method = "Metode Bayar:"
        label_status = "Status:"
        label_date = "Waktu Dibuat:"
        label_creds = "🔑 <b>Data Akun / Lisensi Resmi:</b>"
        footer_advice = "💡 <i>Harap segera periksa dan simpan kredensial ini dengan aman. Hubungi CS @heyalkaaaa jika ada kendala saat awal login.</i>"

    status_header, status_desc = status_titles.get(
        order.status, (f"⚪ <b>{order.status.value.upper()}</b>", "")
    )
    if is_topup:
        if order.status == OrderStatus.DELIVERED:
            status_header = "🟢 <b>TOP-UP SUCCESSFUL &amp; COMPLETED</b>" if lang == "en" else "🟢 <b>TOP-UP SELESAI &amp; BERHASIL</b>"
            status_desc = "Top-Up balance has been successfully credited to your Heyalk wallet balance! Thank you for trusting us ⚡" if lang == "en" else "Saldo telah berhasil ditambahkan ke akun dompet Heyalk Anda! Terima kasih atas kepercayaan Anda ⚡"
        elif order.status == OrderStatus.PENDING:
            status_header = "🟡 <b>AWAITING TOP-UP PAYMENT</b>" if lang == "en" else "🟡 <b>MENUNGGU PEMBAYARAN TOP-UP</b>"
            status_desc = "Top-Up invoice is awaiting payment. Please complete payment so your wallet balance can be credited automatically ⚡" if lang == "en" else "Tagihan Top-Up belum dibayar. Silakan selesaikan pembayaran agar saldo dompet otomatis terisi ⚡"

    method_str = method_map.get(order.payment_method, order.payment_method or ("Not Selected" if lang == "en" else "Belum Dipilih"))

    lines = [
        receipt_header,
        "━━━━━━━━━━━━━━━━━━━━",
        f"📦 <b>{label_product}</b> {prod_name}",
        f"💰 <b>{label_total}</b> <b>{price_str}</b> (Qty: {order.quantity})",
        f"💳 <b>{label_method}</b> <b>{method_str}</b>",
        f"📊 <b>{label_status}</b> {status_header}",
        f"🕒 <b>{label_date}</b> {date_str}",
        "━━━━━━━━━━━━━━━━━━━━",
        f"<blockquote>💡 {status_desc}</blockquote>",
    ]

    if is_topup and order.status == OrderStatus.DELIVERED:
        topup_note = f" (Ref: <code>{html.escape(order.notes)}</code>)" if order.notes else ""
        lines.extend([
            "━━━━━━━━━━━━━━━━━━━━",
            "💰 <b>Top-Up Wallet Credited:</b>" if lang == "en" else "💰 <b>Saldo Dompet Ditambahkan:</b>",
            f"<blockquote><b>+Rp {price_idr:,}</b>{topup_note}</blockquote>".replace(",", "."),
            "━━━━━━━━━━━━━━━━━━━━",
            "💡 <i>Check your updated balance in Wallet Menu. Contact CS @heyalkaaaa if you have any questions.</i>" if lang == "en" else "💡 <i>Periksa saldo dompet Anda di Menu Saldo. Hubungi CS @heyalkaaaa jika ada kendala.</i>",
        ])
    elif order.delivery_data:
        lines.extend([
            "━━━━━━━━━━━━━━━━━━━━",
            label_creds,
            f"<blockquote><code>{html.escape(order.delivery_data)}</code></blockquote>",
            "━━━━━━━━━━━━━━━━━━━━",
            footer_advice,
        ])

    return "\n".join(lines)


def format_delivery_message(order: Order, delivery_data: str,
                             product: Product = None, lang: str = "en") -> str:
    """Format delivery message sent to customer."""
    raw_name = product.display_name() if product else f"Produk #{order.product_id}"
    product_name = translate_product_name(raw_name, lang=lang) if lang == "en" else raw_name
    return t(
        "order_success", lang,
        order_id=f"{order.id:06d}",
        product_name=product_name,
        delivery_data=delivery_data,
    )


def format_admin_order_notification(order: Order, product: Product = None) -> str:
    """Format new order notification for admin."""
    product_name = product.display_name() if product else f"Produk #{order.product_id}"
    return (
        f"🔔 *PESANAN BARU MASUK!*\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🧾 *ID Pesanan:* ORD-{order.id:06d}\n"
        f"👤 *Pembeli:* @{order.customer_username or 'N/A'} (ID: `{order.customer_id}`)\n"
        f"📦 *Produk:* {product_name}\n"
        f"💰 *Harga Jual:* ${order.our_price:.2f}\n"
        f"💸 *Harga Modal:* ${order.supplier_price:.2f}\n"
        f"📈 *Estimasi Profit:* +${order.profit:.2f}\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )


def format_admin_order_delivered(order: Order, delivery_data: str,
                                 product: Optional[Product] = None) -> tuple[str, Any]:
    """
    Format notification sent to Admin / Seller when an order is successfully fulfilled and delivered.
    Returns (html_text, InlineKeyboardMarkup).
    """
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

    prod_title = html.escape(product.display_name()) if product else f"Produk #{order.product_id}"
    buyer_user = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
    now_str = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")

    price_idr = int(round(order.our_price * 16300))
    supp_idr = int(round(order.supplier_price * 16300))
    idr_str = f"Rp {price_idr:,}".replace(",", ".")
    supp_idr_str = f"Rp {supp_idr:,}".replace(",", ".")

    raw_data = str(delivery_data or "").strip()
    esc_delivery = html.escape(raw_data)
    # If delivery data is very long (> 700 chars), truncate preview but note that full file is attached
    if len(esc_delivery) > 700:
        preview_data = esc_delivery[:650] + "\n\n<i>...(Kredensial lengkap disertakan pada file .txt di bawah)...</i>"
    else:
        preview_data = esc_delivery if esc_delivery else "<i>(Tidak ada teks kredensial tersimpan)</i>"

    text = (
        f"🎉 <b>PRODUK BERHASIL DIKIRIM KE PEMBELI!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
        f"👤 <b>Pembeli:</b> {buyer_user} (ID: <code>{order.customer_id}</code>)\n"
        f"📦 <b>Produk:</b> <b>{prod_title}</b> ({order.quantity}x)\n"
        f"🏢 <b>Mitra Supplier:</b> <code>{html.escape(order.supplier_id)}</code>\n"
        f"💰 <b>Harga Jual:</b> <b>{idr_str}</b> (<code>${order.our_price:.2f}</code>)\n"
        f"💸 <b>Modal Supplier:</b> <b>{supp_idr_str}</b> (<code>${order.supplier_price:.2f}</code>)\n"
        f"📈 <b>Margin Keuntungan:</b> <b>+${order.profit:.2f}</b> (~Rp {int(round(order.profit * 16300)):,})\n"
        f"💳 <b>Metode Pembayaran:</b> <code>{html.escape(order.payment_method.upper())}</code>\n"
        f"🕒 <b>Waktu Terkirim:</b> <code>{now_str}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔑 <b>Data Akun / Kredensial Terkirim:</b>\n"
        f"<blockquote><pre><code>{preview_data}</code></pre></blockquote>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡ <i>Data telah terkirim instan ke chat pembeli &amp; tercatat di database toko. File salinan kredensial dikirim di bawah.</i>"
    )

    buttons = [
        [
            InlineKeyboardButton(text="🔍 Rincian Pesanan", callback_data=f"adm_ord:view:{order.id}"),
            InlineKeyboardButton(text="📥 File Kredensial (.txt)", callback_data=f"adm_ord:file:{order.id}"),
        ]
    ]

    row2 = []
    if order.customer_username:
        clean_user = order.customer_username.lstrip("@")
        row2.append(InlineKeyboardButton(text="💬 Chat Pembeli", url=f"https://t.me/{clean_user}"))
    elif order.customer_id:
        row2.append(InlineKeyboardButton(text="👤 Profil Pembeli", url=f"tg://user?id={order.customer_id}"))

    row2.append(InlineKeyboardButton(text="🌐 Dashboard Web", url="https://heyalk-bot.101.32.245.240.nip.io/"))
    buttons.append(row2)

    return text, InlineKeyboardMarkup(inline_keyboard=buttons)



def format_stock_update(supplier_name: str, changes: list[dict]) -> str:
    """Format stock change notification for admin."""
    s_name = html.escape(str(supplier_name))
    if not changes:
        return f"✅ <b>{s_name}:</b> Tidak ada perubahan stok terdeteksi."

    lines = [
        f"📊 <b>UPDATE STOK SUPPLIER — {s_name}</b>",
        f"━━━━━━━━━━━━━━━━━━━━",
    ]

    for change in changes:
        old = change.get("old_stock", "?")
        new = change.get("new_stock", "?")
        name = html.escape(str(change.get("name", "Unknown")))
        emoji = change.get("emoji", "")

        if isinstance(old, int) and isinstance(new, int):
            diff = new - old
            if diff > 0:
                icon = "🟢"
                diff_text = f"+{diff} (Restock)"
            elif diff < 0:
                icon = "🔴"
                diff_text = f"{diff} ⚠️ <i>HABIS</i>" if new == 0 else f"{diff}"
            else:
                continue
        else:
            icon = "🔵"
            diff_text = "baru"

        lines.append(f"{icon} {emoji} <b>{name}</b>: {old} → <b>{new}</b> ({diff_text})")

    lines.append(f"━━━━━━━━━━━━━━━━━━━━")
    lines.append(f"🕐 <i>{get_wib_now().strftime('%H:%M:%S WIB')}</i>")
    return "\n".join(lines)


def format_balance_alert(supplier: Supplier, order: Optional[Order] = None) -> str:
    """Format alert message when order comes in but supplier modal is needed, or deposit is low."""
    if order:
        return (
            f"🚨 *ORDERAN BARU MASUK — SALDO MODAL DIPERLUKAN!*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧾 *ID Pesanan:* `#ORD-{order.id:06d}`\n"
            f"🏢 *Mitra Supplier:* {supplier.name} ({supplier.bot_username})\n"
            f"💸 *Modal Dibutuhkan:* *${order.supplier_price:.2f} USD*\n"
            f"💰 *Sisa Saldo Supplier:* *${supplier.deposit_balance:.2f} USD*\n"
            f"💡 *Saran Top-up Deposit:* *${max(order.supplier_price, supplier.recommended_deposit()):.2f} USD*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⚠️ *Perhatian Administrator:*\n"
            f"Pembayaran pesanan pembeli ini telah diverifikasi, namun saldo modal upstream kosong/kurang sehingga pesanan ditahan sementara.\n\n"
            f"👉 _Segera lakukan top-up deposit ke {supplier.bot_username} lalu tekan tombol di bawah untuk proses auto-order instan!_"
        )
    else:
        severity = "🔴 KRITIS (Saldo Habis)" if supplier.deposit_balance <= 0 else "🟡 PERINGATAN (Saldo Rendah)"
        return (
            f"⚠️ *SALDO MODAL SUPPLIER MENIPIS — {severity}*\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🏪 *Supplier:* {supplier.name} ({supplier.bot_username})\n"
            f"💰 *Sisa Saldo:* ${supplier.deposit_balance:.2f}\n"
            f"⚠️ *Batas Minimum Alert:* ${supplier.min_balance_alert:.2f}\n"
            f"💡 *Saran Top-up Deposit:* ${supplier.recommended_deposit():.2f}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👉 _Silakan lakukan deposit saldo ke akun bot supplier {supplier.bot_username} agar orderan pembeli berikutnya tidak tertunda!_"
        )


def normalize_telegram_channel(channel_input: Any) -> Union[str, int]:
    """
    Normalizes a Telegram channel or chat target.
    Handles numeric chat IDs (e.g. -1002345678901), links (t.me/channel), and @usernames.
    """
    if not channel_input:
        return "@heyalk_store"
    ch = str(channel_input).strip()
    # Handle t.me links
    if "t.me/" in ch:
        parts = ch.rstrip("/").split("/")
        last = parts[-1]
        if not last.startswith("+") and not last.startswith("joinchat"):
            ch = f"@{last}"
    # Check numeric (e.g. -100123456789 or 123456789)
    try:
        if ch.startswith("-") and ch[1:].isdigit():
            return int(ch)
        if ch.isdigit():
            return int(ch)
    except Exception:
        pass
    if not ch.startswith("@") and not str(ch).startswith("-"):
        ch = f"@{ch}"
    return ch

