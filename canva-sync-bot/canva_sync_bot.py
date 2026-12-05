# -*- coding: utf-8 -*-
"""
Heyalk Store — Canva Pro Autonomous Link Agent
Fast, intelligent, autonomous one-shot runner and startup daemon.
- Step 1: Pre-checks current Canva link validity and age (< 20 hours).
- Step 2: If still active, prints status, notifies, and automatically CLOSES ITSELF!
- Step 3: If expired or > 20 hours, opens Brave, copies new link, CLOSES THE TAB (Ctrl+W),
          syncs to VPS, notifies Telegram, prints status, and DISAPPEARS (closes itself)!
"""
import sys
import os
import time
import argparse
from datetime import datetime

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from canva_sync_engine import CanvaSyncEngine


def print_banner():
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S WIB")
    print("=" * 70)
    print("   🎨 HEYALK STORE — AUTONOMOUS CANVA PRO LINK AGENT")
    print(f"   🕒 Waktu: {now_str}")
    print("=" * 70)


def run_autonomous_agent(auto_close: bool = True, delay_before_close: int = 3):
    print_banner()
    print("[1/3] 🔍 Memeriksa status link Canva di VPS (https://heyalk-bot...) & Canva Cloud...")
    
    engine = CanvaSyncEngine()
    health = engine.check_link_health()
    
    # ── CASE A: LINK IS STILL ACTIVE & NOT EXPIRED & UNDER 20 HOURS ──────
    if health["valid"] and not health["needs_refresh"]:
        print("\n[OK] 🟢 LINK CANVA DI VPS MASIH AKTIF & VALID!")
        print(f" • URL Link      : {health['link']}")
        print(f" • Status Cloud  : {health['reason']}")
        print(f" • Usia Link     : {health['age_hours']} jam yang lalu (Batas perpanjangan: {health['max_hours']} jam)")
        print(f" • Total Klaim   : {health['claims']} member telah bergabung")
        print("-" * 70)
        print("🎉 STATUS: SUCCESSFULLY ACTIVE! Link masih prima & belum kedaluwarsa.")
        print("💡 Tindakan: TIDAK PERLU membuka browser Brave.")
        print("✅ Bot Store (@heyalkstore_bot) otomatis membagikan link ini ke pembeli.")
        
        try:
            engine.show_windows_toast(
                "Canva Pro Link Aktif 🟢", 
                f"Link masih valid (Usia: {health['age_hours']} jam). Tidak perlu ambil baru."
            )
        except Exception:
            pass
        
        if auto_close:
            print(f"\n👋 Menutup agen secara otomatis dalam {delay_before_close} detik...")
            for i in range(delay_before_close, 0, -1):
                print(f"   Menghilang dalam {i} detik...", end="\r", flush=True)
                time.sleep(1)
            print("   Agen selesai & menutup diri.                             ")
            sys.exit(0)
        return True

    # ── CASE B: LINK IS EXPIRED, INVALID, OR EXCEEDED 20 HOURS ──────────
    print("\n[WARNING] ⚠️ Link Canva perlu diperbarui!")
    print(f" • Penyebab      : {health['reason']}")
    print(f" • Usia Saat Ini : {health['age_hours']} jam (Maksimal: {health['max_hours']} jam)")
    print("[2/3] 🚀 Menjalankan Autonomous Browser Agent di Brave untuk mengambil link baru...")
    print("-" * 70)
    
    res = engine.trigger_autonomous_browser_refresh()
    
    if res.get("success"):
        new_link = res.get("link")
        print("\n[3/3] [SUCCESS] 🎉 BERHASIL MENGAMBIL LINK CANVA PRO BARU!")
        print(f" • Tautan Baru   : {new_link}")
        print(" • Tab Browser   : ✅ Tab Canva di Brave telah ditutup (Ctrl+W)")
        print(" • Sinkron VPS   : ✅ Tersimpan di VPS & Web Dashboard (Status Hijau)")
        print(" • Telegram Alert: ✅ Notifikasi konfirmasi terkirim ke Owner (@heyalkaaaa)")
        print("-" * 70)
        print("🎉 STATUS: SUCCESSFULLY COMPLETED! Link baru siap dibagikan.")
        
        try:
            engine.show_windows_toast(
                "Canva Pro Link Berhasil Diperbarui! 🎉",
                f"Link baru aktif & disinkronkan ke VPS!"
            )
        except Exception:
            pass
        
        if auto_close:
            print(f"\n👋 Agen telah selesai dan menutup diri dalam {delay_before_close} detik...")
            for i in range(delay_before_close, 0, -1):
                print(f"   Menghilang dalam {i} detik...", end="\r", flush=True)
                time.sleep(1)
            print("   Agen selesai & menutup diri.                             ")
            sys.exit(0)
        return True
    else:
        print("\n[ERROR] ❌ Gagal mengambil link Canva secara otomatis:")
        print(f" • Alasan: {res.get('msg')}")
        print(" • Tips  : Pastikan browser Brave sedang login ke akun Canva Anda.")
        print("-" * 70)
        if auto_close:
            print("Menutup jendela dalam 6 detik...")
            time.sleep(6)
            sys.exit(1)
        return False


