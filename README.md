<div align="center">
  <h1>🤖 HeyAlkaStore Bot</h1>

  <p>
    <strong>Ekosistem Otomasi Toko Digital Telegram &amp; Multi-Supplier Dropship 24/7</strong><br />
    <em>Sistem Dual-Bot Telegram (Order Bot &amp; Admin/Stock Bot) dengan Control Center Midnight Aurora, Smart Supplier Router &amp; Failover, Auto-Buyer &amp; Auto-Delivery, Lead Magnet Promo Canva Pro, Canva Sync Bot, serta Radar Interaksi Pembeli Live.</em>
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

<p align="center">
  <img src="docs/screenshots/01-overview.png" alt="HeyAlk Store — Finance & Orchestrator Dashboard" width="100%" />
</p>

<p align="center">
  <sub><strong>HeyAlkaStore Control Center v1.4</strong> hadir dengan antarmuka <em>Midnight Aurora</em> — memantau omset, laba bersih, arus kas supplier, stok multi-supplier, interaksi pembeli secara real-time, hingga pengaturan promo &amp; bot dalam satu dasbor terpadu.</sub>
</p>

---

## Mengapa HeyAlkaStore Bot Dibangun?

Mengelola toko produk digital secara manual dari banyak supplier sering kali lambat, rawan kehabisan stok tanpa sadar, dan menyulitkan pemantauan pelanggan baru. **HeyAlkaStore Bot** dirancang sebagai mesin otomasi terpadu yang menghubungkan pelanggan, channel toko, dan banyak supplier dalam satu alur yang cepat dan transparan:

| Keunggulan Utama | Dampak Nyata bagi Operasional Toko |
| :--- | :--- |
| 🤖 **Arsitektur Dual-Bot Terpisah** | Memisahkan **Order Bot** (`@heyalkstore_bot`) khusus pelanggan dengan **Bot Utama / Admin** (`stock_bot`) untuk notifikasi order, stok, dan aktivitas member secara real-time. |
| ⚡ **Smart Router &amp; Auto-Failover 24/7** | Memilih supplier terbaik secara otomatis berdasarkan harga &amp; stok, memproses pembelian via API/Userbot, dan mengirimkan produk ke pembeli secara instan. |
| 🎁 **Lead Magnet Canva Pro &amp; Channel Gate** | Mendukung sistem wajib gabung channel (*Force-Join*), klaim promo **Canva Pro Gratis**, dan **notifikasi instan** ke Bot Utama setiap kali ada member baru gabung channel atau klaim promo. |
| 🔄 **Terintegrasi Canva Sync Bot** | Modul `canva-sync-bot/` membantu sinkronisasi dan pembaruan link invite tim Canva Pro secara otomatis langsung dari desktop. |
| 📊 **Web Control Center &amp; Radar Interaksi Live** | Panel web responsif dengan grafik arus kas, katalog multi-supplier, manajemen pembayaran (QRIS Dinamis, Midtrans, Tripay, DANA), dan radar interaksi pembeli real-time. |
| 🛡️ **Keamanan &amp; Isolasi Konfigurasi** | Seluruh token, API key, session Telegram, dan database lokal diisolasi dari repositori menggunakan `.env` dan `.gitignore` yang ketat. |

---

## Galeri Fitur &amp; Antarmuka

### 1. Finance Overview &amp; Katalog Produk Multi-Supplier

Pantau performa omset, margin laba bersih otomatis, kurs USD/IDR real-time, serta kelola ratusan produk digital yang tersinkronisasi otomatis dari berbagai supplier.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/01-overview.png" alt="Overview & Finance Dashboard" />
      <p align="center"><strong>Finance &amp; Orchestrator Overview</strong><br /><sub>Ringkasan total omset, laba bersih, pesanan masuk, grafik arus kas 30 hari, serta tabel Profit &amp; Loss otomatis.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/02-katalog-produk.png" alt="Katalog Produk Multi-Supplier" />
      <p align="center"><strong>Katalog Produk &amp; Manajemen Stok</strong><br /><sub>Daftar produk lengkap dengan filter kategori, pencarian cepat, kontrol harga/margin, dan status stok siap kirim.</sub></p>
    </td>
  </tr>
</table>

---

### 2. Mitra Supplier &amp; Smart Router Failover

Hubungkan banyak supplier sekaligus dalam satu sistem. **Smart Router** secara otomatis mengarahkan pesanan ke supplier termurah atau cadangan ketika stok utama kosong.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/03-mitra-supplier.png" alt="Mitra Supplier & Saldo" />
      <p align="center"><strong>Mitra Supplier &amp; Monitoring Saldo</strong><br /><sub>Status koneksi tiap supplier, pemantauan saldo deposit, dan sinkronisasi stok massal 1-klik.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/04-smart-router.png" alt="Smart Router & Failover" />
      <p align="center"><strong>Smart Router &amp; Auto-Failover</strong><br /><sub>Aturan pemilihan supplier prioritas, pemetaan SKU lintas supplier, dan pengalihan otomatis saat stok habis.</sub></p>
    </td>
  </tr>
