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
    (r"\bAmanah\s*&(?:amp;)?\s*Terpercaya:?(?:\s*</b>)?\s*Layanan\s*bantuan\s*(?:customer\s*)?support\s*24/7\b", "Trusted & Reliable:</b> 24/7 dedicated customer support"),
    (r"\bPre-Order\s*\(PO\s*1\s*[-–]\s*3\s*Hari\)(?:\s*:\s*</b>|\s*</b>\s*:?|\s*:)?\s*Diproses\s*(?:secara\s*)?manual\s*oleh\s*admin(?:\s*(?:setelah\s*(?:pembayaran\s*terverifikasi|order\s*masuk)))?", "Pre-Order (PO 1-3 Days):</b> Processed manually by Admin after payment verification"),
    (r"\bPO\s*1\s*[-–]\s*3\s*Hari\s*\(Pre-Order,\s*dikirim\s*setelah\s*diproses\s*admin\)", "Pre-Order 1-3 Days (processed and delivered manually by admin)"),
    (r"\bPO\s*1\s*[-–]\s*3\s*Hari\b", "Pre-Order 1-3 Days"),
    (r"\bAkun\s*Private(?:\s*:\s*</b>|\s*</b>\s*:?|\s*:)?\s*Akses\s*akun\s*pribadi\s*\(Format\s*:\s*Email\s*[—–-]+\s*Pass\s*[—–-]+\s*2FA\)", "Private Account:</b> Personal account access (Format: Email—Pass—2FA)"),
    (r"\bGaransi\s*Cek\s*Awal(?:\s*:\s*</b>|\s*</b>\s*:?|\s*:)?\s*Garansi\s*10\s*menit\s*saat\s*produk\s*terkirim\.?", "Initial Check Guarantee:</b> 10-minute verification warranty upon delivery"),
    (r"\bAkun\s*Private\s*Penuh:\s*Bukan\s*akun\s*sharing,\s*akses\s*pribadi\b", "Full Private Account: Not a shared account, private access"),
    (r"\bGaransi\s*Login\s*Awal:\s*Garansi\s*10\s*menit\s*saat\s*produk\s*terkirim\b", "Initial Login Guarantee: 10-minute check warranty upon delivery"),
    (r"\bDiproses\s*manual\s*oleh\s*Admin\s*setelah\s*pembayaran\s*terverifikasi\b", "Processed manually by Admin after payment verification"),
    (r"\bAkses\s*akun\s*pribadi\b", "Personal account access"),
    (r"\bGaransi\s*Cek\s*Awal\b", "Initial Check Guarantee"),
    (r"\bLayanan\s*bantuan\s*(?:customer\s*)?support\s*24/7\b", "24/7 dedicated customer support"),
    (r"\bBergaransi\s*resmi\s*selama\s*masa\s*aktif\b", "Official warranty during active period"),
    (r"\bBergaransi\s*penuh\s*selama\s*masa\s*aktif\b", "Full warranty during active period"),
    (r"\bBergaransi\s*sesuai\s*ketentuan\s*penggunaan\b", "Guaranteed under terms of service"),
    (r"\bProduk\s*ini\s*tidak\s*memilki\s*garansi\b", "This product does not include an ongoing warranty"),
    (r"\bProduk\s*ini\s*tidak\s*memiliki\s*garansi\b", "This product does not include an ongoing warranty"),
    (r"\bBENEFIT\s*CHATGPT\s*PLUS\b", "CHATGPT PLUS BENEFITS"),
    (r"\bHarap\s*segera\s*ubah\s*pass/2fa\s*jika\s*memungkinkan\.?", "Please change password/2FA immediately if possible."),
    (r"\bIngat,\s*seller\s*(?:ini\s*)?tidak\s*memegang\s*email\.?", "Note: seller does not retain email access."),
    (r"\bSeller\s*tidak\s*memegang\s*email\.?", "Seller does not hold email access."),
    (r"\bTidak\s*ada\s*garansi\s*jika\s*kena\s*banned\s*/\s*hack\s*/\s*lain2nya\.?", "No warranty in case of ban, hack, or other account issues."),
    (r"\bGaransi\s*hanya\s*10\s*menit\s*saat\s*produk\s*terkirim\.?", "Warranty is valid only for 10 minutes upon delivery."),
    (r"\bFormat\s*pengiriman\s*:?\s*Email\s*[—–-]+\s*pass\s*[—–-]+\s*2fa\b", "Delivery format: Email — Pass — 2FA"),
    (r"\bAkses\s*Model\s*AI\s*Premium\s*[–—-]\s*Pilihan\s*model\s*AI\s*lebih\s*lengkap\s*dengan\s*kemampuan\s*reasoning\s*tingkat\s*lanjut\.?", "Premium AI Model Access — Complete selection of models with advanced reasoning"),
    (r"\bLimit\s*Penggunaan\s*Lebih\s*Besar\s*[–—-]\s*Kuota\s*chat\s*dan\s*fitur\s*lebih\s*tinggi\s*dibandingkan\s*versi\s*Free\.?", "Higher Usage Limits — Higher message & feature quotas compared to Free"),
    (r"\bImage\s*Generation\s*[–—-]\s*Membuat\s*gambar,\s*ilustrasi,\s*poster,\s*dan\s*desain\s*menggunakan\s*AI\.?", "Image Generation — Create images, illustrations, posters, and AI designs"),
    (r"\bUpload\s*&\s*(?:amp;\s*)?Analyze\s*Files\s*[–—-]\s*Membaca\s*dan\s*menganalisis\s*PDF,\s*Word,\s*Excel,\s*serta\s*dokumen\s*lainnya\.?", "Upload & Analyze Files — Read and analyze PDF, Word, Excel, and other documents"),
    (r"\bDeep\s*Research\s*[–—-]\s*Melakukan\s*riset\s*mendalam\s*dengan\s*bantuan\s*AI\.?", "Deep Research — Conduct in-depth AI-assisted research"),
    (r"\bAdvanced\s*Data\s*Analysis\s*[–—-]\s*Mengolah\s*data,\s*membuat\s*grafik,\s*tabel,\s*dan\s*analisis\s*kompleks\.?", "Advanced Data Analysis — Process data, charts, tables, and complex analytics"),
    (r"\bAdvanced\s*Coding\s*[–—-]\s*Membantu\s*pemrograman,\s*debugging,\s*dan\s*pengembangan\s*aplikasi\.?", "Advanced Coding — Assist with programming, debugging, and app development"),
    (r"\bVoice\s*Conversation\s*[–—-]\s*Berinteraksi\s*dengan\s*ChatGPT\s*melalui\s*percakapan\s*suara\.?", "Voice Conversation — Interact with ChatGPT via natural voice conversations"),
    (r"\bWeb\s*Search\s*[–—-]\s*Mencari\s*informasi\s*terbaru\s*dari\s*internet\.?", "Web Search — Search real-time up-to-date information from the internet"),
    (r"\bCustom\s*GPTs\s*&\s*(?:amp;\s*)?Projects\s*[–—-]\s*Membuat\s*asisten\s*AI\s*khusus\s*dan\s*mengelola\s*pekerjaan\s*dalam\s*proyek\.?", "Custom GPTs & Projects — Build custom AI assistants and organize project workflows"),
    (r"\bFaster\s*Response\s*[–—-]\s*Respons\s*lebih\s*cepat\s*dengan\s*akses\s*prioritas\s*saat\s*trafik\s*tinggi\.?", "Faster Response — Priority access and faster replies during peak traffic"),
    (r"\bWriting\s*&\s*(?:amp;\s*)?Productivity\s*[–—-]\s*Membantu\s*membuat\s*artikel,\s*tugas,\s*presentasi,\s*email,\s*dan\s*konten\.?", "Writing & Productivity — Draft articles, assignments, presentations, emails, and content"),
    (r"\bLebih\s*Powerful,\s*Lebih\s*Produktif,\s*Lebih\s*Fleksibel!?", "More Powerful, More Productive, More Flexible!"),

    # Main / Home Dashboard Translations
    (r"\bAmanah\s*•\s*🛡️\s*Terpercaya\s*•\s*⚡\s*Cepat\s*&\s*(?:amp;\s*)?Instan\b", "Trusted • 🛡️ Reliable • ⚡ Fast & Instant"),
    (r"\bAmanah\s*•\s*Terpercaya\s*•\s*Cepat\s*&\s*(?:amp;\s*)?Instan\b", "Trusted • Reliable • Fast & Instant"),
    (r"⚡\s*<b>\s*Cepat\s*&\s*(?:amp;\s*)?Instan\s*•\s*🛡️\s*Terpercaya\s*</b>", "💎 <b>Trusted • 🛡️ Reliable • ⚡ Fast & Instant</b>"),
    (r"\bCepat\s*&\s*(?:amp;\s*)?Instan\s*•\s*🛡️\s*Terpercaya\b", "Trusted • 🛡️ Reliable • ⚡ Fast & Instant"),
    (r"\bCepat\s*&\s*(?:amp;\s*)?Instan\s*•\s*Terpercaya\b", "Trusted • Reliable • Fast & Instant"),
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


