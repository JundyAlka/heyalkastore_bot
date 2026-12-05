# -*- coding: utf-8 -*-
"""
Canva Pro Auto-Sync Bot — Desktop Control Panel (Autonomous Edition)
Heyalk Store Automation System
"""
import sys
import os
import time
import webbrowser
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

# Import engine
from canva_sync_engine import CanvaSyncEngine, load_config, save_config, get_clipboard_text, extract_canva_invite_link

class CanvaControlPanel(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("Heyalk Store — Canva Pro Autonomous Sync Bot")
        self.geometry("780x720")
        self.minsize(700, 600)
        self.configure(bg="#0f172a")

        self.engine = CanvaSyncEngine(on_status_change=self.on_engine_event)
        self.config_data = self.engine.config

        self._create_widgets()
        self.engine.start()

        # Update initial data after 800ms
        self.after(800, self.refresh_vps_display)

        # Handle clean exit
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _create_widgets(self):
        style = ttk.Style()
        style.theme_use("clam")

        # Configure colors
        bg_dark = "#0f172a"
        card_bg = "#1e293b"
        text_light = "#f8fafc"
        text_muted = "#94a3b8"
        purple_accent = "#8b5cf6"
        green_accent = "#10b981"
        cyan_accent = "#06b6d4"

        # ── Header Frame ──────────────────────────────────────────────────────
        header_frame = tk.Frame(self, bg=bg_dark, pady=12, padx=18)
        header_frame.pack(fill=tk.X)

        title_row = tk.Frame(header_frame, bg=bg_dark)
        title_row.pack(fill=tk.X)

        lbl_icon = tk.Label(title_row, text="🎨", font=("Segoe UI Emoji", 26), bg=bg_dark)
        lbl_icon.pack(side=tk.LEFT, padx=(0, 12))

        title_sub_frame = tk.Frame(title_row, bg=bg_dark)
        title_sub_frame.pack(side=tk.LEFT)

        lbl_title = tk.Label(title_sub_frame, text="Heyalk Store — Canva Pro Auto-Sync Bot", 
                             font=("Segoe UI", 16, "bold"), fg=text_light, bg=bg_dark)
        lbl_title.pack(anchor="w")

        lbl_sub = tk.Label(title_sub_frame, text="Autonomous Browser Agent • 20-Hour Auto-Renewal • VPS Realtime Synchronizer", 
                           font=("Segoe UI", 10), fg="#38bdf8", bg=bg_dark)
        lbl_sub.pack(anchor="w")

        # ── Status Card ───────────────────────────────────────────────────────
        status_card = tk.LabelFrame(self, text="  📊 Status Link Aktif di VPS & Web Dashboard  ", 
                                    font=("Segoe UI", 10, "bold"), fg=cyan_accent, bg=card_bg, padx=14, pady=10)
        status_card.pack(fill=tk.X, padx=18, pady=(0, 10))

        # Row 1: Link Box
        lbl_link_title = tk.Label(status_card, text="Tautan Undangan Tim Canva Aktif Saat Ini:", font=("Segoe UI", 9, "bold"), 
                                  fg=text_muted, bg=card_bg)
        lbl_link_title.pack(anchor="w")

        link_entry_frame = tk.Frame(status_card, bg=card_bg)
        link_entry_frame.pack(fill=tk.X, pady=(2, 6))

        self.txt_link = tk.Entry(link_entry_frame, font=("Consolas", 10), bg="#090d16", fg="#38bdf8", 
                                 insertbackground="white", relief=tk.FLAT)
        self.txt_link.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 8))

        btn_copy = tk.Button(link_entry_frame, text="📋 Salin", font=("Segoe UI", 9, "bold"), bg="#334155", fg="white",
                             relief=tk.FLAT, padx=12, command=self.copy_current_link)
        btn_copy.pack(side=tk.RIGHT)

        # Row 2: Status Chips & Claims
        chips_frame = tk.Frame(status_card, bg=card_bg)
        chips_frame.pack(fill=tk.X, pady=(4, 0))

        self.lbl_status_badge = tk.Label(chips_frame, text="● Memeriksa...", font=("Segoe UI", 10, "bold"), 
                                         fg="#f59e0b", bg="#292524", padx=10, pady=3)
        self.lbl_status_badge.pack(side=tk.LEFT, padx=(0, 10))

        self.lbl_claims_count = tk.Label(chips_frame, text="👥 Total Klaim: 0 Member", font=("Segoe UI", 9), 
                                         fg=text_muted, bg=card_bg)
        self.lbl_claims_count.pack(side=tk.LEFT, padx=(0, 10))

        self.lbl_last_check = tk.Label(chips_frame, text="🕒 Terakhir Dicek: -", font=("Segoe UI", 9), 
                                       fg=text_muted, bg=card_bg)
        self.lbl_last_check.pack(side=tk.RIGHT)

        # ── Action Buttons Frame ──────────────────────────────────────────────
        actions_frame = tk.LabelFrame(self, text="  ⚡ Aksi Otomatisasi Mandiri (1-Click Autonomous Agent)  ", 
                                      font=("Segoe UI", 10, "bold"), fg=purple_accent, bg=card_bg, padx=14, pady=10)
        actions_frame.pack(fill=tk.X, padx=18, pady=(0, 10))

        lbl_act_hint = tk.Label(actions_frame, 
                                text="💡 Mode Mandiri: Bot akan otomatis membuka tab Canva di Brave, memicu modal 'Undang anggota',\n"
                                     "menyalin link invite baru, dan langsung menyinkronkannya ke Web Dashboard VPS (Status Hijau)!",
                                font=("Segoe UI", 9), fg="#c4b5fd", bg=card_bg, justify=tk.LEFT)
        lbl_act_hint.pack(anchor="w", pady=(0, 8))

        btn_row1 = tk.Frame(actions_frame, bg=card_bg)
        btn_row1.pack(fill=tk.X, pady=(0, 8))

        # Main Big Purple Button: Autonomous 1-Click
        self.btn_auto_click = tk.Button(
            btn_row1, 
            text="🚀 AMBIL LINK BARU SECARA OTOMATIS (Full Autonomous)", 
            font=("Segoe UI", 11, "bold"), 
            bg="#7c3aed", 
            fg="white", 
            activebackground="#6d28d9", 
            activeforeground="white",
            relief=tk.FLAT, 
            pady=10,
            command=self.do_auto_click
        )
        self.btn_auto_click.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        # Sync from Clipboard Button
        btn_sync_clip = tk.Button(
            btn_row1, 
            text="📋 Sync dari Clipboard", 
            font=("Segoe UI", 10, "bold"), 
            bg="#10b981", 
            fg="white", 
            activebackground="#059669", 
            relief=tk.FLAT, 
            pady=10,
            padx=14,
            command=self.do_sync_clipboard
        )
        btn_sync_clip.pack(side=tk.RIGHT)

        btn_row2 = tk.Frame(actions_frame, bg=card_bg)
        btn_row2.pack(fill=tk.X)

        btn_health = tk.Button(btn_row2, text="🔍 Cek Validitas Link", font=("Segoe UI", 9), bg="#334155", fg="white", 
                               relief=tk.FLAT, padx=10, pady=5, command=self.do_check_health)
        btn_health.pack(side=tk.LEFT, padx=(0, 6))

        btn_open_canva = tk.Button(btn_row2, text="🌐 Buka Canva di Browser", font=("Segoe UI", 9), bg="#334155", fg="white", 
                                   relief=tk.FLAT, padx=10, pady=5, command=self.do_open_canva)
        btn_open_canva.pack(side=tk.LEFT, padx=(0, 6))

        btn_open_dash = tk.Button(btn_row2, text="📊 Buka Web Dashboard", font=("Segoe UI", 9), bg="#334155", fg="white", 
                                  relief=tk.FLAT, padx=10, pady=5, command=self.do_open_dashboard)
        btn_open_dash.pack(side=tk.LEFT)

        btn_calibrate = tk.Button(btn_row2, text="⚙️ Pengaturan Waktu & Limit", font=("Segoe UI", 9), bg="#475569", fg="white", 
                                  relief=tk.FLAT, padx=10, pady=5, command=self.do_calibrate_dialog)
        btn_calibrate.pack(side=tk.RIGHT)

        # ── Live Activity Log Box ─────────────────────────────────────────────
        log_frame = tk.LabelFrame(self, text="  📜 Log Aktivitas Realtime & Telegram Alert  ", 
                                  font=("Segoe UI", 10, "bold"), fg=text_muted, bg=card_bg, padx=10, pady=8)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=18, pady=(0, 14))

        self.log_text = tk.Text(log_frame, bg="#090d16", fg="#e2e8f0", font=("Consolas", 9), 
                                relief=tk.FLAT, padx=8, pady=8)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = tk.Scrollbar(log_frame, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.config(yscrollcommand=scrollbar.set)

    def append_log(self, text: str):
        now_str = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{now_str}] {text}\n")
        self.log_text.see(tk.END)

    def on_engine_event(self, event_type: str, data: str):
        if event_type == "log":
            self.after(0, lambda: self.append_log(data))

    def refresh_vps_display(self):
        """Fetch updated link & stats from VPS and update UI."""
        def fetch():
            res = self.engine.get_vps_settings()
            settings = res.get("settings", {})
            stats = res.get("stats", {})
            link = settings.get("link", "")
            claims = stats.get("total_claims", 0)

            # Check validity
            val_res = self.engine.check_link_validity(link)

            def update_ui():
                self.txt_link.delete(0, tk.END)
                self.txt_link.insert(0, link)
                self.lbl_claims_count.config(text=f"👥 Total Klaim: {claims} Member")

                if val_res.get("valid"):
                    self.lbl_status_badge.config(text="● 🟢 Link Aktif (Masa Berlaku 20 Jam / 30 Hari)", fg="#10b981", bg="#064e3b")
                else:
                    self.lbl_status_badge.config(text=f"● 🔴 {val_res.get('reason', 'Expired')}", fg="#ef4444", bg="#450a0a")

                now_time = datetime.now().strftime("%H:%M:%S WIB")
                self.lbl_last_check.config(text=f"🕒 Terakhir Dicek: {now_time}")

            self.after(0, update_ui)

        threading.Thread(target=fetch, daemon=True).start()

    def do_auto_click(self):
        """Trigger the fully autonomous browser focus, navigation, modal open and copy routine."""
        self.btn_auto_click.config(state=tk.DISABLED, text="⏳ Menjalankan Agen Otomatisasi Canva...")
        self.append_log("Memulai proses otomatisasi mandiri: Membuka Canva -> Mengambil Link Baru -> Sinkron VPS...")

        def run_task():
            res = self.engine.trigger_autonomous_browser_refresh()
            def on_done():
                self.btn_auto_click.config(state=tk.NORMAL, text="🚀 AMBIL LINK BARU SECARA OTOMATIS (Full Autonomous)")
                if res.get("success"):
                    messagebox.showinfo("Berhasil!", f"Link Canva baru berhasil diambil dan disinkronkan ke VPS!\n\nLink:\n{res.get('link')}\n\nWeb Dashboard telah terupdate otomatis (Status Hijau).")
                    self.refresh_vps_display()
                else:
                    messagebox.showwarning("Perhatian", f"{res.get('msg')}\n\nTips: Pastikan browser Brave telah login ke akun Canva Anda.")
            self.after(0, on_done)

        threading.Thread(target=run_task, daemon=True).start()

    def do_sync_clipboard(self):
        """Immediately parse and sync whatever Canva link is in clipboard."""
        clip = get_clipboard_text()
        link = extract_canva_invite_link(clip)
        if not link:
            messagebox.showwarning("Clipboard Kosong", "Tidak ditemukan link invite Canva di papan klip Anda.\n\nSilakan klik 'Salin tautan' di Canva, atau gunakan tombol 'AMBIL LINK BARU SECARA OTOMATIS'.")
            return

        def run_sync():
            ok = self.engine.sync_link_to_vps(link, source="Manual Button (Control Panel)")
            if ok:
                self.after(0, lambda: messagebox.showinfo("Sinkron Sukses", f"Link berhasil diperbarui ke VPS & Bot Store!\n\nLink:\n{link}"))
                self.after(0, self.refresh_vps_display)
            else:
                self.after(0, lambda: messagebox.showerror("Gagal", "Gagal mengirim link ke VPS. Cek koneksi internet."))

        threading.Thread(target=run_sync, daemon=True).start()

    def do_check_health(self):
        """Check if current active link is working."""
        link = self.txt_link.get().strip()
        if not link:
            messagebox.showwarning("Peringatan", "Belum ada link yang aktif.")
            return

        self.append_log(f"Mengecek kesehatan link: {link[:50]}...")
        def check():
            res = self.engine.check_link_validity(link)
            def done():
                if res.get("valid"):
                    messagebox.showinfo("Status Link", f"✅ Link Masih Valid & Aktif!\n\nDetail: {res.get('reason')}\nHTTP Code: {res.get('status_code')}")
                else:
                    messagebox.showerror("Status Link", f"❌ Link Tidak Valid / Expired!\n\nPenyebab: {res.get('reason')}\n\nSilakan klik 'AMBIL LINK BARU SECARA OTOMATIS' untuk memperbarui.")
                self.refresh_vps_display()
            self.after(0, done)

        threading.Thread(target=check, daemon=True).start()

    def copy_current_link(self):
        link = self.txt_link.get().strip()
        if link:
            self.clipboard_clear()
            self.clipboard_append(link)
            self.append_log("Link Canva disalin ke papan klip.")
            messagebox.showinfo("Disalin", "Link berhasil disalin ke clipboard.")

    def do_open_canva(self):
        url = self.config_data.get("canva_settings_url", "https://www.canva.com/settings/people")
        webbrowser.open(url)
        self.append_log(f"Membuka {url} di browser...")

    def do_open_dashboard(self):
        url = "https://heyalk-bot.101.32.245.240.nip.io"
        webbrowser.open(url)
        self.append_log(f"Membuka Web Dashboard di browser...")

    def do_calibrate_dialog(self):
        """Show dialog to customize intervals and auto-renewal limits."""
        cal_win = tk.Toplevel(self)
        cal_win.title("Pengaturan Waktu & Limit Auto-Renewal")
        cal_win.geometry("450x320")
        cal_win.configure(bg="#1e293b", padx=18, pady=18)

        lbl = tk.Label(cal_win, text="Pengaturan Siklus Auto-Renewal Canva:", 
                       font=("Segoe UI", 11, "bold"), fg="white", bg="#1e293b")
        lbl.pack(anchor="w", pady=(0, 6))

        desc = tk.Label(cal_win, text="Bot akan memantau keaktifan link dan memperbarui tautan secara\n"
                                      "otomatis saat mendekati batas expired:",
                        font=("Segoe UI", 9), fg="#94a3b8", bg="#1e293b", justify=tk.LEFT)
        desc.pack(anchor="w", pady=(0, 14))

        f_h = tk.Frame(cal_win, bg="#1e293b")
        f_h.pack(fill=tk.X, pady=4)
        tk.Label(f_h, text="Batas Usia Link (Jam):", font=("Segoe UI", 10), fg="white", bg="#1e293b", width=22, anchor="w").pack(side=tk.LEFT)
        ent_h = tk.Entry(f_h, font=("Segoe UI", 10))
        ent_h.insert(0, str(self.config_data.get("max_link_age_hours", 20)))
        ent_h.pack(side=tk.LEFT, fill=tk.X, expand=True)

        f_i = tk.Frame(cal_win, bg="#1e293b")
        f_i.pack(fill=tk.X, pady=4)
        tk.Label(f_i, text="Interval Cek (Detik):", font=("Segoe UI", 10), fg="white", bg="#1e293b", width=22, anchor="w").pack(side=tk.LEFT)
        ent_i = tk.Entry(f_i, font=("Segoe UI", 10))
        ent_i.insert(0, str(self.config_data.get("check_interval_seconds", 1800)))
        ent_i.pack(side=tk.LEFT, fill=tk.X, expand=True)

        def save_cal():
            try:
                h_val = int(ent_h.get())
                i_val = int(ent_i.get())
                self.config_data["max_link_age_hours"] = h_val
                self.config_data["check_interval_seconds"] = i_val
                self.engine.config["max_link_age_hours"] = h_val
                self.engine.config["check_interval_seconds"] = i_val
                save_config(self.config_data)
                self.append_log(f"Pengaturan diperbarui: Batas Usia={h_val} jam, Interval Cek={i_val} detik")
                messagebox.showinfo("Tersimpan", "Pengaturan berhasil disimpan!", parent=cal_win)
                cal_win.destroy()
            except Exception as e:
                messagebox.showerror("Error", f"Masukkan angka yang valid: {e}", parent=cal_win)

        btn_save = tk.Button(cal_win, text="💾 Simpan Pengaturan", font=("Segoe UI", 10, "bold"), 
                             bg="#8b5cf6", fg="white", relief=tk.FLAT, pady=7, command=save_cal)
        btn_save.pack(fill=tk.X, pady=(18, 0))

    def on_close(self):
        """Clean shutdown."""
        self.engine.stop()
        self.destroy()


def main():
    app = CanvaControlPanel()
    app.mainloop()


if __name__ == "__main__":
    main()
