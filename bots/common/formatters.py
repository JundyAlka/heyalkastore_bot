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


def fit_product_title(name: str, duration: str = "", max_chars: int = 21, is_custom: bool = False) -> str:
    """
    Compact product title cleanly with trailing '...' when needed so Price & Stock
    at the right side of inline buttons ALWAYS remain 100% visible on mobile screens.
    """
    clean = name.strip()
    clean = " ".join(clean.split())

    # Remove noisy internal/redundant bracket tags only on compact list button titles
    clean = re.sub(r"\{[^}]*\}", "", clean)
    clean = re.sub(r"\[(?:credit card required|no card|auto|instant|promo)\]", "", clean, flags=re.IGNORECASE)
    clean = " ".join(clean.split())

    if not is_custom:
        replacements = [
            ("Months", "M"), ("months", "M"), ("Month", "M"), ("month", "M"),
            ("Years", "Y"), ("years", "Y"), ("Year", "Y"), ("year", "Y"),
            ("credits", "cr"), ("Credits", "cr"),
        ]
        for old, new in replacements:
            clean = clean.replace(old, new)
    else:
        for old, new in [("Months", "M"), ("months", "M"), ("Years", "Y"), ("years", "Y")]:
            clean = clean.replace(old, new)

    clean = " ".join(clean.split())

    if duration:
        d_clean = duration.strip()
        for old, new in [("Months", "M"), ("months", "M"), ("Month", "M"), ("month", "M"), ("Years", "Y"), ("years", "Y")]:
            d_clean = d_clean.replace(old, new)
        d_clean = " ".join(d_clean.split())
        if d_clean and d_clean.lower() not in clean.lower():
            clean = f"{clean} {d_clean}"

    if len(clean) > max_chars:
        clean = clean[:max_chars - 3].rstrip(" -•([{") + "..."
    return clean