</table>

---

### 3. Pengaturan Pembayaran &amp; Panel Menu Bot

Atur metode checkout otomatis (Midtrans, Tripay, QRIS Dinamis, E-Wallet DANA) serta kustomisasi teks, tombol menu, dan tampilan bot Telegram langsung dari web.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/05-pembayaran-toko.png" alt="Pengaturan Pembayaran & Toko" />
      <p align="center"><strong>Pembayaran &amp; Checkout Otomatis</strong><br /><sub>Integrasi Midtrans Core API, Tripay Webhook, QRIS Dinamis auto-confirm, dan E-Wallet DANA.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/06-panel-bot.png" alt="Panel & Menu Bot" />
      <p align="center"><strong>Panel &amp; Kustomisasi Menu Bot</strong><br /><sub>Pengaturan pesan sambutan, tata letak tombol inline, dan pratinjau tampilan bot secara langsung.</sub></p>
    </td>
  </tr>
</table>

---

### 4. Campaign Promo Lead Magnet &amp; Siaran Channel

Kelola kampanye **Canva Pro Gratis** &amp; **CapCut Pro** lengkap dengan deep-link promosi siap sebar, notifikasi klaim ke Bot Utama, serta alat broadcast ke Channel Telegram.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/07-campaign-promo.png" alt="Campaign Promo Canva Pro & CapCut" />
      <p align="center"><strong>Campaign Promo (Canva Pro &amp; CapCut)</strong><br /><sub>Statistik member klaim, pengelolaan link invite tim Canva Pro, deep-link promosi, dan mode tombol pasca-klaim.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/08-siaran-channel.png" alt="Siaran Channel & Force-Join" />
      <p align="center"><strong>Siaran Channel &amp; Force-Join Gate</strong><br /><sub>Pengiriman broadcast katalog/promo ke channel resmi beserta pengaturan wajib gabung channel.</sub></p>
    </td>
  </tr>
</table>

---

### 5. Riwayat Pesanan &amp; Radar Interaksi Pembeli Live

Awasi setiap transaksi dari pending hingga sukses terkirim, sekaligus pantau aktivitas klik menu, pencarian produk, dan ketertarikan calon pembeli secara live.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/09-riwayat-pesanan.png" alt="Riwayat Pesanan" />
      <p align="center"><strong>Riwayat Pesanan &amp; Status Pengiriman</strong><br /><sub>Log lengkap transaksi pelanggan, metode pembayaran, status auto-delivery, dan aksi admin cepat.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/10-interaksi-pembeli.png" alt="Radar Interaksi Pembeli Live" />
      <p align="center"><strong>Radar Interaksi Pembeli (● LIVE)</strong><br /><sub>Pelacakan real-time perilaku user di bot — mulai dari buka katalog, cek harga, hingga klaim promo Canva Pro.</sub></p>
    </td>
  </tr>
</table>

---

### 6. Analisis Omset &amp; Orchestrator AI

Evaluasi pertumbuhan pendapatan, produk paling laris, serta dapatkan rekomendasi distribusi saldo dan strategi stok berbasis **Orchestrator AI**.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/11-analisis-omset.png" alt="Analisis Omset & Margin" />
      <p align="center"><strong>Analisis Omset &amp; Performa Produk</strong><br /><sub>Visualisasi tren penjualan, perbandingan omset vs modal (HPP), dan daftar produk terlaris.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/12-orchestrator-ai.png" alt="Orchestrator AI" />
      <p align="center"><strong>Orchestrator AI &amp; Rekomendasi</strong><br /><sub>Analisis otomatis kebutuhan stok, prediksi permintaan, dan saran alokasi saldo antar supplier.</sub></p>
    </td>
  </tr>
</table>

---

## Fitur Notifikasi Real-Time ke Bot Utama

Selain Web Dashboard, **Bot Utama Admin (`stock_bot`)** secara otomatis mengirimkan notifikasi instan untuk kejadian penting:
- **Order Masuk &amp; Pembayaran**: Detail produk, nominal, metode bayar, dan tombol aksi cepat.
- **Member Baru Gabung Channel**: Langsung melaporkan nama, `@username`, `ID`, nama channel, waktu WIB, dan tombol **Chat Member**.
- **Klaim Promo Canva Pro / CapCut Pro**: Melaporkan lead baru yang mengklaim promo beserta tautan langsung ke Web Interaksi Live.
- **Sinkronisasi Canva (`canva-sync-bot/`)**: Modul pendamping desktop untuk memperbarui link invite Canva Pro secara otomatis.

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
├── dashboard/              — Web Control Center Midnight Aurora (aiohttp, templates, CSS/JS)
├── scheduler/              — Penjadwalan sync stok &amp; tugas latar belakang
├── canva-sync-bot/         — Otomasi sinkronisasi link invite Canva Pro
├── docs/screenshots/       — Dokumentasi visual seluruh fitur dashboard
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
