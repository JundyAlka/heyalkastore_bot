"""
Translation module for dropship bot catalog, features, specifications, and UI.
Translates Indonesian text, product features, terms, and descriptions into
clean, professional English e-commerce phrasing.
"""
import re
import html
import unicodedata

# ── 1. Comprehensive Sentence & Phrase Mappings (ID -> EN) ──────────────
# Order matters: longer phrases must be matched before shorter substrings!
PHRASE_RULES = [
    # Box 1: Feature Presets & Highlights
    (r"\b100%\s*Legal\s*&\s*Private:\s*Bergaransi\s*resmi\s*selama\s*masa\s*aktif\b", "100% Legal & Private: Official warranty during active period"),
    (r"\bPengiriman\s*Kilat:\s*Data\s*akun\s*langsung\s*dikirim\s*otomatis(?:\s*sub-detik)?\b", "Instant Delivery: Account credentials sent automatically within seconds"),
    (r"\bPengiriman\s*Kilat:\s*Data\s*akun\s*langsung\s*dikirim\s*otomatis\b", "Instant Delivery: Account credentials sent automatically"),
    (r"\bAkses\s*Global\s*Bebas\s*IP:\s*Tanpa\s*VPN\s*&\s*support\s*multi-device\b", "Global Access: No VPN required & multi-device supported"),
    (r"\bAmanah\s*&\s*Terpercaya:\s*Layanan\s*bantuan\s*(?:customer\s*)?support\s*24/7\b", "Trusted & Reliable: 24/7 dedicated customer support"),
    (r"\bBergaransi\s*resmi\s*selama\s*masa\s*aktif\b", "Official warranty during active period"),
    (r"\bBergaransi\s*penuh\s*selama\s*masa\s*aktif\b", "Full warranty during active period"),
    (r"\bBergaransi\s*sesuai\s*ketentuan\s*penggunaan\b", "Guaranteed under terms of service"),

    # Main / Home Dashboard Translations
    (r"\bAmanah\s*•\s*🛡️\s*Terpercaya\s*•\s*⚡\s*Cepat\s*&\s*(?:amp;\s*)?Instan\b", "Trusted • 🛡️ Reliable • ⚡ Fast & Instant"),
    (r"\bAmanah\s*•\s*Terpercaya\s*•\s*Cepat\s*&\s*(?:amp;\s*)?Instan\b", "Trusted • Reliable • Fast & Instant"),
    (r"\bPusat\s*Akun\s*&\s*(?:Produk|Lisensi)\s*Digital\s*Premium\s*Terlengkap\s*24/7:?\b", "Your #1 Trusted Destination for Premium Digital Accounts 24/7:"),
    (r"\bGaransi\s*Aktivasi\s*&\s*(?:amp;\s*)?Pengiriman\s*Otomatis\s*Instan\s*24/7!?\b", "Active Warranty & 24/7 Automated Instant Delivery!"),
    (r"\bGaransi\s*Resmi\s*Aktif\s*&\s*(?:amp;\s*)?Pengiriman\s*Otomatis\s*Instan\s*24/7!?\b", "Official Active Warranty & 24/7 Automated Instant Delivery!"),
    (r"\bLayanan\s*Non-Stop\s*24\s*Jam\s*Siap\s*Melayani\s*Transaksi\s*Anda\.?\b", "Non-Stop 24/7 Automated Dispatch Ready."),
    (r"\bSilakan\s*pilih\s*menu\s*di\s*bawah\s*untuk\s*berbelanja\s*atau\s*kelola\s*akun\s*Anda:?\b", "Choose a menu below to start shopping or manage your account:"),
    (r"\bSilakan\s*pilih\s*kategori\s*di\s*atas\s*atau\s*klik\s*produk\s*di\s*bawah\s*untuk\s*melihat\s*rincian\s*&\s*diskon\s*grosir:?\b", "Select a category above or click a product below to view details & wholesale discounts:"),

    # Box 2: Specifications & Detail Bullets
    (r"\bAktivasi\s*instan\s*langsung\s*aktif\s*di\s*akun\s*pribadi\s*Anda\b", "Instant activation directly on your personal account"),
    (r"\bAkses\s*penuh\s*fitur\s*Pro\s*(?:/\s*Premium\s*)?tanpa\s*batasan\b", "Full access to Pro / Premium features without limits"),
    (r"\bAkses\s*penuh\s*fitur\s*Pro\s*tanpa\s*batasan\b", "Full access to Pro features without limits"),
    (r"\bAkses\s*penuh\s*fitur\s*Premium\s*tanpa\s*batasan\b", "Full access to Premium features without limits"),
    (r"\bAktivasi\s*instan\s*via\s*tautan\s*resmi\b", "Instant activation via official invite link"),
    (r"\bAktivasi\s*instan\s*via\s*link\s*resmi\b", "Instant activation via official invite link"),
    (r"\bTanpa\s*kartu\s*kredit\s*atau\s*verifikasi\s*rumit\b", "No credit card or complicated verification required"),
    (r"\bTanpa\s*kartu\s*kredit\b", "No credit card required"),
    (r"\bMendukung\s*semua\s*perangkat\s*\(HP,\s*Tablet,\s*PC\)\b", "Supports all devices (Mobile, Tablet, PC)"),
    (r"\bMendukung\s*semua\s*perangkat\b", "Supports all devices"),
    (r"\bGaransi\s*replace\s*jika\s*terjadi\s*kendala\b", "Full replacement warranty if issues occur"),
    (r"\bGaransi\s*ganti\s*baru\s*jika\s*terjadi\s*kendala\b", "Free replacement warranty if issues occur"),
    (r"\bBebas\s*login\s*di\s*berbagai\s*perangkat\b", "Freely log in across multiple devices"),
    (r"\bBebas\s*login\s*semua\s*perangkat\b", "Login supported on all devices"),
    (r"\bRedeem\s*langsung\s*di\s*akun\s*Google\s*Anda\b", "Redeem directly on your Google account"),
    (r"\bAkses\s*model\s*Gemini\s*Pro\s*terbaru\b", "Access the latest Gemini Pro models"),
    (r"\bKualitas\s*tinggi,\s*dapat\s*Anda\s*simpan\b", "High quality, full private access"),
    (r"\bHarap\s*klaim\s*(?:/\s*redeem\s*)?dalam\s*24\s*jam\b", "Must be redeemed within 24 hours of purchase"),
    (r"\bHarap\s*klaim\s*dalam\s*24\s*jam\b", "Must be redeemed within 24 hours"),
    (r"\bData\s*akun\s*langsung\s*dikirim\s*otomatis\b", "Account credentials sent automatically"),
    (r"\bData\s*akun\s*dikirim\s*otomatis\s*via\s*bot\s*segera\s*setelah\s*pembayaran\b", "Account credentials delivered automatically via bot right after payment"),
    (r"\bSilakan\s*klik\s*link\s*berikut\s*untuk\s*join\b", "Please click the following link to join"),
    (r"\bData\s*akun\s*dikirim\s*otomatis\s*ke\s*Telegram\s*Anda\s*segera\s*setelah\s*pembayaran\s*diverifikasi\.?", "Account details sent automatically to this chat right after payment verification."),
    (r"\bDapatkan\s*notifikasi\s*otomatis\s*saat\s*produk\s*ini\s*restock\s*kembali\.?", "Get notified automatically when this product restocks."),

    # Key terms & phrases
    (r"\bPengiriman\s*Kilat\b", "Instant Delivery"),
    (r"\bPengiriman\s*Otomatis\b", "Automated Delivery"),
    (r"\bBergaransi\s*Penuh\b", "Full Warranty Guaranteed"),
    (r"\bBergaransi\s*Resmi\b", "Official Warranty"),
    (r"\bGaransi\s*Resmi\b", "Official Warranty"),
    (r"\bGaransi\s*Penuh\b", "Full Warranty"),
    (r"\bGaransi\s*Replace\b", "Replacement Warranty"),
    (r"\bGaransi\s*Ganti\s*Baru\b", "Free Replacement Warranty"),
    (r"\bBebas\s*VPN\s*/\s*Multi-Device\b", "No VPN Required / Multi-Device"),
    (r"\bBebas\s*VPN\b", "No VPN Required"),
    (r"\bTanpa\s*VPN\s*&\s*support\s*multi-device\b", "No VPN required & multi-device supported"),
    (r"\bTanpa\s*VPN\b", "No VPN Required"),
    (r"\bAkses\s*Global\s*Bebas\s*IP\b", "Global Access (Any IP)"),
    (r"\bAmanah\s*&\s*Terpercaya\b", "Trusted & Reliable"),
    (r"\bAktivasi\s*Instan\b", "Instant Activation"),
    (r"\bAktivasi\s*Cepat\b", "Fast Activation"),
    (r"\bAkun\s*Pribadi\b", "Personal Account"),
    (r"\bAkun\s*Baru\b", "New Account"),
    (r"\bAkun\s*Sharing\b", "Shared Account"),
    (r"\bAkun\s*Bersama\b", "Shared Account"),
    (r"\bAkun\s*Private\b", "Private Account"),
    (r"\bTanpa\s*Kartu\s*Kredit\b", "No Credit Card Required"),
    (r"\bBebas\s*Ganti\s*Password\b", "Change Password Allowed"),
    (r"\bSelama\s*Masa\s*Aktif\b", "During Active Period"),
    (r"\bMasa\s*Aktif\b", "Active Period"),
    (r"\bTanpa\s*Batasan\b", "Unlimited / No Limits"),
    (r"\bTanpa\s*Batas\s*Kuota\b", "Unlimited Data / Quota"),
    (r"\bSemua\s*Perangkat\b", "All Devices"),
    (r"\bSiap\s*Pakai\b", "Ready to Use"),
    (r"\bStok\s*Terbatas\b", "Limited Stock"),
    (r"\bStok\s*Ready\b", "Stock Ready"),
    (r"\bStok\s*Habis\b", "Out of Stock"),
    (r"\bKlaim\s*Garansi\b", "Warranty Claim"),
    (r"\bHubungi\s*admin\s*jika\s*ada\s*kendala\b", "Contact admin if any issues occur"),
    (r"\bBeli\s*Sekarang\b", "Buy Now"),
    (r"\bMenu\s*Utama\b", "Main Menu"),
    (r"\bKembali\s*ke\s*Katalog\b", "Back to Catalog"),

    # Durations & Numbers
    (r"(\d+)\s*Bulan\b", lambda m: f"{m.group(1)} Month" if m.group(1) == "1" else f"{m.group(1)} Months"),
    (r"(\d+)\s*Tahun\b", lambda m: f"{m.group(1)} Year" if m.group(1) == "1" else f"{m.group(1)} Years"),
    (r"(\d+)\s*Hari\b", lambda m: f"{m.group(1)} Day" if m.group(1) == "1" else f"{m.group(1)} Days"),
    (r"(\d+)\s*Minggu\b", lambda m: f"{m.group(1)} Week" if m.group(1) == "1" else f"{m.group(1)} Weeks"),
    (r"(\d+)\s*Pekan\b", lambda m: f"{m.group(1)} Week" if m.group(1) == "1" else f"{m.group(1)} Weeks"),
    (r"(\d+)\s*Jam\b", lambda m: f"{m.group(1)} Hour" if m.group(1) == "1" else f"{m.group(1)} Hours"),
    (r"\bPermanen\b", "Lifetime"),
    (r"\bSelamanya\b", "Lifetime"),
    (r"\bFull\s*Term\b", "Full Term"),
]


