# 🎨 Heyalk Store — Canva Pro Auto-Sync & Browser Bot

Sistem otomasi desktop pintar untuk memantau, mendeteksi masa aktif/limit, mengambil link undangan tim Canva Pro Pendidikan baru secara otomatis dari browser Brave, dan menyinkronkannya langsung ke VPS Web Dashboard & Telegram Bot Store (`@heyalkstore_bot`).

---

## ⚡ Fitur Utama

1. **Auto-Run Windows Startup**:
   - Otomatis aktif saat PC/Laptop Anda dinyalakan atau login ke Windows tanpa perlu membuka manual.
   - Menggunakan VBScript (`StartCanvaSyncBot.vbs`) yang berjalan halus di latar belakang.
2. **Auto-Detector Expired & Health Monitor**:
   - Mengecek kesehatan link Canva aktif setiap 30 menit ke server Canva.
   - Mendeteksi apakah link kadaluarsa (30 hari habis), tim penuh, atau tidak valid.
   - Jika terdeteksi expired, bot langsung mengirimkan peringatan darurat ke Telegram Admin (`@heyalkaaaa`) dan memulai auto-refresh link.
3. **Browser Automation (Auto-Click Brave)**:
   - Menemukan jendela Brave Browser di desktop Anda secara otomatis.
   - Mengaktifkan tab Canva `canva.com/settings/people`.
   - Mengklik tombol ungu **"Salin tautan"** (`✓ Sudah disalin`) pada modal *"Undang anggota ke tim sekolah Anda"*.
   - Mengambil link baru yang disalin ke clipboard dan mengunggahnya ke server VPS.
4. **Realtime Clipboard Sniffer**:
   - Selain auto-click, kapan pun Anda menyalin link Canva secara manual di browser, bot mendeteksinya dalam 0.3 detik dan langsung menyinkronkannya ke VPS & Bot Store.
5. **Sinkronisasi Otomatis ke VPS & Bot Store**:
   - Terkoneksi ke REST API VPS `https://heyalk-bot.101.32.245.240.nip.io/api/promo/canva`.
   - Update link berlaku instan detik itu juga bagi semua member yang menekan tombol **🎁 KLAIM CANVA PRO GRATIS** di Bot Store.
6. **Notifikasi Telegram Otomatis**:
   - Setiap link baru berhasil di-update, bot mengirimkan rincian lengkap ke Telegram Admin via `@HeyalkDropshipStock_bot`.
7. **Control Panel Desktop**:
   - GUI modern untuk memantau link saat ini, jumlah klaim member, tes validitas link, tombol manual 1-klik ambil link baru, serta kalibrasi koordinat klik.

---

## 📁 Struktur File

```
canva-sync-bot/
├── config.json              # Pengaturan API VPS, Telegram, koordinat klik, interval
├── canva_sync_engine.py     # Mesin inti logika cek, klik browser, clipboard & API
├── canva_control_panel.py   # Tampilan antarmuka Desktop GUI (Tkinter)
├── canva_sync_bot.py        # File eksekusi utama (mendukung mode GUI & Headless)
├── StartCanvaSyncBot.vbs    # Script background Windows Startup (tanpa CMD hitam)
├── StartCanvaSyncBot.bat    # Script cepat untuk menjalankan Control Panel
├── install_startup.bat      # Pasang shortcut ke Windows Startup (shell:startup)
├── uninstall_startup.bat    # Hapus shortcut dari Windows Startup
└── logs/                    # Catatan riwayat aktivitas & sync
```

---

## 🚀 Cara Menjalankan

### 1. Membuka Control Panel Secara Manual:
Klik ganda file:
`StartCanvaSyncBot.bat` atau jalankan via terminal:
```powershell
python canva_sync_bot.py
```

### 2. Berjalan di Windows Startup:
Shortcut startup telah terpasang di:
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\StartCanvaSyncBot.lnk`
Jika Anda memindahkan folder, cukup klik kanan `install_startup.bat` dan pilih **Run as administrator**.

---

## 🎯 Kalibrasi Posisi Klik Browser

Jika ukuran layar atau posisi modal di Brave Anda berbeda:
1. Buka Control Panel (`StartCanvaSyncBot.bat`).
2. Klik tombol **🎯 Kalibrasi Posisi Klik**.
3. Atur persentase relatif (default X: `0.40`, Y: `0.48`).
4. Klik **Simpan Pengaturan**.

