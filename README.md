# 🤖 Dropship Bot — Telegram Multi-Channel Dropship Automation

Sistem bot Telegram otomatis yang menjadi middleman/dropshipper antara pembeli dan multiple supplier bots.

## ✨ Fitur Utama

- **Multi-Channel Supplier Support** — Scrape dan beli otomatis dari banyak supplier bot
- **Auto Stock Scanner** — Sync stok real-time setiap 1-10 menit
- **Auto Buyer** — Otomatis beli dari supplier saat ada order masuk
- **Auto Delivery** — Kirim produk langsung ke pembeli secara instan
- **Smart Orchestrator** — Analisis tren, rekomendasi deposit, prediksi demand
- **Web Dashboard** — Admin panel premium untuk monitoring & kelola
- **Balance Manager** — Saran distribusi saldo optimal per supplier

## 🚀 Quick Setup

### 1. Install Dependencies
```bash
cd dropship-bot
pip install -r requirements.txt
```

### 2. Configure Environment
```bash
copy config\.env.example config\.env
```
Edit `config\.env` dan isi:
- **ORDER_BOT_TOKEN** — Token bot order (dari @BotFather)
- **STOCK_BOT_TOKEN** — Token bot stock update (dari @BotFather)
- **TELEGRAM_API_ID** — API ID dari https://my.telegram.org
- **TELEGRAM_API_HASH** — API Hash dari https://my.telegram.org
- **TELEGRAM_PHONE** — Nomor telepon Telegram
- **ADMIN_USER_ID** — User ID admin (dari @userinfobot)

### 3. Configure Suppliers
Edit `config/suppliers.json` — tambahkan supplier bot yang mau di-scrape.
Contoh format ada di file tersebut.

### 4. Run!
```bash
python main.py
```

## 📁 Structure

```
dropship-bot/
├── config/         — Settings, .env, suppliers.json
├── core/           — Database, Engine, Orchestrator, Models
├── bots/
│   ├── order_bot/  — Customer-facing bot (browse, buy, pay)
│   ├── stock_bot/  — Admin notification bot
│   └── common/     — Shared formatters
├── userbot/        — Telethon userbot (scraper, buyer, catcher)
├── dashboard/      — Web admin panel (aiohttp)
├── scheduler/      — APScheduler jobs
└── main.py         — Entry point
```

## 🔧 Bot Commands

### Order Bot (Customer)
- `/start` — Browse products
- `/orders` — View order history

### Stock Bot (Admin)
- `/status` — System status
- `/report` — Full orchestrator report
- `/scan` — Force stock scan

### Order Bot (Admin)
- `/admin` — Admin control panel

## 🌐 Dashboard

Akses di `http://YOUR_VPS_IP:8080`

Default login: admin / changeme123

## ⚙️ How It Works

1. **Scanner** periodically scrapes supplier bots for stock/price
2. **Order Bot** displays products to customers with markup price
3. Customer selects product and confirms payment
4. **Auto Buyer** clicks buy button on supplier bot via userbot
5. **Catcher** intercepts delivery from supplier
6. **Engine** routes delivery back to customer instantly
7. **Orchestrator** analyzes trends and recommends actions
