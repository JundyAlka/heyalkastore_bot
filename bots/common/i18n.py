"""
Internationalization (i18n) & Localization module.
Supports Bahasa Indonesia ('id' - default) and English ('en').
Designed to match the DigitalCore Telegram bot aesthetics.
"""

STRINGS = {
    "id": {
        "welcome": (
            "👑 <b>HEYALK STORE — OFFICIAL DIGITAL MARKET</b>\n"
            "💎 <b>Amanah • 🛡️ Terpercaya • ⚡ Cepat &amp; Instan</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote>✨ <b>Pusat Akun &amp; Lisensi Digital Premium Terlengkap 24/7:</b>\n"
            "• 🤖 <b>AI Tools:</b> Claude Pro, ChatGPT Plus, Gemini Pro, Lovable\n"
            "• 🎬 <b>Streaming:</b> YouTube Premium, Netflix, Spotify, Canva Pro\n"
            "• 🛡️ <b>VPN &amp; Security:</b> NordVPN, ExpressVPN, V2Ray Secure\n"
            "• 💼 <b>Productivity:</b> Office 365, Notion Plus, Adobe Express</blockquote>\n\n"
            "<blockquote>⚡ <i>Garansi Resmi Aktif &amp; Pengiriman Otomatis Instan 24/7!</i>\n"
            "🕒 <i>Layanan Non-Stop 24 Jam Siap Melayani Transaksi Anda.</i></blockquote>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Silakan pilih menu di bawah untuk berbelanja atau kelola akun Anda:"
        ),
        "btn_store": "🛍️ Katalog Produk",
        "btn_orders": "🧾 Pesanan Saya",
        "btn_balance": "💰 Saldo: ${balance:.2f}",
        "btn_notifications": "🔔 Notifikasi",
        "btn_language": "🌐 Bahasa / Lang",
        "btn_support": "💬 Bantuan Admin",
        "btn_reseller_api": "⚡ Reseller API",
        "btn_refresh": "🔄 Segarkan",
        "btn_back": "↩️ Kembali",
        "btn_buy_now": "🛍️ Beli Sekarang",
        "btn_main_menu": "🏠 Menu Utama",
        "btn_pay_confirm": "✅ Saya Sudah Bayar",
        "btn_cancel": "❌ Batalkan",
        "store_header": "🛒 <b>PILIH PRODUK DIGITAL UNTUK MEMBELI:</b>",
        "wholesale_title": "📊 Harga Grosir (Wholesale)",
        "price_per_item": "💲 Harga: ${price:.2f} / item",
        "stock_count": "💼 Stok: {stock}",
        "delivered_auto": "⚡ Dikirim otomatis setelah pembayaran.",
        "order_history_title": "📁 <b>Riwayat Pesanan • {count} Pesanan</b>",
        "empty_orders": "📁 <b>Riwayat Pesanan</b>\n\nBelum ada pesanan aktif. Kunjungi 🛍️ Toko untuk mulai berbelanja!",
        "order_not_found": "❌ Pesanan tidak ditemukan.",
        "product_out_of_stock": "⚠️ Maaf, stok produk ini sedang kosong.",
        "balance_info": (
            "💳 <b>Saldo &amp; Dompet Heyalk Store</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🆔 <b>ID Pelanggan:</b> <code>{user_id}</code>\n"
            "👤 <b>Nama:</b> {name}\n"
            "💰 <b>Saldo Tersedia:</b> <b>{balance}</b>\n"
            "📦 <b>Total Pesanan:</b> {total_orders} transaksi\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<blockquote>💡 <b>Keuntungan Menggunakan Saldo:</b>\n"
            "• Pembelian langsung 1-klik tanpa repot transfer berulang\n"
            "• Pengiriman akun &amp; lisensi instan dalam 1 detik\n"
            "• Bebas biaya admin transfer bank</blockquote>\n\n"
            "Untuk mengisi saldo akun via QRIS, DANA, atau Bank, silakan pilih tombol di bawah:"
        ),
        "order_cancelled": "Pesanan dibatalkan.",
        "not_your_order": "⛔ Bukan pesanan Anda.",
        "order_cannot_cancel": "Pesanan ini tidak dapat dibatalkan (sudah diproses/selesai).",
        "order_cancel_success": "Pesanan berhasil dibatalkan.",
        "payment_confirm_received": "✅ Konfirmasi diterima! Menunggu verifikasi mutasi oleh admin.",
        "payment_not_detected": "⏳ Pembayaran belum terdeteksi. Silakan selesaikan pembayaran di aplikasi m-Banking atau E-Wallet Anda.",
        "payment_qris_success": "⚡ Pembayaran QRIS Anda berhasil terverifikasi! Akun/lisensi Anda langsung diproses otomatis ⚡",
        "payment_expired": "⚠️ Transaksi ini telah kedaluwarsa. Silakan lakukan pemesanan ulang.",
        "payment_failed": "❌ Transaksi dibatalkan atau gagal.",
        "payment_preparing": "⚡ Pembayaran terdeteksi! Akun Anda sedang disiapkan dan dikirim sekarang...",
        "invalid_order_id": "ID Pesanan tidak valid.",
        "order_closed": "Pesanan ini sudah selesai / ditutup.",
        "insufficient_stock": "⚠️ Stok tidak cukup. Tersedia {stock} unit.",
        "insufficient_balance": "⚠️ Saldo tidak mencukupi! Silakan top-up terlebih dahulu.",
        "notifications_info": (
            "🔔 <b>Pusat Notifikasi Heyalk Store</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Status Notifikasi: 🟢 <b>Aktif</b>\n\n"
            "Anda akan menerima pembaruan instan Telegram untuk:\n"
            "• Pengiriman akun &amp; kunci lisensi\n"
            "• Konfirmasi pembayaran sukses\n"
            "• Update stok produk favorit &amp; diskon grosir"
        ),
        "reseller_api_info": (
            "⚙️ <b>Reseller API — Heyalk Store</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🚧 <b>STATUS: COMING SOON / SEGERA HADIR</b> ⚡\n\n"
            "<blockquote>✨ <b>Fitur Integrasi API Reseller Sedang Disiapkan!</b>\n"
            "Nantikan akses REST API otomatisasi berkecepatan tinggi untuk:\n"
            "• 🤖 <b>Auto-Order Bot &amp; Instant Checkout</b>\n"
            "• 🔄 <b>Sinkronisasi Stok Multi-Supplier Real-Time</b>\n"
            "• 💳 <b>Dedicated API-Key &amp; Saldo Terintegrasi</b>\n"
            "• 📚 <b>Dokumentasi REST API &amp; Webhook Lengkap</b></blockquote>\n\n"
            "🕒 <i>Fitur ini sedang dalam tahap finalisasi pengembangan dan akan segera dibuka untuk seluruh mitra reseller &amp; dropshipper Heyalk Store.</i>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>Tertarik menjadi mitra awal atau ingin info rilis lebih cepat? Hubungi admin kami di bawah.</i>"
        ),
        "support_info": (
            "👥 <b>Layanan Bantuan &amp; Customer Support</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Butuh bantuan pesanan, panduan aktivasi, atau top-up deposit saldo?\n\n"
            "👤 <b>Admin Utama:</b> @heyalkaaaa\n"
            "📢 <b>Channel Stock Bot:</b> <code>@heyalk_bot</code>\n"
            "⚡ Layanan 24 Jam siap membantu kendala Anda!"
        ),
        "select_lang": (
            "🌐 <b>Pilih Bahasa / Select Language</b>\n\n"
            "Silakan pilih bahasa antarmuka toko Anda:"
        ),
        "lang_changed": "✅ Bahasa berhasil diubah ke <b>Bahasa Indonesia 🇮🇩</b>!",
        "order_instructions": (
            "💳 *PEMBAYARAN PESANAN ORD-{order_id}*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📦 *Produk:* {product_name}\n"
            "💰 *Total Bayar:* ${price:.2f}\n\n"
            "Silakan lakukan pembayaran sesuai instruksi.\n"
            "Setelah bayar, tekan tombol di bawah ini:"
        ),
        "order_success": (
            "🎉 *PESANAN ANDA BERHASIL TERKIRIM!*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🧾 *No. Pesanan:* #ORD-{order_id}\n"
            "📦 *Produk:* {product_name}\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🔑 *Data Akun / Kredensial Asli:*\n"
            "`{delivery_data}`\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📎 _Salinan file resmi (.txt) terlampir di bawah ini._\n"
            "💡 _Harap segera cek & gunakan akun sesuai panduan supplier._\n\n"
            "🙏 *Terima kasih telah berbelanja di HeyAlk Store!*\n"
            "💬 Butuh bantuan? CS: @heyalkaaaa"
        ),
    },
    "en": {
        "welcome": (
            "👑 <b>HEYALK STORE — OFFICIAL DIGITAL MARKET</b>\n"
            "💎 <b>Trusted • 🛡️ Reliable • ⚡ Fast &amp; Instant</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote>✨ <b>Your #1 Trusted Destination for Premium Digital Accounts 24/7:</b>\n"
            "• 🤖 <b>AI Tools:</b> Claude Pro, ChatGPT Plus, Gemini Pro, Lovable\n"
            "• 🎬 <b>Streaming:</b> YouTube Premium, Netflix, Spotify, Canva Pro\n"
            "• 🛡️ <b>VPN &amp; Privacy:</b> NordVPN, ExpressVPN, V2Ray Secure\n"
            "• 💼 <b>Productivity:</b> Office 365, Notion Plus, Adobe Express</blockquote>\n\n"
            "<blockquote>⚡ <i>Official Active Warranty &amp; 24/7 Automated Instant Delivery!</i>\n"
            "🕒 <i>Non-Stop 24/7 Automated Dispatch Ready.</i></blockquote>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Choose a menu below to start shopping or manage your account:"
        ),
        "main": (
            "👑 <b>HEYALK STORE — OFFICIAL DIGITAL MARKET</b>\n"
            "💎 <b>Trusted • 🛡️ Reliable • ⚡ Fast &amp; Instant</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote>✨ <b>Your #1 Trusted Destination for Premium Digital Accounts 24/7:</b>\n"
            "• 🤖 <b>AI Tools:</b> Claude Pro, ChatGPT Plus, Gemini Pro, Lovable\n"
            "• 🎬 <b>Streaming:</b> YouTube Premium, Netflix, Spotify, Canva Pro\n"
            "• 🛡️ <b>VPN &amp; Privacy:</b> NordVPN, ExpressVPN, V2Ray Secure\n"
            "• 💼 <b>Productivity:</b> Office 365, Notion Plus, Adobe Express</blockquote>\n\n"
            "<blockquote>⚡ <i>Official Active Warranty &amp; 24/7 Automated Instant Delivery!</i>\n"
            "🕒 <i>Non-Stop 24/7 Automated Dispatch Ready.</i></blockquote>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Choose a menu below to start shopping or manage your account:"
        ),
        "store": (
            "🛒 <b>SELECT A DIGITAL PRODUCT TO PURCHASE:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote>• ⚡ <b>24/7 Non-Stop Automated Ordering</b>\n"
            "• 💎 <b>Full Warranty &amp; Activation</b> according to each product's terms.\n"
            "• 👀 <b>Keep an eye on our live stock</b> to never miss out!\n"
            "• 📖 <b>Please review</b> all product specifications and instructions.</blockquote>\n\n"
            "Select a category above or click a product below to view details &amp; wholesale discounts:"
        ),
        "store_info": (
            "🛒 <b>SELECT A DIGITAL PRODUCT TO PURCHASE:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<blockquote>• ⚡ <b>24/7 Non-Stop Automated Ordering</b>\n"
            "• 💎 <b>Full Warranty &amp; Activation</b> according to each product's terms.\n"
            "• 👀 <b>Keep an eye on our live stock</b> to never miss out!\n"
            "• 📖 <b>Please review</b> all product specifications and instructions.</blockquote>\n\n"
            "Select a category above or click a product below to view details &amp; wholesale discounts:"
        ),
        "orders": (
            "📁 <b>MY ORDER HISTORY</b> • <b>{count} Orders</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<i>Click an order number below to view account details, credentials, or retry payment:</i>"
        ),
        "orders_info": (
            "📁 <b>MY ORDER HISTORY</b> • <b>{count} Orders</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<i>Click an order number below to view account details, credentials, or retry payment:</i>"
        ),
        "btn_store": "🛍️ Product Catalog",
        "btn_orders": "🧾 My Orders",
        "btn_balance": "💳 Balance: ${balance:.2f}",
        "btn_notifications": "🔔 Notifications",
        "btn_language": "🌐 Language",
        "btn_support": "💬 Customer Support",
        "btn_reseller_api": "⚡ Reseller API",
        "btn_refresh": "🔄 Refresh",
        "btn_back": "↩️ Back",
        "btn_buy_now": "🛍️ Buy Now",
        "btn_main_menu": "🏠 Main Menu",
        "btn_pay_confirm": "✅ I Have Paid",
        "btn_cancel": "❌ Cancel",
        "store_header": "🛒 <b>Select a product to continue:</b>",
        "wholesale_title": "📊 Wholesale Pricing",
        "price_per_item": "💲 Price: ${price:.2f} / item",
        "stock_count": "💼 Stock: {stock}",
        "delivered_auto": "⚡ Delivered automatically after payment.",
        "order_history_title": "📁 <b>Order History • {count} Orders</b>",
        "empty_orders": "📁 <b>Order History</b>\n\nNo orders found. Visit 🛍️ Store to start shopping!",
        "order_not_found": "❌ Order not found.",
        "product_out_of_stock": "⚠️ Sorry, this item is out of stock.",
        "balance_info": (
            "💳 <b>Account Balance &amp; Wallet</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🆔 <b>Customer ID:</b> <code>{user_id}</code>\n"
            "👤 <b>Name:</b> {name}\n"
            "💰 <b>Available Balance:</b> <b>{balance}</b>\n"
            "📦 <b>Completed Orders:</b> {total_orders} completed\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<blockquote>💡 <b>Benefits of Using Wallet Balance:</b>\n"
            "• Instant 1-click purchase without manual transfer\n"
            "• Credentials &amp; licenses delivered instantly in 1 second\n"
            "• Zero bank transfer fees</blockquote>\n\n"
            "To top up your wallet via QRIS, DANA, or Bank Transfer, choose an option below:"
        ),
        "balance": (
            "💳 <b>Account Balance &amp; Wallet</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🆔 <b>Customer ID:</b> <code>{user_id}</code>\n"
            "👤 <b>Name:</b> {name}\n"
            "💰 <b>Available Balance:</b> <b>{balance}</b>\n"
            "📦 <b>Completed Orders:</b> {total_orders} completed\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<blockquote>💡 <b>Benefits of Using Wallet Balance:</b>\n"
            "• Instant 1-click purchase without manual transfer\n"
            "• Credentials &amp; licenses delivered instantly in 1 second\n"
            "• Zero bank transfer fees</blockquote>\n\n"
            "To top up your wallet via QRIS, DANA, or Bank Transfer, choose an option below:"
        ),
        "order_cancelled": "Order cancelled.",
        "not_your_order": "⛔ Not your order.",
        "order_cannot_cancel": "This order cannot be cancelled (already processed or completed).",
        "order_cancel_success": "Order cancelled successfully.",
        "payment_confirm_received": "✅ Confirmation received! Awaiting admin verification.",
        "payment_not_detected": "⏳ Payment not detected yet. Please complete the transfer in your mobile banking or e-wallet app.",
        "payment_qris_success": "⚡ Your QRIS payment was verified successfully! Your account/license is being issued automatically ⚡",
        "payment_expired": "⚠️ This transaction has expired. Please place a new order.",
        "payment_failed": "❌ Transaction was cancelled or failed.",
        "payment_preparing": "⚡ Payment detected! Your account is being prepared and delivered now...",
        "invalid_order_id": "Invalid Order ID.",
        "order_closed": "This order is already completed or closed.",
        "insufficient_stock": "⚠️ Insufficient stock. Available: {stock} units.",
        "insufficient_balance": "⚠️ Insufficient balance! Please top up your wallet first.",
        "notifications_info": (
            "🔔 <b>Notification Settings</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Notification Status: 🟢 <b>Active</b>\n\n"
            "You will receive immediate Telegram alerts for:\n"
            "• Product key and login deliveries\n"
            "• Payment status verifications\n"
            "• Stock replenishments and wholesale tier discounts"
        ),
        "notifications": (
            "🔔 <b>Notification Settings</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Notification Status: 🟢 <b>Active</b>\n\n"
            "You will receive immediate Telegram alerts for:\n"
            "• Product key and login deliveries\n"
            "• Payment status verifications\n"
            "• Stock replenishments and wholesale tier discounts"
        ),
        "reseller_api_info": (
            "⚙️ <b>Reseller API — Heyalk Store</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🚧 <b>STATUS: COMING SOON / UNDER DEVELOPMENT</b> ⚡\n\n"
            "<blockquote>✨ <b>Reseller REST API Integration is Coming Soon!</b>\n"
            "Get ready for high-speed automated integration featuring:\n"
            "• 🤖 <b>Automated Order Bot &amp; Instant Checkout</b>\n"
            "• 🔄 <b>Real-Time Multi-Supplier Stock Synchronization</b>\n"
            "• 💳 <b>Dedicated API Key &amp; Balance-Backed Purchasing</b>\n"
            "• 📚 <b>Complete REST API &amp; Webhook Documentation</b></blockquote>\n\n"
            "🕒 <i>This feature is currently being finalized and will be launched soon for all verified Heyalk Store partners.</i>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>Interested in early access or partnership? Contact our admin below.</i>"
        ),
        "reseller_api": (
            "⚙️ <b>Reseller API — Heyalk Store</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🚧 <b>STATUS: COMING SOON / UNDER DEVELOPMENT</b> ⚡\n\n"
            "<blockquote>✨ <b>Reseller REST API Integration is Coming Soon!</b>\n"
            "Get ready for high-speed automated integration featuring:\n"
            "• 🤖 <b>Automated Order Bot &amp; Instant Checkout</b>\n"
            "• 🔄 <b>Real-Time Multi-Supplier Stock Synchronization</b>\n"
            "• 💳 <b>Dedicated API Key &amp; Balance-Backed Purchasing</b>\n"
            "• 📚 <b>Complete REST API &amp; Webhook Documentation</b></blockquote>\n\n"
            "🕒 <i>This feature is currently being finalized and will be launched soon for all verified Heyalk Store partners.</i>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>Interested in early access or partnership? Contact our admin below.</i>"
        ),
        "support_info": (
            "👥 <b>Customer Support &amp; Admin</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Need help with an order, replacement warranty, or account deposit?\n\n"
            "👤 <b>Admin:</b> @heyalkaaaa\n"
            "📢 <b>Stock Bot Channel:</b> <code>@heyalk_bot</code>\n"
            "⚡ 24/7 dedicated support"
        ),
        "support": (
            "👥 <b>Customer Support &amp; Admin</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Need help with an order, replacement warranty, or account deposit?\n\n"
            "👤 <b>Admin:</b> @heyalkaaaa\n"
            "📢 <b>Stock Bot Channel:</b> <code>@heyalk_bot</code>\n"
            "⚡ 24/7 dedicated support"
        ),
        "select_lang": (
            "🌐 <b>Choose Language / Pilih Bahasa</b>\n\n"
            "Please select your preferred interface language:"
        ),
        "lang_changed": "✅ Language changed to <b>English 🇺🇸</b>!",
        "order_instructions": (
            "💳 *PAYMENT FOR ORDER ORD-{order_id}*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📦 *Product:* {product_name}\n"
            "💰 *Total Due:* ${price:.2f}\n\n"
            "Please make the payment as instructed.\n"
            "Once paid, tap the button below:"
        ),
        "order_success": (
            "🎉 *ORDER DELIVERED SUCCESSFULLY!*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🧾 *Order ID:* #ORD-{order_id}\n"
            "📦 *Product:* {product_name}\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🔑 *Your Credentials / License Key:*\n"
            "`{delivery_data}`\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📎 _A TXT copy is also attached below._\n"
            "💡 _Please check and log in according to the guidelines._\n\n"
            "🙏 *Thank you for shopping at HeyAlk Store!*\n"
            "💬 Need help? CS: @heyalkaaaa"
        ),
    },
}


def t(key: str, lang: str = "en", **kwargs) -> str:
    """Retrieve localized string with fallback to English ('en')."""
    if not lang or lang not in STRINGS:
        lang = "en"
    lang_dict = STRINGS.get(lang, STRINGS["en"])
    text = lang_dict.get(key, STRINGS["en"].get(key, STRINGS["id"].get(key, key)))
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