def translate_to_en(text: str) -> str:
    """Translate Indonesian phrase/sentence to clean English."""
    if not text:
        return ""
    res = text
    for pattern, repl in PHRASE_RULES:
        if callable(repl):
            res = re.sub(pattern, repl, res, flags=re.IGNORECASE)
        else:
            res = re.sub(pattern, repl, res, flags=re.IGNORECASE)
    return res


def translate_text(text: str, lang: str = "id") -> str:
    """Translate text if target language is English, else return original."""
    if not text or lang != "en":
        return text
    return translate_to_en(text)


def translate_duration(duration: str, lang: str = "id") -> str:
    """Translate duration string (e.g. '1 Bulan' -> '1 Month')."""
    if not duration or lang != "en":
        return duration or ""
    return translate_to_en(duration)


def translate_product_name(name: str, lang: str = "id") -> str:
    """Translate Indonesian terms in product title (e.g. '3 Bulan', 'Akun Baru')."""
    if not name or lang != "en":
        return name or ""
    return translate_to_en(name)


def translate_feature_line(line: str, lang: str = "id") -> str:
    """Translate a single feature line, preserving emojis and HTML formatting."""
    if not line or lang != "en":
        return line or ""
    return translate_to_en(line)


def translate_description_line(line: str, lang: str = "id") -> str:
    """Translate a single bullet description line, preserving bullet symbols and emojis."""
    if not line or lang != "en":
        return line or ""
    return translate_to_en(line)


def translate_description(desc: str, lang: str = "id") -> str:
    """Translate multi-line description, processing line-by-line."""
    if not desc or lang != "en":
        return desc or ""
    lines = desc.split("\n")
    translated = [translate_description_line(l, lang="en") for l in lines]
    return "\n".join(translated)


def translate_category(category: str, lang: str = "id") -> str:
    """Translate category name to English."""
    if not category or lang != "en":
        return category or ""
    mapping = {
        "Akun AI & Tools": "AI & Tools Accounts",
        "AI Tools": "AI Tools",
        "API & Tokens": "API & Tokens",
        "Streaming": "Streaming",
        "Design": "Design",
        "Desain": "Design",
        "VPN & Network": "VPN & Network",
        "VPN": "VPN",
        "Productivity": "Productivity",
        "Produktivitas": "Productivity",
        "Education": "Education",
        "Edukasi": "Education",
        "Premium Digital": "Premium Digital",
    }
    return mapping.get(category, category)

