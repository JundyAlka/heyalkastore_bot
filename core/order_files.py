"""
Order Files & Supplier Product Specification Generator.
Generates authentic buyer files (.txt) and internal admin audit recaps.
Uses authentic product specifications and details directly from the supplier database,
eliminating any hardcoded or outdated assumptions.
"""
import html
from datetime import datetime
import re
from typing import Optional, List
import json
from core.models import Order, Product


def clean_supplier_text(raw_text: str) -> str:
    """Clean HTML entities and tags from supplier description for clean .txt rendering."""
    if not raw_text:
        return ""
    text = html.unescape(raw_text)
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</p>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</li>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def extract_product_features_and_terms(product: Optional[Product]) -> str:
    """Extract and format features & terms stored in the product record."""
    if not product:
        return ""

    sections = []

    # Parse features if available
    if product.features:
        try:
            feats = json.loads(product.features) if isinstance(product.features, str) else product.features
            if isinstance(feats, list) and feats:
                clean_feats = [f"• {str(f).strip()}" for f in feats if str(f).strip()]
                if clean_feats:
                    sections.append("FITUR & KEUNGGULAN PRODUK:\n" + "\n".join(clean_feats))
        except Exception:
            pass

    # Parse terms if available
    if product.terms:
        try:
            terms = json.loads(product.terms) if isinstance(product.terms, str) else product.terms
            if isinstance(terms, list) and terms:
                clean_terms = [f"• {str(t).strip()}" for t in terms if str(t).strip()]
                if clean_terms:
                    sections.append("SYARAT & KETENTUAN SUPPLIER:\n" + "\n".join(clean_terms))
        except Exception:
            pass

    return "\n\n".join(sections)


def generate_product_specific_guide(product_name: str, category: str = "",
                                    duration: str = "", supplier_desc: str = "") -> str:
    """
    Backwards-compatible helper returning authentic supplier specifications.
    """
    clean_desc = clean_supplier_text(supplier_desc)
    if clean_desc and len(clean_desc) > 3:
        return (
            f"DETAIL & SPESIFIKASI PRODUK (DARI SUPPLIER):\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{clean_desc}"
        )
    return ""


def build_customer_order_file_text(order: Order, product: Optional[Product] = None,
                                   delivery_data: str = "", wib_time_str: str = None) -> str:
    """
    Build clean, buyer-safe .txt document string.
    Contains NO supplier costs or admin profit margins.
    Uses authentic product specifications and instructions directly from supplier database.
    """
    if not wib_time_str:
        from config.settings import get_wib_now
        wib_time_str = get_wib_now().strftime("%d/%m/%Y %H:%M:%S WIB")

    prod_name = product.display_name() if product else f"Produk #{order.product_id}"
    duration = product.duration if product else ""
    clean_desc = clean_supplier_text(product.description) if product else ""
    extra_specs = extract_product_features_and_terms(product)
    dur_label = duration.strip() if duration else "Sesuai Pesanan"

    clean_creds = delivery_data.strip() if delivery_data else "(Kredensial belum tersedia)"

    lines = [
        "==========================================================",
        "              HEYALK STORE - DETAIL PESANAN ANDA          ",
        "==========================================================",
        f"No. Pesanan     : #ORD-{order.id:06d}",
        f"Waktu Transaksi : {wib_time_str}",
        f"Akun Pembeli    : @{order.customer_username or 'Pelanggan Setia'}",
        f"Produk          : {prod_name}",
        f"Durasi Paket    : {duration or 'Full Term'}",
        f"Jumlah          : {order.quantity} unit",
        f"Metode Bayar    : {order.payment_method.upper()}",
        f"Status          : 🟢 SELESAI / AKTIF",
        "==========================================================",
        "DATA AKUN / KREDENSIAL ASLI (DARI SUPPLIER):",
        "==========================================================\n",
        f"{clean_creds}\n",
        "==========================================================",
    ]

    # Include authentic supplier specifications if present
    if clean_desc and len(clean_desc) > 3 and clean_desc not in ("⚡", "⚡️"):
        lines.append("CATATAN & PANDUAN PENGGUNAAN (DARI SUPPLIER):")
        lines.append("----------------------------------------------------------")
        lines.append(clean_desc)
        lines.append("==========================================================")

    # Professional & safe store footer
    lines.extend([
        "CATATAN PENTING & LAYANAN PELANGGAN:",
        "----------------------------------------------------------",
        "• Harap langsung periksa dan login akun setelah menerima data ini.",
        "• Simpan kredensial ini dengan aman dan jangan sebarkan ke pihak lain.",
        "• Ikuti aturan dan ketentuan produk di atas agar akun tetap awet.",
        "• Jika terdapat kendala saat awal login/aktivasi, silakan hubungi",
        f"  Customer Service dengan menyertakan No. Pesanan (#ORD-{order.id:06d}).",
        "",
        "Terima kasih telah berbelanja di HeyAlk Store!",
        "Official Bot : @heyalkstore_bot | CS Support : @heyalkaaaa",
        "==========================================================",
    ])

    return "\n".join(lines)