def translate_text(text: str, lang: str = "en") -> str:
    """Translate text if target language is English, else return original."""
    if not text or lang != "en":
        return text
    return translate_to_en(text)


def translate_duration(duration: str, lang: str = "en") -> str:
    """Translate duration string (e.g. '1 Bulan' -> '1 Month')."""
    if not duration or lang != "en":
        return duration or ""
    return translate_to_en(duration)


def translate_product_name(name: str, lang: str = "en") -> str:
    """Translate Indonesian terms in product title (e.g. '3 Bulan', 'Akun Baru')."""
    if not name or lang != "en":
        return name or ""
    return translate_to_en(name)


def translate_feature_line(line: str, lang: str = "en") -> str:
    """Translate a single feature line, preserving emojis and HTML formatting."""
    if not line or lang != "en":
        return line or ""
    return translate_to_en(line)


def translate_description_line(line: str, lang: str = "en") -> str:
    """Translate a single bullet description line, preserving bullet symbols and emojis."""
    if not line or lang != "en":
        return line or ""
    return translate_to_en(line)


def translate_description(desc: str, lang: str = "en") -> str:
    """Translate multi-line description, processing line-by-line."""
    if not desc or lang != "en":
        return desc or ""
    lines = desc.split("\n")
    translated = [translate_description_line(l, lang="en") for l in lines]
    return "\n".join(translated)