def format_product_button(product: Product, lang: str = "en", usd_rate: float = 16300.0) -> str:
    """
    Format product row button with truncated name and Price + Stock always clearly visible at the end:
    [ 💎 Grok Plus 1M — 163rb (Stok: 9) ]
    [ 📓 Notion 3M Busin... — 15rb (Stok: 18) ]
    [ ❌ Canva Pro 2Y... — 26rb (Habis) ]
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
    title = fit_product_title(raw_name, raw_dur, max_chars=21, is_custom=is_custom)

    if product.stock <= 0:
        sold_out_txt = "Habis" if lang == "id" else "Out"
        return f"❌ {title} — {price_tag} ({sold_out_txt})"

    emoji = clean_button_text(product.emoji or "📦")
    stok_lbl = "Stok" if lang == "id" else "Stock"
    return f"{emoji} {title} — {price_tag} ({stok_lbl}: {product.stock})"


def format_product_detail(product: Product, lang: str = "en", usd_rate: float = 16300.0, qty: int = 1) -> str:
    """
    Format product card with plain-text description, HTML blockquote for price/stock/status,
    and dynamic bottom order summary reflecting selected quantity.
    """
    import math

    max_qty = max(1, int(product.stock or 1))
    qty = max(1, min(int(qty or 1), max_qty))

    display_dur = translate_duration(product.duration, lang=lang) if (lang == "en" and product.duration) else product.duration
    dur = f" • {html.escape(display_dur)}" if display_dur else ""

    display_name = translate_product_name(product.name, lang=lang) if lang == "en" else product.name
    raw_name = html.escape(display_name)
    emoji = format_tg_emoji(product.emoji or "📦", for_html=True)
    header = f"{emoji} <b>{raw_name}{dur}</b>"

    price_idr = int(math.ceil(product.our_price * usd_rate / 1000.0) * 1000) if product.our_price > 0 else 0
    idr_str = f"Rp {price_idr:,}".replace(",", ".")
    total_idr = price_idr * qty
    total_idr_str = f"Rp {total_idr:,}".replace(",", ".")

    info_title = "🛍️ <b>INFORMASI PRODUK</b>" if lang == "id" else "🛍️ <b>PRODUCT INFORMATION</b>"
    lines = [
        header,
        "",
        info_title,
        "━━━━━━━━━━━━━━━━━━━━",
        f"🔑 <b>{raw_name}</b>",
        "",
    ]

    # Detailed description as clean plain text (NOT inside blockquote)
    raw_desc = (product.description or "").strip()
    if raw_desc:
        raw_desc = re.sub(
            r"\s*\bvia\s+(?:nanolaroma|nexvora|blaze(?:\s+ott)?|prime(?:\s+digital(?:\s+ai)?)?|digitalcore)(?:\s+digital|\s+shop|\s+store)?(?:\s+api)?\b",
            "",
            raw_desc,
            flags=re.IGNORECASE,
        ).strip()
        raw_desc = raw_desc.replace(" .", ".")

    if not raw_desc or raw_desc in ("⚡", "⚡️") or len(re.sub(r"[^\w\d]", "", raw_desc)) < 2:
        if product.supplier_id == "digitalcore":
            from core.digitalcore_client import PRODUCT_METADATA
            meta = PRODUCT_METADATA.get(product.supplier_product_id)
            if meta and meta.get("terms"):
                raw_desc = "\n".join(meta["terms"])

    if raw_desc:
        desc_lines = [l.strip() for l in raw_desc.split("\n") if l.strip()]
        clean_desc = [
            l for l in desc_lines
            if "garansi selama masa aktif" not in l.lower()
            and "layanan support 24/7" not in l.lower()
            and "instant automated digital delivery" not in l.lower()
            and len(re.sub(r"[^\w\d]", "", l)) >= 2
        ]
        if clean_desc:
            desc_bullets = []
            raw_symbols = ("•", "-", "*", "+", ">", "–", "—")

            for l in clean_desc:
                line_text = l.strip()
                if not line_text:
                    continue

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

                has_emoji = False
                if line_text.startswith(("<tg-emoji", "[emoji:", "tg:")):
                    desc_bullets.append(safe_telegram_html(line_text))
                    has_emoji = True
                else:
                    first_char = line_text[0]
                    cat = unicodedata.category(first_char)
                    if cat in ("So", "Sk", "Sm") or ord(first_char) > 0x2000:
                        desc_bullets.append(safe_telegram_html(line_text))
                        has_emoji = True

                if not has_emoji:
                    desc_bullets.append(f"• {safe_telegram_html(line_text)}")

            if desc_bullets:
                formatted_html_bullets = []
                for b in desc_bullets:
                    # Bold label before colon for crisp HTML key-value readability (avoid splitting URLs)
                    b_str = str(b)
                    if ":" in b_str and "http://" not in b_str and "https://" not in b_str and "<tg-emoji" not in b_str:
                        lead, rest = b_str.split(":", 1)
                        if 2 <= len(re.sub(r"<[^>]+>", "", lead)) <= 36 and rest.strip():
                            formatted_html_bullets.append(f"{lead}:<b>{rest}</b>" if lead.startswith("• <b>") else f"<b>{lead}:</b>{rest}")
                            continue
                    formatted_html_bullets.append(b_str)

                spec_title = "📋 <b>Deskripsi Produk:</b>" if lang == "id" else "📋 <b>Product Description:</b>"
                lines.append(f"<blockquote>{spec_title}\n" + "\n".join(formatted_html_bullets) + "</blockquote>")
                lines.append("")

    # Price, Stock, Status & Delivery inside HTML <blockquote>
    if product.stock <= 0:
        status_txt = "🔴 <b>HABIS</b>" if lang == "id" else "🔴 <b>OUT OF STOCK</b>"
        delivery_txt = "🔔 <b>Klik tombol di bawah untuk notif restock</b>" if lang == "id" else "🔔 <b>Tap below for restock alert</b>"
    elif is_preorder_product(product):
        status_txt = "⏳ <b>PRE-ORDER (PO 1–3 HARI)</b>" if lang == "id" else "⏳ <b>PRE-ORDER (1–3 DAYS)</b>"
        delivery_txt = "⚡ <b>Diproses Manual oleh Admin</b>" if lang == "id" else "⚡ <b>Manual Admin Processing</b>"
    else:
        status_txt = "✅ <b>READY STOCK</b>" if lang == "id" else "✅ <b>IN STOCK</b>"
        delivery_txt = "⚡ <b>Pengiriman Otomatis Instan</b>" if lang == "id" else "⚡ <b>Instant Automated Delivery</b>"

    price_lbl = "💰 Harga:" if lang == "id" else "💰 Price:"
    stock_lbl = "📦 Stok:" if lang == "id" else "📦 Stock:"
    status_lbl = "📊 Status:"

    lines.append(
        f"<blockquote>"
        f"{price_lbl} <b>{idr_str}</b> <code>(${product.our_price:.2f})</code>\n"
        f"{stock_lbl} <b>{product.stock}</b>\n"
        f"{status_lbl} {status_txt}\n"
        f"{delivery_txt}"
        f"</blockquote>"
    )
    lines.append("")

    qty_lbl = "Jumlah:" if lang == "id" else "Quantity:"
    lines.extend([
        header,
        f"{qty_lbl} <b>{qty}</b>",
        f"💳 Total: <b>{total_idr_str}</b>",
    ])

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


def format_restock_batch_broadcast_message(
    items: list[dict],
    usd_rate: float = 16200.0,
    page: int = 1,
    total_pages: int = 1,
) -> str:
    """
    Format up to 5 restocked products into a single channel broadcast page.
    NO SUPPLIER INFO is displayed to maintain store confidentiality.
    """
    import math

    page_suffix = f" ({page}/{total_pages})" if total_pages > 1 else ""
    lines = [
        f"📦 <b>UPDATE STOK HEYALK STORE{page_suffix}</b>",
        "",
    ]

    blocks = []
    start_idx = (page - 1) * 5 + 1
    for idx, item in enumerate(items, start=start_idx):
        prod = item["product"]
        diff = int(item.get("diff", 0))
        new_stock = int(item.get("new_stock", getattr(prod, "stock", 0)))
        emoji = prod.emoji or "✨"
        dur = f" • {html.escape(prod.duration)}" if prod.duration else ""
        prod_name = html.escape(prod.name)
        price_idr = int(math.ceil(prod.our_price * usd_rate / 1000.0) * 1000) if prod.our_price > 0 else 0
        idr_str = f"Rp {price_idr:,}".replace(",", ".") if price_idr > 0 else "-"
        diff_str = f"➕ +{diff} stok" if diff > 0 else "⚡ Update stok"

        blocks.append(
            f"<b>{idx}. {emoji} {prod_name}{dur}</b>\n"
            f"{diff_str}  •  📦 Stok: <b>{new_stock}</b>  •  💰 <b>{idr_str}</b>"
        )

    lines.append("<blockquote>" + "\n\n".join(blocks) + "</blockquote>")
    return "\n".join(lines)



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
            OrderStatus.PROCESSING: ("🔄 Processing", "Preparing Account"),
            OrderStatus.PENDING_SUPPLIER_BALANCE: ("⌛ In Processing Queue", "Preparing Account"),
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
            OrderStatus.PROCESSING: ("🔄 Sedang Diproses", "Menyiapkan Akun"),
            OrderStatus.PENDING_SUPPLIER_BALANCE: ("⌛ Dalam Antrian", "Menyiapkan Akun"),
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
                "🔄 <b>PROCESSING ORDER</b>",
                "Payment confirmed! System is preparing your official account/license automatically."
            ),
            OrderStatus.PENDING_SUPPLIER_BALANCE: (
                "⌛ <b>IN PROCESSING QUEUE</b>",
                "Your order is in queue. Our admin team is preparing your account details as fast as possible."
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
                "🔄 <b>SEDANG DIPROSES SISTEM</b>",
                "Pembayaran telah diverifikasi! Sistem sedang menyiapkan lisensi akun resmi Anda."
            ),
            OrderStatus.PENDING_SUPPLIER_BALANCE: (
                "⌛ <b>DALAM ANTRIAN PEMROSESAN</b>",
                "Pesanan sedang dalam antrian pemrosesan sistem. Tim admin sedang menyiapkan akun pesanan Anda secepat mungkin."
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

