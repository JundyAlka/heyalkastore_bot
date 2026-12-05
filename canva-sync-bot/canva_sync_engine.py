# -*- coding: utf-8 -*-
"""
Canva Promo Auto-Sync & Autonomous Browser Automation Engine
Designed for Heyalk Store VPS & Telegram Dropship Bot Integration.
Features:
- Full Autonomous Browser Navigation (Opens Canva automatically)
- Multi-Tier Smart Button Detection (UIAutomation + Semantic Relative Anchors + Keyboard Fallbacks)
- Auto-Expiry Detector & 20-Hour Auto-Renewal Daemon
- Instant Clipboard Sniffer & VPS Direct API Sync
- Native Windows Notifications & Telegram Alerts
"""
import os
import sys
import json
import time
import re
import threading
import logging
import subprocess
import ctypes
from ctypes import wintypes
from pathlib import Path
from datetime import datetime, timedelta
import requests
from requests.auth import HTTPBasicAuth

# Windows APIs
import win32gui
import win32con
import win32process
import win32api
import win32clipboard

# Try to import uiautomation if available
try:
    import uiautomation as auto
    HAS_UIAUTOMATION = True
except Exception:
    HAS_UIAUTOMATION = False

# Ensure DPI awareness so GetWindowRect / ImageGrab / SetCursorPos share physical pixels
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# Configure Logging
LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "canva_sync.log"

_log_handlers = [logging.FileHandler(LOG_FILE, encoding="utf-8")]
if sys.stdout is not None:
    _log_handlers.append(logging.StreamHandler(sys.stdout))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=_log_handlers
)
logger = logging.getLogger("CanvaSyncEngine")

CONFIG_PATH = Path(__file__).parent / "config.json"

DEFAULT_CONFIG = {
    "vps_api_url": "https://heyalk-bot.101.32.245.240.nip.io/api/promo/canva",
    "vps_auth_username": "admin",
    "vps_auth_password": "heyalk123",
    "telegram_bot_token": "",
    "telegram_admin_id": 5680069457,
    "canva_settings_url": "https://www.canva.com/settings/people",
    "check_interval_seconds": 1800,
    "max_link_age_hours": 20,
    "brave_exe_path": r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    "browser_process_name": "brave.exe",
    "browser_window_class": "Chrome_WidgetWin_1",
    "auto_click_enabled": True,
    "relative_invite_btn_x": 0.74,
    "relative_invite_btn_y": 0.22,
    "relative_copy_btn_x": 0.408,
    "relative_copy_btn_y": 0.485,
    "notify_telegram_on_sync": True,
    "notify_windows_toast": True,
    "last_synced_link": "",
    "last_synced_timestamp": ""
}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            merged = DEFAULT_CONFIG.copy()
            merged.update(data)
            return merged
    except Exception as e:
        logger.error(f"Error loading config: {e}")
        return DEFAULT_CONFIG.copy()


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error(f"Error saving config: {e}")


def switch_to_interactive_desktop():
    """Ensure current thread can see interactive windows on WinSta0\\Default."""
    try:
        user32 = ctypes.windll.user32
        h_default = user32.OpenDesktopW("Default", 0, False, 0x01FF)
        if h_default:
            user32.SetThreadDesktop(h_default)
    except Exception as e:
        logger.debug(f"Desktop switch error: {e}")


def get_clipboard_text() -> str:
    """Safely retrieve text from Windows Clipboard."""
    text = ""
    try:
        win32clipboard.OpenClipboard()
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        elif win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_TEXT):
            raw = win32clipboard.GetClipboardData(win32clipboard.CF_TEXT)
            if isinstance(raw, bytes):
                text = raw.decode("utf-8", errors="ignore")
            else:
                text = str(raw)
        win32clipboard.CloseClipboard()
    except Exception as e:
        logger.debug(f"Clipboard read error: {e}")
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass
    return (text or "").strip()


def clear_clipboard():
    """Clear Windows Clipboard so we can accurately detect fresh copies."""
    try:
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.CloseClipboard()
    except Exception:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass


def extract_canva_invite_link(text: str) -> str:
    """Extract valid Canva join token URL from arbitrary text or clipboard."""
    if not text:
        return ""
    # Pattern: https://www.canva.com/brand/join?token=... or canva.com/brand/join?token=...
    match = re.search(r'(https?://(?:www\.)?canva\.com/brand/join\?token=[a-zA-Z0-9_\-]+[^\s\'"<>)]*)', text)
    if match:
        return match.group(1).strip()
    return ""