def run_daemon():
    print_banner()
    print("  HEYALK STORE — CANVA PRO BACKGROUND DAEMON (30-MIN LOOP)")
    print("-" * 70)
    print("• Auto-Detector Expired: AKTIF")
    print("• Realtime Clipboard Sniffer: AKTIF")
    print("• VPS Auto-Sync & Telegram Notification: AKTIF")
    print("• Tekan Ctrl+C untuk menghentikan daemon.")
    print("-" * 70)

    engine = CanvaSyncEngine()
    engine.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nMenghentikan daemon...")
        engine.stop()
        sys.exit(0)


def run_gui():
    from canva_control_panel import CanvaControlPanel
    app = CanvaControlPanel()
    app.mainloop()


def run_gui_auto(delay_before_close: int = 3):
    """Autonomous VBS/Desktop GUI mode (no CMD/CLI terminal): checks VPS, refreshes in Brave if needed, closes tab & app."""
    import threading
    import tkinter as tk

    root = tk.Tk()
    root.title("Heyalk Store — Canva Pro Auto-Sync")
    root.geometry("500x235")
    root.resizable(False, False)
    root.configure(bg="#0f172a")

    lbl_header = tk.Label(
        root,
        text="🎨 Heyalk Store — Canva Auto-Sync",
        font=("Segoe UI", 13, "bold"),
        fg="#f8fafc",
        bg="#0f172a",
    )
    lbl_header.pack(anchor="w", padx=18, pady=(14, 4))

    lbl_step = tk.Label(
        root,
        text="🔍 Memeriksa status link Canva di VPS & Canva Cloud...",
        font=("Segoe UI", 10, "bold"),
        fg="#38bdf8",
        bg="#0f172a",
        wraplength=460,
        justify=tk.LEFT,
    )
    lbl_step.pack(anchor="w", padx=18, pady=(4, 6))

    txt_detail = tk.Text(
        root,
        height=6,
        bg="#1e293b",
        fg="#e2e8f0",
        font=("Consolas", 9),
        relief=tk.FLAT,
        padx=10,
        pady=8,
    )
    txt_detail.pack(fill=tk.BOTH, expand=True, padx=18, pady=(0, 8))

    lbl_footer = tk.Label(
        root,
        text="Mode Otonom (Tanpa Terminal) • Menutup otomatis setelah selesai",
        font=("Segoe UI", 8),
        fg="#94a3b8",
        bg="#0f172a",
    )
    lbl_footer.pack(anchor="w", padx=18, pady=(0, 10))

    def set_step(msg: str, color: str = "#38bdf8"):
        root.after(0, lambda: lbl_step.config(text=msg, fg=color))

    def log_line(msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        def _ins():
            txt_detail.insert(tk.END, f"[{ts}] {msg}\n")
            txt_detail.see(tk.END)
        root.after(0, _ins)

    def schedule_close(sec: int):
        def _tick(rem: int):
            if rem <= 0:
                try:
                    root.destroy()
                except Exception:
                    pass
                return
            lbl_footer.config(text=f"👋 Selesai! Aplikasi menutup otomatis dalam {rem} detik...")
            root.after(1000, lambda: _tick(rem - 1))
        root.after(0, lambda: _tick(max(1, sec)))

    def worker():
        engine = CanvaSyncEngine(on_status_change=lambda et, d: log_line(d) if et == "log" else None)
        health = engine.check_link_health()

        if health["valid"] and not health["needs_refresh"]:
            set_step("🟢 Link Canva di VPS masih aktif & valid!", "#10b981")
            log_line(f"Status : {health['reason']}")
            log_line(f"Usia   : {health['age_hours']} jam (Batas {health['max_hours']} jam)")
            log_line(f"Klaim  : {health['claims']} member")
            log_line("✅ Tidak perlu membuka Brave. Menutup aplikasi...")
            try:
                engine.show_windows_toast(
                    "Canva Pro Link Aktif 🟢",
                    f"Link valid (Usia: {health['age_hours']} jam). Tidak perlu ambil baru.",
                )
            except Exception:
                pass
            schedule_close(delay_before_close)
            return

        set_step(f"⚠️ Link perlu diperbarui ({health['reason']}). Membuka Brave...", "#f59e0b")
        log_line(f"Penyebab : {health['reason']} (Usia {health['age_hours']} jam)")
        log_line("Menyembunyikan jendela status agar OCR Brave akurat...")
        root.after(0, root.withdraw)
        time.sleep(0.3)

        res = engine.trigger_autonomous_browser_refresh()
        root.after(0, root.deiconify)

        if res.get("success"):
            set_step("🎉 Link Canva baru berhasil diambil, disinkron ke VPS & tab ditutup!", "#10b981")
            log_line(f"Link Baru : {res.get('link')}")
            log_line("✅ Tab Canva di Brave ditutup & VPS diperbarui!")
            try:
                engine.show_windows_toast(
                    "Canva Pro Link Berhasil Diperbarui! 🎉",
                    "Link baru aktif & disinkronkan ke VPS!",
                )
            except Exception:
                pass
            schedule_close(delay_before_close)
        else:
            set_step("❌ Gagal mengambil link otomatis — cek log.", "#ef4444")
            log_line(f"Alasan: {res.get('msg')}")
            schedule_close(max(5, delay_before_close + 2))

    threading.Thread(target=worker, daemon=True).start()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="Canva Pro Autonomous Link Agent")
    parser.add_argument("--gui", action="store_true", help="Buka GUI Control Panel desktop")
    parser.add_argument("--gui-auto", action="store_true", help="Jalankan pengecekan otonom via jendela GUI ringkas tanpa CLI/terminal")
    parser.add_argument("--daemon", action="store_true", help="Jalankan sebagai background daemon berulang (loop 30 menit)")
    parser.add_argument("--no-close", action="store_true", help="Jangan otomatis menutup jendela setelah selesai")
    parser.add_argument("--delay", type=int, default=3, help="Detik jeda sebelum menutup jendela (default: 3 detik)")
    args = parser.parse_args()

    if args.gui:
        run_gui()
    elif args.gui_auto:
        run_gui_auto(delay_before_close=args.delay)
    elif args.daemon:
        run_daemon()
    else:
        # Default: One-shot autonomous check & sync, then cleanly close
        run_autonomous_agent(auto_close=not args.no_close, delay_before_close=args.delay)


if __name__ == "__main__":
    main()