def translate_category(category: str, lang: str = "en") -> str:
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


# ── 2. Foreign (Vietnamese / Thai / Typo) Product Name Normalizer ─────────
_FOREIGN_NAME_EXACT: list[tuple[str, str]] = [
    (r"\bTăng\s+10\.?000\s+Fl?ollow\s+Facebook\s*[-–]?\s*Page\b", "Facebook Page +10,000 Followers"),
    (r"\bTích\s+xanh\s+Page\s+Facebook\s+Mới\b", "Facebook Page Blue Verified Badge (New)"),
    (r"\bXo[aá]\s+Tài\s+Khoản\s+Faceb+ook\b", "Facebook Account Deletion Service"),
    (r"\bSlot\s+ChatGPT\s+Business\s+1\s*m(?:onth)?\s+Chính\s+Chủ\b", "ChatGPT Business 1M (Own Account Slot)"),
    (r"\bChatGPT\s+Plus\s+1\s*Months?\s+Cấp\s+Sẵn\b", "ChatGPT Plus 1M (Ready Account)"),
    (r"\bFam\s+Gemini\s+Pro\s+18\s*m(?:onths?)?\s+hàng\s+jio\s+5TB\s+bh1thangs\b", "Gemini Pro Family 18M 5TB (1M Warranty)"),
    (r"\bNotion\s+Business\s+3\s*m(?:onths?)?\s+Chính\s+Chủ\b", "Notion Business 3M (Own Account)"),
    (r"\bElsa\s+Pro\s+Chính\s+Chủ\s+1\s*(?:Year|Năm)\s*Bhf\b", "ELSA Pro 1 Year (Own Account · FW)"),
    (r"\bElsa\s+Premium\s+Chính\s+Chủ\s+1\s*(?:Year|Năm)\s*Bhf\b", "ELSA Premium 1 Year (Own Account · FW)"),
    (r"\bElevenLabs\s+Creator\s+3\s*m(?:onths?)?\s+131k\s+Crd\s+Đã\s+Pay\s+kbh\b", "ElevenLabs Creator 3M 131K Credits (Paid · NW)"),
    (r"\bSlot\s+Canva\s+Edu\s+12\s*(?:Months?|Tháng)\b", "Canva Edu 12M Slot"),
    (r"\bSlot\s+Canva\s+Pro\s+1\s*(?:Year|Năm)\b", "Canva Pro 1 Year Slot"),
    (r"\bSlot\s+Microsoft\s+365\s+Premium\s+1Y\s+BHF\b", "Microsoft 365 Premium 1 Year Slot (FW)"),
]