def build_admin_order_file_text(order: Order, product: Optional[Product] = None,
                                delivery_data: str = "", wib_time_str: str = None) -> str:
    """
    Build internal admin/seller .txt document string.
    Includes full financial transparency (supplier modal, selling price, net profit).
    """
    if not wib_time_str:
        from config.settings import get_wib_now
        wib_time_str = get_wib_now().strftime("%d/%m/%Y %H:%M:%S WIB")

    prod_name = product.display_name() if product else f"Produk #{order.product_id}"
    supplier_id = order.supplier_id or (product.supplier_id if product else "N/A")
    clean_creds = delivery_data.strip() if delivery_data else "(Kredensial belum tersedia)"

    our_price_idr = int(round(order.our_price * 16300))
    supp_price_idr = int(round(order.supplier_price * 16300))
    profit_idr = int(round(order.profit * 16300))
    margin_pct = ((order.our_price - order.supplier_price) / max(0.01, order.supplier_price)) * 100

    return (
        f"==========================================================\n"
        f"          HEYALK STORE - BUKTI AUDIT PESANAN (SELLER)     \n"
        f"==========================================================\n"
        f"ID Pesanan      : #ORD-{order.id:06d}\n"
        f"Waktu Transaksi : {wib_time_str}\n"
        f"Akun Pembeli    : @{order.customer_username or 'N/A'} (ID: {order.customer_id})\n"
        f"Produk          : {prod_name}\n"
        f"Jumlah          : {order.quantity} unit\n"
        f"Mitra Supplier  : {supplier_id}\n"
        f"Catatan / Sup ID: {order.notes or 'N/A'}\n"
        f"Metode Bayar    : {order.payment_method.upper()}\n"
        f"Status Pesanan  : SELESAI / TERKIRIM (DELIVERED)\n"
        f"----------------------------------------------------------\n"
        f"RINGKASAN FINANSIAL TOKO:\n"
        f"• Harga Jual    : ${order.our_price:.2f} (~Rp {our_price_idr:,})\n"
        f"• Modal HPP     : ${order.supplier_price:.2f} (~Rp {supp_price_idr:,})\n"
        f"• Profit Bersih : +${order.profit:.2f} (~Rp {profit_idr:,}) [Margin {margin_pct:.1f}%]\n"
        f"==========================================================\n"
        f"DATA PRODUK / KREDENSIAL YANG DIKIRIM KE PEMBELI:\n"
        f"==========================================================\n\n"
        f"{clean_creds}\n\n"
        f"==========================================================\n"
        f"Sistem Otomatisasi HeyAlk Store • Multi-Supplier Engine 24/7\n"
        f"==========================================================\n"
    )


