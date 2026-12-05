<div align="center">
  <h1>🤖 HeyAlkaStore Bot</h1>

  <p>
    <strong>Ekosistem Otomasi Toko Digital Telegram &amp; Multi-Supplier Dropship 24/7</strong><br />
    <em>Sistem Dual-Bot Telegram (Order Bot &amp; Admin/Stock Bot) yang terintegrasi dengan Smart Supplier Router, Auto-Buyer &amp; Auto-Delivery, Lead Magnet Promo Canva Pro, Canva Sync Bot, serta Web Dashboard Live.</em>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
    <img src="https://img.shields.io/badge/aiogram-3.x_Async-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white" alt="aiogram 3" />
    <img src="https://img.shields.io/badge/Telethon-Userbot_Engine-0088CC?style=for-the-badge&logo=telegram&logoColor=white" alt="Telethon" />
    <img src="https://img.shields.io/badge/aiohttp-Web_Dashboard-2C5BB4?style=for-the-badge&logo=aiohttp&logoColor=white" alt="aiohttp Dashboard" />
    <img src="https://img.shields.io/badge/SQLite-Async_Database-003B57?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite" />
    <img src="https://img.shields.io/badge/Canva_Sync-Auto_Invite-00C4CC?style=for-the-badge&logo=canva&logoColor=white" alt="Canva Sync Bot" />
  </p>
</div>

---

## Mengapa HeyAlkaStore Bot Dibangun?

Mengelola toko produk digital secara manual dari banyak supplier sering kali lambat, rawan kehabisan stok tanpa sadar, dan menyulitkan pemantauan pelanggan baru. **HeyAlkaStore Bot** dirancang sebagai mesin otomasi terpadu yang menghubungkan pelanggan, channel toko, dan banyak supplier dalam satu alur yang cepat dan transparan:

| Keunggulan Utama | Dampak Nyata bagi Operasional Toko |
| :--- | :--- |
| 🤖 **Arsitektur Dual-Bot Terpisah** | Memisahkan **Order Bot** (`@heyalkstore_bot`) khusus pelanggan dengan **Bot Utama / Admin** (`stock_bot`) untuk notifikasi order, stok, dan aktivitas member secara real-time. |
| ⚡ **Smart Router &amp; Auto-Buyer 24/7** | Memilih supplier terbaik secara otomatis, memproses pembelian via API/Userbot, dan mengirimkan akun/produk ke pembeli secara instan tanpa campur tangan admin. |
| 🎁 **Lead Magnet Canva Pro &amp; Channel Gate** | Mendukung sistem wajib gabung channel (*Force-Join*), klaim promo **Canva Pro Gratis**, dan **notifikasi instan** ke Bot Utama setiap kali ada member baru gabung channel atau klaim promo. |
| 🔄 **Terintegrasi Canva Sync Bot** | Modul `canva-sync-bot/` membantu sinkronisasi dan pembaruan link invite tim Canva Pro secara otomatis langsung dari desktop. |
| 📊 **Web Admin Dashboard Live** | Panel web responsif untuk memantau statistik penjualan, saldo supplier, log interaksi pelanggan, pengaturan promo, dan manajemen produk. |
| 🛡️ **Keamanan &amp; Isolasi Konfigurasi** | Seluruh token, API key, session Telegram, dan database lokal diisolasi dari repositori menggunakan `.env` dan `.gitignore` yang ketat. |

---

## Fitur Unggulan Sistem

### 1. Order Bot Pelanggan &amp; Pembayaran Otomatis
- Katalog produk dinamis dengan kategori rapi, pencarian cepat, dan konversi mata uang otomatis.
- Dukungan metode pembayaran **QRIS** dan saldo/top-up dengan konfirmasi otomatis maupun verifikasi admin.
- Riwayat pesanan (`/orders`) dan pengiriman detail akun langsung di chat.

### 2. Bot Utama Admin &amp; Notifikasi Real-Time
- **Notifikasi Order Masuk**: Detail produk, nominal, metode bayar, dan tombol aksi cepat.
- **Notifikasi Member Baru Gabung Channel**: Langsung memberi tahu admin di Bot Utama lengkap dengan nama, `@username`, `ID`, nama channel, dan tombol **Chat Member**.
- **Notifikasi Klaim Promo (Canva Pro / CapCut Pro)**: Melaporkan setiap lead baru yang mengklaim promo beserta tautan ke Web Interaksi Live.
- **Smart Orchestrator**: Laporan stok (`/report`), status sistem (`/status`), dan pemicu scan stok manual (`/scan`).

### 3. Multi-Supplier Engine &amp; Auto Stock Scanner
- Mendukung banyak klien supplier sekaligus (`smart_router.py`, `stock_batcher.py`, dan modul klien supplier).
- Sinkronisasi stok berkala otomatis via `APScheduler` agar harga dan ketersediaan produk selalu akurat.

### 4. Canva Sync Bot (`canva-sync-bot/`)
- Sistem pendamping berbasis UI automation &amp; control panel untuk memperbarui link invite Canva Pro secara berkala agar klaim promo pelanggan selalu aktif.

---

## Struktur Proyek

```text
dropship-bot/
├── config/                 — Pengaturan, .env.example, dan konfigurasi supplier
├── core/                   — Database async, engine order, smart router, channel gate, currency
├── bots/
│   ├── order_bot/          — Bot pelanggan (katalog, order, promo Canva/CapCut, channel gate)
│   ├── stock_bot/          — Bot utama admin (notifikasi real-time, laporan, kontrol stok)
│   └── common/             — Formatter, translator, dan utilitas bersama
├── userbot/                — Telethon userbot (scraper, auto-buyer, delivery catcher)
├── dashboard/              — Web Admin Dashboard (aiohttp, templates, static CSS/JS)
├── scheduler/              — Penjadwalan sync stok &amp; tugas latar belakang
├── canva-sync-bot/         — Otomasi sinkronisasi link invite Canva Pro
├── scripts/                — Skrip utilitas &amp; pemeliharaan
└── main.py                 — Entry point utama menjalankan seluruh layanan
```

---

## Panduan Instalasi Cepat

### 1. Clone &amp; Install Dependencies
```bash
git clone https://github.com/JundyAlka/heyalkastore_bot.git
cd heyalkastore_bot
pip install -r requirements.txt
```

### 2. Konfigurasi Environment
Salin template konfigurasi lalu isi kredensial Anda di `config/.env`:
```bash
copy config\.env.example config\.env
```
Pastikan variabel penting berikut terisi:
- `ORDER_BOT_TOKEN` &amp; `STOCK_BOT_TOKEN` (dari `@BotFather`)
- `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_PHONE` (dari `my.telegram.org`)
- `ADMIN_USER_ID` (User ID Telegram admin)

### 3. Jalankan Sistem
```bash
python main.py
```
Atau di Windows cukup jalankan `run.bat`.

---

## Perintah Bot Utama

| Bot | Perintah | Fungsi |
| :--- | :--- | :--- |
| **Order Bot** | `/start` | Membuka menu utama, katalog produk, dan klaim promo |
| **Order Bot** | `/orders` | Melihat riwayat pesanan pelanggan |
| **Order Bot** | `/admin` | Panel kontrol admin di Order Bot |
| **Stock Bot (Utama)** | `/status` | Cek status bot, userbot, dan koneksi |
| **Stock Bot (Utama)** | `/report` | Laporan lengkap stok &amp; ringkasan sistem |
| **Stock Bot (Utama)** | `/scan` | Memaksa pemindaian stok supplier secara langsung |