def find_button_via_ocr(
    rect,
    keywords: list,
    exclude_keywords: list = None,
    min_y_ratio: float = 0.08,
    max_y_ratio: float = 0.95,
) -> tuple:
    """Uses native Windows OCR to pinpoint exact coordinates of a UI button.

    Searches in strict priority order of `keywords` (so specific phrases like
    'tinjau dan undang' always beat generic substrings like 'undang'), ignoring
    paragraph/label lines matching `exclude_keywords` or top browser chrome.
    """
    try:
        from PIL import ImageGrab
        temp_img = str(LOG_DIR / "ocr_temp.png")
        im = ImageGrab.grab(bbox=rect, all_screens=True)
        im.save(temp_img)

        ocr_script = str(Path(__file__).parent / "win_ocr.ps1")
        if not os.path.exists(ocr_script):
            return None

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        res = subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", ocr_script, "-ImagePath", temp_img,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12,
            creationflags=creation_flags,
        )

        raw_out = (res.stdout or "").lstrip("\ufeff").strip()
        if not raw_out:
            return None
        parsed = json.loads(raw_out)
        lines = parsed if isinstance(parsed, list) else [parsed]

        win_x, win_y, win_right, win_bottom = rect
        win_h = max(1, win_bottom - win_y)
        excl = [e.lower() for e in (exclude_keywords or [])]

        # Filter lines first by bounds and exclusions
        candidates = []
        for item in lines:
            if not isinstance(item, dict):
                continue
            txt_raw = item.get("Text", "") or ""
            txt = txt_raw.lower().strip()
            if not txt:
                continue
            if any(ex in txt for ex in excl):
                continue
            rel_y = (item.get("Y", 0) + item.get("H", 0) / 2.0) / win_h
            if rel_y < min_y_ratio or rel_y > max_y_ratio:
                continue
            candidates.append((item, txt, txt_raw))

        # Match in strict keyword priority order (specific button labels first)
        for kw in keywords:
            kw_low = kw.lower()
            for item, txt, txt_raw in candidates:
                if kw_low in txt:
                    click_x = int(win_x + item["X"] + item["W"] // 2)
                    click_y = int(win_y + item["Y"] + item["H"] // 2)
                    return (click_x, click_y, txt_raw)
    except Exception as e:
        logger.debug(f"OCR find button error: {e}")
    return None


class CanvaSyncEngine:
    def __init__(self, on_status_change=None):
        self.config = load_config()
        self.on_status_change = on_status_change
        self.running = False
        self._watcher_thread = None
        self._monitor_thread = None
        self.current_vps_link = ""
        self.current_claims_count = 0
        self.link_status = "Memeriksa..."
        self.last_check_time = None
        self.is_busy_refreshing = False

    def log(self, message: str, level: str = "info"):
        if level == "error":
            logger.error(message)
        elif level == "warning":
            logger.warning(message)
        else:
            logger.info(message)
        if self.on_status_change:
            try:
                self.on_status_change("log", message)
            except Exception:
                pass

    def get_vps_settings(self) -> dict:
        """Fetch current Canva promo settings & claims stats from VPS."""
        url = self.config["vps_api_url"]
        user = self.config["vps_auth_username"]
        pwd = self.config["vps_auth_password"]
        try:
            r = requests.get(url, auth=HTTPBasicAuth(user, pwd), timeout=10)
            if r.status_code == 200:
                data = r.json()
                settings = data.get("settings", {})
                stats = data.get("stats", {})
                self.current_vps_link = settings.get("link", "")
                self.current_claims_count = stats.get("total_claims", 0)
                return data
            else:
                self.log(f"VPS GET /api/promo/canva returned HTTP {r.status_code}", "warning")
        except Exception as e:
            self.log(f"Gagal koneksi ke VPS: {e}", "error")
        return {}

    def check_link_validity(self, url: str) -> dict:
        """Check if a Canva invite link is alive and accepting new members."""
        if not url:
            return {"valid": False, "reason": "Link kosong"}

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        try:
            r = requests.get(url, headers=headers, timeout=12, allow_redirects=True)
            text_lower = r.text.lower()
            final_url = str(r.url)

            # Check if token is accepted
            token_present = ("brandaccesstoken=" in final_url.lower() or "invitationtoken=" in final_url.lower() or "token=" in final_url.lower())

            # Check for error indicators
            is_expired = any(k in text_lower for k in [
                "tautan undangan tidak berlaku",
                "tautan undangan kadaluarsa",
                "tautan ini sudah tidak berlaku",
                "invitation expired",
                "link has expired",
                "no longer valid",
                "tim ini sudah penuh",
                "member limit reached",
                "tidak dapat bergabung",
                "unable to join",
            ])

            if r.status_code == 200 and token_present and not is_expired:
                return {
                    "valid": True,
                    "status_code": r.status_code,
                    "final_url": final_url,
                    "reason": "Link Aktif & Siap Digunakan (Masa Berlaku 30 Hari)"
                }
            else:
                reason = "Expired / Limit Penuh" if is_expired else f"Respons Canva tidak valid (HTTP {r.status_code})"
                return {
                    "valid": False,
                    "status_code": r.status_code,
                    "final_url": final_url,
                    "reason": reason
                }
        except Exception as e:
            return {"valid": False, "reason": f"Koneksi timeout/gagal: {e}"}

    def check_link_health(self) -> dict:
        """
        Comprehensive pre-check:
        1. Fetch current settings & claims from VPS.
        2. Test HTTP validity on Canva cloud.
        3. Check link age against max_link_age_hours (default 20 hours).
        """
        self.get_vps_settings()
        if not self.current_vps_link:
            return {
                "valid": False,
                "reason": "Belum ada link Canva di VPS",
                "link": "",
                "age_hours": 999.0,
                "max_hours": self.config.get("max_link_age_hours", 20),
                "needs_refresh": True,
                "claims": 0
            }

        val = self.check_link_validity(self.current_vps_link)
        max_hours = float(self.config.get("max_link_age_hours", 20))
        last_sync_str = self.config.get("last_synced_timestamp", "")

        age_hours = 0.0
        is_too_old = False

        if last_sync_str:
            try:
                last_dt = datetime.fromisoformat(last_sync_str)
                age_hours = (datetime.now() - last_dt).total_seconds() / 3600.0
                if age_hours >= max_hours:
                    is_too_old = True
            except Exception:
                pass

        # If HTTP check failed, it definitely needs refresh
        if not val.get("valid"):
            return {
                "valid": False,
                "reason": val.get("reason", "Expired"),
                "link": self.current_vps_link,
                "age_hours": round(age_hours, 1),
                "max_hours": max_hours,
                "needs_refresh": True,
                "claims": self.current_claims_count
            }

        # If it's valid, but age > 20h
        if is_too_old:
            return {
                "valid": True,
                "reason": f"Usia link ({round(age_hours, 1)} jam) melebihi batas {max_hours} jam",
                "link": self.current_vps_link,
                "age_hours": round(age_hours, 1),
                "max_hours": max_hours,
                "needs_refresh": True,
                "claims": self.current_claims_count
            }

        # If valid and < 20h, it's completely active & healthy!
        self.config["last_verified_timestamp"] = datetime.now().isoformat()
        save_config(self.config)

        return {
            "valid": True,
            "reason": val.get("reason", "Link Aktif & Siap Digunakan"),
            "link": self.current_vps_link,
            "age_hours": round(age_hours, 1),
            "max_hours": max_hours,
            "needs_refresh": False,
            "claims": self.current_claims_count
        }


    def sync_link_to_vps(self, new_link: str, source: str = "Clipboard / Browser") -> bool:
        """Upload fresh Canva invite link to VPS and notify Telegram Admin."""
        clean_link = extract_canva_invite_link(new_link)
        if not clean_link:
            self.log(f"Link yang diberikan bukan link invite Canva yang valid: {new_link[:50]}", "warning")
            return False

        if clean_link == self.current_vps_link:
            self.log(f"Link Canva sama dengan link yang aktif di VPS saat ini ({clean_link[:45]}...). Memperbarui timestamp valid...")
            self.config["last_synced_link"] = clean_link
            self.config["last_synced_timestamp"] = datetime.now().isoformat()
            self.config["last_verified_timestamp"] = datetime.now().isoformat()
            save_config(self.config)
            return True

        self.log(f"Mengirim link Canva baru ke VPS: {clean_link[:60]}... (Sumber: {source})")
        url = self.config["vps_api_url"]
        user = self.config["vps_auth_username"]
        pwd = self.config["vps_auth_password"]

        payload = {
            "link": clean_link,
            "enabled": "1"
        }

        try:
            r = requests.post(url, auth=HTTPBasicAuth(user, pwd), json=payload, timeout=12)
            if r.status_code == 200 and r.json().get("success"):
                self.current_vps_link = clean_link
                self.config["last_synced_link"] = clean_link
                self.config["last_synced_timestamp"] = datetime.now().isoformat()
                save_config(self.config)

                self.log(f"✅ SUKSES! Link Canva Pro berhasil disimpan di VPS & Bot Store!")
                self.notify_telegram_success(clean_link, source)
                self.show_windows_toast("Link Canva Pro Diperbarui!", f"Link baru aktif: {clean_link[:40]}...")
                return True
            else:
                self.log(f"VPS menolak pembaruan link: {r.text}", "error")
        except Exception as e:
            self.log(f"Gagal mengirim link ke VPS: {e}", "error")
        return False

    def notify_telegram_success(self, link: str, source: str):
        """Send rich confirmation message to admin Telegram bot."""
        if not self.config.get("notify_telegram_on_sync"):
            return

        token = self.config.get("telegram_bot_token")
        admin_id = self.config.get("telegram_admin_id")
        if not token or not admin_id:
            return

        now_wib = datetime.now().strftime("%d/%m/%Y %H:%M:%S WIB")
        msg = (
            "🎉 *[LINK CANVA PRO BARU BERHASIL DI-UPDATE!]*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🔗 *Tautan Undangan:* [Klik Untuk Buka]({link})\n"
            f"📋 *Raw Link:* `{link}`\n"
            f"⚡ *Sumber Update:* {source}\n"
            f"⏱️ *Waktu Update:* `{now_wib}`\n"
            f"👥 *Total Klaim Member:* {self.current_claims_count} Pengguna\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "✅ *Status Bot Store:* Siap & otomatis membagikan link ini ke member yang klaim promo!"
        )

        try:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            requests.post(url, json={
                "chat_id": admin_id,
                "text": msg,
                "parse_mode": "Markdown",
                "disable_web_page_preview": False
            }, timeout=8)
        except Exception as e:
            self.log(f"Gagal kirim notif Telegram: {e}", "warning")

    def notify_telegram_alert(self, reason: str):
        """Send alert to admin when current link expires."""
        token = self.config.get("telegram_bot_token")
        admin_id = self.config.get("telegram_admin_id")
        if not token or not admin_id:
            return

        now_wib = datetime.now().strftime("%d/%m/%Y %H:%M WIB")
        msg = (
            "⚠️ *[PERINGATAN: LINK CANVA PRO TIDAK VALID / EXPIRED!]*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🔍 *Penyebab:* {reason}\n"
            f"🔗 *Link Terakhir:* `{self.current_vps_link}`\n"
            f"🕒 *Waktu Deteksi:* `{now_wib}`\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🤖 *Tindakan Bot:* Memulai proses pengambilan link baru dari browser Brave secara mandiri..."
        )
        try:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            requests.post(url, json={
                "chat_id": admin_id,
                "text": msg,
                "parse_mode": "Markdown",
            }, timeout=8)
        except Exception:
            pass

    def show_windows_toast(self, title: str, body: str):
        """Show native Windows notification without flashing a console window."""
        if not self.config.get("notify_windows_toast"):
            return
        try:
            safe_title = (title or "").replace('"', "'").replace("\n", " ")
            safe_body = (body or "").replace('"', "'").replace("\n", " ")
            ps_cmd = (
                '[void][System.Reflection.Assembly]::LoadWithPartialName("System.Windows.Forms");'
                '$n=New-Object System.Windows.Forms.NotifyIcon;'
                '$n.Icon=[System.Drawing.SystemIcons]::Information;'
                f'$n.BalloonTipTitle="{safe_title}";'
                f'$n.BalloonTipText="{safe_body}";'
                '$n.Visible=$True;$n.ShowBalloonTip(4000);Start-Sleep -Milliseconds 1500;$n.Dispose()'
            )
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                creationflags=creation_flags,
            )
            ctypes.windll.user32.MessageBeep(0x00000040)
        except Exception:
            pass

    def _focus_window(self, hwnd: int) -> bool:
        """Reliably bring a window to foreground without un-maximizing it."""
        if not hwnd:
            return False
        user32 = ctypes.windll.user32
        try:
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            fg_hwnd = user32.GetForegroundWindow()
            fg_tid = win32process.GetWindowThreadProcessId(fg_hwnd)[0] if fg_hwnd else 0
            cur_tid = win32api.GetCurrentThreadId()
            attached = False
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                if attached:
                    user32.AttachThreadInput(cur_tid, fg_tid, False)
            return True
        except Exception:
            try:
                win32gui.SetForegroundWindow(hwnd)
                return True
            except Exception:
                return False

    def _click_at(self, x: int, y: int):
        """Perform a clean physical mouse click at screen coordinates (x, y)."""
        user32 = ctypes.windll.user32
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.12)
        user32.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.08)
        user32.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    @staticmethod
    def _get_process_name_for_hwnd(hwnd: int) -> str:
        """Return lowercase executable basename (e.g. 'brave.exe') for a window handle."""
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if not pid:
                return ""
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h_proc = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not h_proc:
                return ""
            try:
                buf = ctypes.create_unicode_buffer(512)
                size = ctypes.c_ulong(512)
                if ctypes.windll.kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(size)):
                    return os.path.basename(buf.value).lower()
            finally:
                ctypes.windll.kernel32.CloseHandle(h_proc)
        except Exception:
            pass
        return ""

    def find_brave_window(self) -> int:
        """Find the main window handle of Brave browser (strictly matching brave.exe)."""
        switch_to_interactive_desktop()
        target_proc = (self.config.get("browser_process_name") or "brave.exe").lower()
        target_cls = self.config.get("browser_window_class") or "Chrome_WidgetWin_1"
        found_hwnds = []

        def enum_cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                cls = win32gui.GetClassName(hwnd)
                if cls == target_cls:
                    proc_name = self._get_process_name_for_hwnd(hwnd)
                    if proc_name != target_proc:
                        return True
                    title = win32gui.GetWindowText(hwnd).lower()
                    rect = win32gui.GetWindowRect(hwnd)
                    width = rect[2] - rect[0]
                    height = rect[3] - rect[1]
                    if width > 400 and height > 300:
                        found_hwnds.append((hwnd, title, rect))
            return True

        user32 = ctypes.windll.user32
        h_default = user32.OpenDesktopW("Default", 0, False, 0x01FF)
        if h_default:
            win32gui.EnumDesktopWindows(h_default, enum_cb, 0)
        else:
            win32gui.EnumWindows(enum_cb, 0)

        # 1. Prioritize Brave window with 'canva' or 'anggota' in title
        for h, t, r in found_hwnds:
            if "canva" in t or "anggota" in t:
                return h

        # 2. Fallback to Brave browser window
        for h, t, r in found_hwnds:
            if "brave" in t:
                return h

        if found_hwnds:
            return found_hwnds[0][0]
        return 0

    def open_canva_in_brave(self) -> bool:
        """Autonomously launch or navigate Brave to canva.com/settings/people."""
        canva_url = self.config.get("canva_settings_url", "https://www.canva.com/settings/people")
        brave_path = self.config.get("brave_exe_path", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe")

        self.log(f"Membuka halaman Canva di Brave: {canva_url}...")
        try:
            if os.path.exists(brave_path):
                subprocess.Popen([brave_path, "--new-tab", canva_url])
            else:
                os.startfile(canva_url)
            return True
        except Exception as e:
            self.log(f"Gagal membuka browser Brave: {e}", "error")
            return False

    def trigger_autonomous_browser_refresh(self) -> dict:
        """
        True Autonomous Workflow:
        1. Opens Canva Settings -> People in Brave.
        2. Polls UIAutomation & prioritized Windows Vision OCR until invite button renders.
        3. Clicks 'Tinjau dan undang' / 'Undang anggota' to open modal.
        4. Polls modal until 'Salin tautan undangan' appears, clicks & reads clipboard.
        5. Closes Canva modal + tab (Ctrl+W) safely without touching other tabs.
        6. Syncs fresh link to VPS & sends Telegram alert.
        """
        if self.is_busy_refreshing:
            self.log("Proses auto-refresh sedang berjalan, mohon tunggu sebentar...", "warning")
            return {"success": False, "msg": "Proses auto-refresh sedang berjalan"}

        self.is_busy_refreshing = True
        try:
            switch_to_interactive_desktop()
            user32 = ctypes.windll.user32

            # Step 1: Open Canva in Brave
            self.log("🚀 [Langkah 1/5] Mengarahkan browser Brave ke canva.com/settings/people...")
            self.open_canva_in_brave()
            clear_clipboard()

            # Step 2: Wait for Brave window & Canva SPA to render
            self.log("⏳ [Langkah 2/5] Menunggu halaman Canva dimuat...")
            time.sleep(2.5)

            hwnd = 0
            for _ in range(8):
                hwnd = self.find_brave_window()
                if hwnd:
                    break
                time.sleep(0.8)

            if not hwnd:
                self.log("Gagal menemukan jendela browser Brave (pastikan Brave terbuka / tidak terisolasi desktop).", "error")
                return {"success": False, "msg": "Gagal menemukan jendela browser Brave."}

            self._focus_window(hwnd)
            time.sleep(0.6)

            rect = win32gui.GetWindowRect(hwnd)
            win_x, win_y, win_right, win_bottom = rect
            width = win_right - win_x
            height = win_bottom - win_y

            # Step 3: Find & Click 'Tinjau dan undang' / 'Undang anggota' (poll up to ~12s)
            self.log("🔍 [Langkah 3/5] Mencari tombol 'Tinjau dan undang' / 'Undang anggota'...")
            invite_keywords = [
                "tinjau dan undang",
                "review and invite",
                "undang anggota",
                "invite members",
                "undang ke tim",
                "undang orang",
                "invite people",
            ]
            invite_excludes = [
                "sepertinya",
                "bekerja sama",
                "coba undang",
                "membagikan",
                "sekolah",
                "pelajari",
            ]

            clicked_invite = False
            for attempt in range(8):
                hwnd = self.find_brave_window() or hwnd
                self._focus_window(hwnd)
                rect = win32gui.GetWindowRect(hwnd)

                if HAS_UIAUTOMATION:
                    try:
                        brave_ctrl = auto.ControlFromHandle(hwnd)
                        if brave_ctrl:
                            invite_btn = auto.FindControl(
                                brave_ctrl,
                                lambda c, d: c.ControlType in (auto.ControlType.ButtonControl, auto.ControlType.HyperlinkControl)
                                and any(k in (c.Name or "").lower() for k in invite_keywords)
                                and not any(ex in (c.Name or "").lower() for ex in invite_excludes)
                            )
                            if invite_btn:
                                self.log(f"UIAutomation menemukan tombol '{invite_btn.Name}'. Mengklik...")
                                invite_btn.Click(simulateMove=False)
                                clicked_invite = True
                                break
                    except Exception as e:
                        logger.debug(f"UIAutomation invite error: {e}")

                ocr_btn = find_button_via_ocr(
                    rect,
                    invite_keywords,
                    exclude_keywords=invite_excludes,
                    min_y_ratio=0.12,
                    max_y_ratio=0.92,
                )
                if ocr_btn:
                    inv_x, inv_y, btn_text = ocr_btn
                    self.log(f"Vision OCR menemukan tombol '{btn_text}' di ({inv_x}, {inv_y}). Mengklik...")
                    self._click_at(inv_x, inv_y)
                    clicked_invite = True
                    break

                if attempt < 7:
                    time.sleep(1.3)

            if not clicked_invite:
                cur_title = (win32gui.GetWindowText(hwnd) or "").lower()
                if "canva" not in cur_title and "anggota" not in cur_title:
                    msg = (
                        f"Tab Canva belum terbuka/fokus di Brave (tab aktif: '{cur_title[:45]}'). "
                        "Membatalkan klik agar tab lain tidak terganggu."
                    )
                    self.log(msg, "warning")
                    return {"success": False, "msg": msg}
                rel_inv_x = self.config.get("relative_invite_btn_x", 0.74)
                rel_inv_y = self.config.get("relative_invite_btn_y", 0.22)
                inv_x = int(win_x + (width * rel_inv_x))
                inv_y = int(win_y + (height * rel_inv_y))
                self.log(f"Tombol tidak terdeteksi OCR, mencoba klik fallback di ({inv_x}, {inv_y})...", "warning")
                self._click_at(inv_x, inv_y)

            time.sleep(1.3)

            # Step 4: Find & Click 'Salin tautan undangan' / 'Salin tautan' inside Modal (poll up to ~8s)
            self.log("📋 [Langkah 4/5] Memindai modal untuk tombol 'Salin tautan undangan'...")
            copy_keywords = [
                "salin tautan undangan",
                "salin tautan lmdangan",
                "salin tautan",
                "copy invite link",
                "copy link",
                "dapatkan tautan",
            ]
            copy_excludes = [
                "undang melalui tautan",
                "undang lewat",
                "masukkan alamat",
                "melalui kode",
            ]

            clicked_copy = False
            copy_coords = None
            for attempt in range(6):
                rect = win32gui.GetWindowRect(hwnd)

                if HAS_UIAUTOMATION:
                    try:
                        brave_ctrl = auto.ControlFromHandle(hwnd)
                        if brave_ctrl:
                            copy_btn = auto.FindControl(
                                brave_ctrl,
                                lambda c, d: c.ControlType in (auto.ControlType.ButtonControl, auto.ControlType.HyperlinkControl)
                                and any(k in (c.Name or "").lower() for k in copy_keywords)
                                and not any(ex in (c.Name or "").lower() for ex in copy_excludes)
                            )
                            if copy_btn:
                                self.log(f"UIAutomation menemukan tombol '{copy_btn.Name}'. Mengklik...")
                                copy_btn.Click(simulateMove=False)
                                clicked_copy = True
                                break
                    except Exception as e:
                        logger.debug(f"UIAutomation copy error: {e}")

                ocr_copy = find_button_via_ocr(
                    rect,
                    copy_keywords + ["salin"],
                    exclude_keywords=copy_excludes,
                    min_y_ratio=0.18,
                    max_y_ratio=0.88,
                )
                if ocr_copy:
                    copy_x, copy_y, btn_text = ocr_copy
                    copy_coords = (copy_x, copy_y)
                    self.log(f"Vision OCR menemukan tombol '{btn_text}' di ({copy_x}, {copy_y}). Mengklik...")
                    self._click_at(copy_x, copy_y)
                    clicked_copy = True
                    break

                if attempt < 5:
                    time.sleep(1.0)

            if not clicked_copy:
                rel_copy_x = self.config.get("relative_copy_btn_x", 0.408)
                rel_copy_y = self.config.get("relative_copy_btn_y", 0.485)
                copy_x = int(win_x + (width * rel_copy_x))
                copy_y = int(win_y + (height * rel_copy_y))
                copy_coords = (copy_x, copy_y)
                self.log(f"Mencoba klik fallback 'Salin tautan' pada modal ({copy_x}, {copy_y})...", "warning")
                self._click_at(copy_x, copy_y)

            # Step 5: Poll Clipboard cleanly up to 4.5s (with 1 click retry if needed)
            self.log("🔍 [Langkah 5/5] Membaca tautan undangan Canva dari clipboard...")
            extracted = ""
            for i in range(14):
                new_clip = get_clipboard_text()
                extracted = extract_canva_invite_link(new_clip)
                if extracted:
                    break
                if i == 6 and copy_coords:
                    self.log("Clipboard belum terisi, mencoba klik ulang tombol 'Salin tautan'...", "warning")
                    self._click_at(copy_coords[0], copy_coords[1])
                time.sleep(0.3)

            # Close Modal with Escape, then close ONLY the active Canva tab (Ctrl + W)
            try:
                user32.keybd_event(win32con.VK_ESCAPE, 0, 0, 0)
                time.sleep(0.06)
                user32.keybd_event(win32con.VK_ESCAPE, 0, win32con.KEYEVENTF_KEYUP, 0)
                time.sleep(0.25)
            except Exception:
                pass

            self.log("🌐 Menutup tab Canva di browser Brave (Ctrl + W)...")
            try:
                self._focus_window(hwnd)
                time.sleep(0.2)
                fg_title = (win32gui.GetWindowText(hwnd) or "").lower()
                if "canva" in fg_title or "anggota" in fg_title:
                    user32.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
                    time.sleep(0.05)
                    user32.keybd_event(0x57, 0, 0, 0)  # 'W'
                    time.sleep(0.08)
                    user32.keybd_event(0x57, 0, win32con.KEYEVENTF_KEYUP, 0)
                    time.sleep(0.05)
                    user32.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
                    time.sleep(0.4)
                    self.log("✅ Tab Canva berhasil ditutup. Tab browser lainnya tetap aman.")
                else:
                    self.log(f"⚠️ Judul tab aktif bukan Canva ('{fg_title[:40]}'), melewati Ctrl+W demi keamanan tab lain.", "warning")
            except Exception as e:
                self.log(f"Peringatan saat menutup tab: {e}", "warning")

            if extracted:
                self.log(f"🎉 SUKSES! Link Canva baru berhasil disalin: {extracted[:60]}...")
                synced = self.sync_link_to_vps(extracted, source="Brave Autonomous Vision Agent")
                return {
                    "success": True,
                    "link": extracted,
                    "synced": synced,
                    "msg": "Link Canva baru berhasil diambil dan disinkronkan ke VPS!"
                }
            else:
                return {
                    "success": False,
                    "msg": "Tombol telah diklik namun link Canva belum tersalin. Pastikan akun Canva Anda sedang login di Brave."
                }
        except Exception as e:
            self.log(f"Error saat otomatisasi browser: {e}", "error")
            return {"success": False, "msg": str(e)}
        finally:
            self.is_busy_refreshing = False

    def trigger_browser_refresh(self) -> dict:
        """Alias for trigger_autonomous_browser_refresh."""
        return self.trigger_autonomous_browser_refresh()

    def start_clipboard_watcher(self):
        """Background thread that instantly uploads any Canva link copied by the user."""
        def watcher_loop():
            self.log("Clipboard Sniffer Aktif: Mendeteksi link Canva secara instan...")
            last_text = ""
            while self.running:
                try:
                    text = get_clipboard_text()
                    if text and text != last_text:
                        last_text = text
                        link = extract_canva_invite_link(text)
                        if link and link != self.current_vps_link:
                            self.log(f"📋 Terdeteksi link Canva baru di papan klip: {link[:55]}...")
                            self.sync_link_to_vps(link, source="Deteksi Clipboard Pengguna")
                except Exception as e:
                    logger.debug(f"Clipboard watcher error: {e}")
                time.sleep(0.5)

        self._watcher_thread = threading.Thread(target=watcher_loop, daemon=True, name="ClipboardWatcher")
        self._watcher_thread.start()

    def start_health_monitor(self):
        """
        Periodic background health check & 20-Hour Auto-Renewal Daemon.
        Ensures Canva links are renewed before the 20-hour / 30-day limits expire!
        """
        def monitor_loop():
            interval_min = self.config.get("check_interval_seconds", 1800) // 60
            self.log(f"Link Health & Expiry Daemon Aktif: Mengecek setiap {interval_min} menit (Maksimal Usia: 20 Jam)...")
            while self.running:
                try:
                    # 1. Refresh info from VPS
                    self.get_vps_settings()
                    if self.current_vps_link:
                        res = self.check_link_validity(self.current_vps_link)
                        self.last_check_time = datetime.now()

                        # Check link age limit (Canva invite links expire)
                        last_sync_str = self.config.get("last_synced_timestamp", "")
                        is_too_old = False
                        if last_sync_str:
                            try:
                                last_sync_dt = datetime.fromisoformat(last_sync_str)
                                max_hours = self.config.get("max_link_age_hours", 20)
                                if datetime.now() - last_sync_dt > timedelta(hours=max_hours):
                                    is_too_old = True
                                    self.log(f"⏰ Link Canva telah berumur lebih dari {max_hours} jam. Memerlukan regenerasi link baru...", "warning")
                            except Exception:
                                pass

                        if res.get("valid") and not is_too_old:
                            self.link_status = "🟢 Link Aktif & Valid"
                            self.log(f"Health Check: Link Canva aktif ({res.get('reason')})")
                        else:
                            reason = "Batas Waktu 20 Jam Tercapai" if is_too_old else res.get("reason", "Expired")
                            self.link_status = f"🔴 {reason}"
                            self.log(f"Health Check: {reason}! Memulai auto-refresh mandiri...", "warning")
                            self.notify_telegram_alert(reason)

                            # Trigger autonomous refresh in background!
                            if self.config.get("auto_click_enabled"):
                                self.trigger_autonomous_browser_refresh()
                except Exception as e:
                    logger.debug(f"Health monitor loop error: {e}")

                interval = max(300, int(self.config.get("check_interval_seconds", 1800)))
                for _ in range(interval // 5):
                    if not self.running:
                        break
                    time.sleep(5)

        self._monitor_thread = threading.Thread(target=monitor_loop, daemon=True, name="HealthMonitor")
        self._monitor_thread.start()

    def start(self):
        """Start all background sync and monitor services."""
        if self.running:
            return
        self.running = True
        self.log("Memulai Canva Sync Engine (Autonomous Agent Mode)...")
        self.get_vps_settings()
        self.start_clipboard_watcher()
        self.start_health_monitor()
        self.log("Canva Sync Engine berhasil berjalan di background!")

    def stop(self):
        """Stop background services."""
        self.running = False
        self.log("Canva Sync Engine dihentikan.")