_FOREIGN_PHRASE_RULES: list[tuple[str, object]] = [
    (r"\bMicrosotf\b", "Microsoft"),
    (r"\bElenvenlabs\b", "ElevenLabs"),
    (r"\bFacebbook\b", "Facebook"),
    (r"\bFlollow\b", "Followers"),
    (r"\bPreplexity\b", "Perplexity"),
    (r"\b(\d+)\s*Tháng\b", lambda m: f"{m.group(1)} Month" if m.group(1) == "1" else f"{m.group(1)} Months"),
    (r"\b(\d+)\s*Năm\b", lambda m: f"{m.group(1)} Year" if m.group(1) == "1" else f"{m.group(1)} Years"),
    (r"\b(\d+)\s*Ngày\b", lambda m: f"{m.group(1)} Day" if m.group(1) == "1" else f"{m.group(1)} Days"),
    (r"\b(\d+)month\b", lambda m: f"{m.group(1)} Month" if m.group(1) == "1" else f"{m.group(1)} Months"),
    (r"\bChính\s+Chủ\b", "(Own Account)"),
    (r"\bCấp\s+Sẵn\b", "(Ready Account)"),
    (r"\bĐã\s+Pay\b", "(Paid)"),
    (r"\bTăng\b", "Boost"),
    (r"\bTích\s+xanh\b", "Blue Verified Badge"),
    (r"\bXo[aá]\s+Tài\s+Khoản\b", "Delete Account"),
    (r"\bTài\s+Khoản\b", "Account"),
    (r"\bMới\b", "New"),
    (r"\bbh1thangs\b", "1M Warranty"),
    (r"\bBhf\b", "FW"),
    (r"\bkbh\b", "NW"),
    (r"\bVĩnh\s+Viễn\b", "Lifetime"),
    (r"\bGói\b", "Plan"),
    (r"\bNâng\s+Cấp\b", "Upgrade"),
    (r"\bGia\s+Hạn\b", "Renewal"),
    (r"\bBảo\s+Hành\b", "Warranty"),
    (r"\bfull\s+warentry\b", "Full Warranty"),
]


def _has_non_ascii_letters(text: str) -> bool:
    """Return True when text contains foreign alphabetic characters (e.g. Vietnamese diacritics or Thai)."""
    for ch in text or "":
        if ord(ch) > 127 and unicodedata.category(ch).startswith("L"):
            return True
    return False


def normalize_foreign_product_name(raw_name: str) -> str:
    """Fix supplier typos and translate common Vietnamese product terms into clean English titles."""
    name = (raw_name or "").strip()
    if not name:
        return "Digital Product"

    for pat, repl in _FOREIGN_NAME_EXACT:
        name = re.sub(pat, repl, name, flags=re.IGNORECASE)

    for pat, repl in _FOREIGN_PHRASE_RULES:
        name = re.sub(pat, repl, name, flags=re.IGNORECASE)

    # Collapse redundant brackets like "(Ready Account) (W25D)" -> "(Ready Account · W25D)"
    name = re.sub(r"\)\s*\(", " · ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


_ONLINE_NAME_CACHE: dict[str, str] = {}


async def async_normalize_foreign_product_name(raw_name: str, use_web_fallback: bool = True) -> str:
    """
    Normalize supplier product name to clean English.
    If non-ASCII foreign script (Vietnamese/Thai/etc.) remains after rule-based mapping,
    optionally queries Google Translate public HTTP API with strict caching & short timeout.
    """
    cleaned = normalize_foreign_product_name(raw_name)
    if not use_web_fallback or not _has_non_ascii_letters(cleaned):
        return cleaned

    if cleaned in _ONLINE_NAME_CACHE:
        return _ONLINE_NAME_CACHE[cleaned]

    try:
        import urllib.parse
        import aiohttp
        q = urllib.parse.quote(cleaned)
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=en&dt=t&q={q}"
        timeout = aiohttp.ClientTimeout(total=3.5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers={"User-Agent": "Mozilla/5.0"}) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    if isinstance(data, list) and data and isinstance(data[0], list):
                        translated = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0])
                        translated = re.sub(r"\s+", " ", translated).strip()
                        if translated:
                            _ONLINE_NAME_CACHE[cleaned] = translated
                            return translated
    except Exception:
        pass

    return cleaned