async def deliver_manual_credentials(
    db,
    order: Order,
    new_delivery_data: str,
    order_bot=None,
    is_replacement: Optional[bool] = None,
    admin_note: str = ""
) -> tuple[bool, str]:
    """
    Deliver manual credentials or warranty replacement to the customer.
    1. Updates the order in SQLite database (delivery_data, delivered_at, notes, status).
    2. Sends customized notification via order_bot to the customer:
       - If is_replacement: '🔄 PENGGANTIAN AKUN / KLAIM GARANSI SELESAI!'
       - If new delivery: '🎉 PESANAN ANDA TELAH DIKIRIMKAN OLEH ADMIN!'
    3. Attaches clean buyer .txt file (HeyAlkStore_ORD-XXXXXX.txt) with updated credentials.
    Returns (success, status_message).
    """
    import logging
    from aiogram.enums import ParseMode
    from aiogram.types import BufferedInputFile
    from core.models import OrderStatus
    from config.settings import get_wib_now

    logger = logging.getLogger("dropship.delivery")

    if not order:
        return False, "Pesanan tidak ditemukan."

    clean_creds = (new_delivery_data or "").strip()
    if not clean_creds:
        return False, "Kredensial atau data akun tidak boleh kosong."

    if is_replacement is None:
        is_replacement = (order.status == OrderStatus.DELIVERED or bool(order.delivery_data))

    now_wib = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")
    tag = "Garansi / Penggantian Akun" if is_replacement else "Pengiriman Manual Admin"
    if admin_note:
        tag += f" ({admin_note})"
    new_notes = f"{(order.notes or '').strip()} | [{tag} {now_wib}]".strip(" | ")

    # 1. Update order in database
    await db.update_order_status(
        order_id=order.id,
        status=OrderStatus.DELIVERED,
        delivery_data=clean_creds,
        notes=new_notes
    )
    order.delivery_data = clean_creds
    order.status = OrderStatus.DELIVERED
    order.notes = new_notes

    if not is_replacement and order.customer_id:
        try:
            await db.increment_customer_stats(order.customer_id, order.our_price)
        except Exception:
            pass

    # 2. Prepare customer message
    product = await db.get_product(order.product_id)
    prod_name = product.display_name() if product else f"Produk #{order.product_id}"

    cust_sent = False
    if order_bot and order.customer_id:
        if is_replacement:
            cust_text = (
                f"🔄 <b>PENGGANTIAN AKUN / KREDENSIAL BARU</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b> ({order.quantity}x)\n"
                f"🕒 <b>Waktu Pembaruan:</b> <code>{now_wib}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"Data akun / lisensi pesanan Anda telah <b>diperbarui dengan yang baru</b> oleh Admin Toko:\n\n"
                f"🔑 <b>Data Akun / Kredensial Baru Anda:</b>\n"
                f"<blockquote><pre><code>{html.escape(clean_creds)}</code></pre></blockquote>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📁 <i>File dokumen rincian pesanan (.txt) terlampir di bawah ini.</i>\n"
                f"💬 Bantuan teknis: @heyalkaaaa"
            )
            caption = (
                f"📁 <b>File Kredensial Pengganti (#ORD-{order.id:06d})</b>\n"
                f"Data akun baru pengganti telah terlampir."
            )
        else:
            cust_text = (
                f"🎉 <b>PESANAN ANDA TELAH DIKIRIMKAN!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b> ({order.quantity}x)\n"
                f"🕒 <b>Waktu Terkirim:</b> <code>{now_wib}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🔑 <b>Data Akun / Kredensial Asli Anda:</b>\n"
                f"<blockquote><pre><code>{html.escape(clean_creds)}</code></pre></blockquote>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📁 <i>File dokumen pesanan (.txt) terlampir di bawah ini.</i>\n"
                f"💬 Layanan Pelanggan: @heyalkaaaa"
            )
            caption = (
                f"📁 <b>File Detail Pesanan (#ORD-{order.id:06d})</b>\n"
                f"Berisi data akun / kredensial asli dari supplier."
            )

        try:
            await order_bot.send_message(order.customer_id, cust_text, parse_mode=ParseMode.HTML)
            cust_sent = True
        except Exception as e:
            logger.warning(f"Failed to send HTML delivery message to {order.customer_id}: {e}")
            try:
                await order_bot.send_message(order.customer_id, cust_text)
                cust_sent = True
            except Exception as e2:
                logger.error(f"Failed to send delivery message completely: {e2}")

        # Send .txt document attachment
        try:
            file_text = build_customer_order_file_text(
                order=order, product=product, delivery_data=clean_creds, wib_time_str=now_wib
            )
            doc = BufferedInputFile(
                file_text.encode("utf-8"),
                filename=f"HeyAlkStore_ORD-{order.id:06d}.txt"
            )
            await order_bot.send_document(
                order.customer_id,
                document=doc,
                caption=caption,
                parse_mode=ParseMode.HTML
            )
        except Exception as doc_e:
            logger.error(f"Failed to send customer .txt file attachment: {doc_e}")

    result_msg = (
        "Kredensial baru dan file .txt resmi berhasil diteruskan ke pembeli via Store Bot!"
        if cust_sent else
        "Kredensial berhasil diperbarui di database toko (Store Bot belum dapat mengirim pesan langsung ke pembeli)."
    )
    return True, result_msg

