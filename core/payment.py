"""
Payment Gateway & Methods Service
Handles QRIS (dynamic/static EMVCo), DANA Bisnis, and Bank Transfer with USD/IDR conversion.
Includes EMVCo TLV parser/builder and notification text parser for DANA Bisnis auto-webhook.
"""
import io
import re
import urllib.parse
from typing import Optional

# Official DANA Bisnis QRIS string for heyalkstore, Konter (NMID: ID1026628779013)
DEFAULT_DANA_QRIS = "00020101021126570011ID.DANA.WWW011893600915303655626402090365562640303UMI51440014ID.CO.QRIS.WWW0215ID10266287790130303UMI5204481453033605802ID5919heyalkstore, Konter6009Purworejo61055426563041589"


def calculate_crc16(payload: str) -> str:
    """Calculate CRC16 CCITT (0xFFFF polynomial 0x1021) for EMVCo QRIS."""
    crc = 0xFFFF
    for c in payload.encode('utf-8'):
        crc ^= (c << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def parse_emvco_tlv(raw: str) -> list[tuple[str, str]]:
    """Parse EMVCo string into list of (tag, value). Safe against sub-string collisions."""
    items = []
    i = 0
    while i < len(raw):
        if i + 4 > len(raw):
            break
        tag = raw[i:i+2]
        try:
            length = int(raw[i+2:i+4])
        except ValueError:
            break
        val = raw[i+4:i+4+length]
        items.append((tag, val))
        i += 4 + length
    return items


def build_emvco_tlv(items: list[tuple[str, str]]) -> str:
    """Build EMVCo string from list of (tag, value)."""
    res = []
    for tag, val in items:
        v_bytes = val.encode('utf-8')
        res.append(f"{tag}{len(v_bytes):02d}{val}")
    return "".join(res)


def inject_dynamic_qris_amount(qris_base: str, amount_idr: int) -> str:
    """
    Injects dynamic amount into an EMVCo QRIS string using full TLV parsing.
    Tag 01: Set to 12 (Dynamic QR)
    Tag 54: Transaction Amount
    Tag 63: Recalculated CRC16 CCITT
    Preserves all merchant details and postal codes (e.g. 54265).
    """
    clean_qris = qris_base.strip() if qris_base else ""
    if not clean_qris:
        clean_qris = DEFAULT_DANA_QRIS

    tags = parse_emvco_tlv(clean_qris)
    if not tags:
        # Fallback to default DANA QRIS if parsing failed
        tags = parse_emvco_tlv(DEFAULT_DANA_QRIS)

    amt_str = str(int(amount_idr))
    new_tags = []
    tag_54_added = False

    for t, v in tags:
        if t == "01":
            new_tags.append(("01", "12"))  # 12 = Dynamic initiation
        elif t == "54":
            continue  # remove old amount tag to replace
        elif t == "63":
            continue  # strip old CRC
        else:
            if t == "58" and not tag_54_added:
                new_tags.append(("54", amt_str))
                tag_54_added = True
            new_tags.append((t, v))

    if not tag_54_added:
        new_tags.append(("54", amt_str))

    body = build_emvco_tlv(new_tags)
    payload_to_sign = body + "6304"
    crc = calculate_crc16(payload_to_sign)
    return payload_to_sign + crc


def generate_qris_png_bytes(qris_content: str) -> Optional[bytes]:
    """Generate crisp PNG image bytes in-memory for instant Telegram photo sending."""
    try:
        import qrcode
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=3,
        )
        qr.add_data(qris_content)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:
        return None


def get_qris_qr_image_url(qris_content: str) -> str:
    """Generate public QR image URL via standard QR server (fallback)."""
    encoded = urllib.parse.quote(qris_content)
    return f"https://api.qrserver.com/v1/create-qr-code/?size=340x340&margin=10&data={encoded}"


def usd_to_idr(usd_amount: float, rate: float = 16200.0) -> int:
    """Convert USD price to Indonesian Rupiah rounded to nearest 100."""
    raw = round(usd_amount * rate)
    return int((raw + 50) // 100 * 100)


def extract_payment_amount_from_text(text: str) -> Optional[int]:
    """
    Extracts transaction amount in IDR from notification push text
    received from DANA Bisnis, banking apps, or SMS forwarders.
    Handles formats: 'Rp 25.147', 'Rp. 25.147', 'Rp25147', 'sebesar Rp 25.147', etc.
    """
    if not text:
        return None
    patterns = [
        r"sebesar\s+Rp\.?\s*([\d\.,]+)",
        r"Rp\.?\s*([\d\.,]+)",
        r"IDR\s*([\d\.,]+)",
        r"diterima\s+Rp\.?\s*([\d\.,]+)",
        r"nominal\s+Rp\.?\s*([\d\.,]+)",
        r"([\d\.,]+)\s*dari\s+heyalk",
    ]
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            clean = m.group(1).replace(".", "").replace(",", "").strip()
            if clean.isdigit():
                val = int(clean)
                if val >= 500:  # Valid minimum transaction
                    return val
    return None
