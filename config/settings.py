"""
Global settings module - loads environment variables and provides
configuration access to all components.
"""
import os
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

# WIB (Waktu Indonesia Barat = UTC+7) Timezone definition
WIB_TZ = timezone(timedelta(hours=7))

def get_wib_now() -> datetime:
    """Return current datetime explicitly synchronized to WIB (UTC+7)."""
    return datetime.now(timezone.utc).astimezone(WIB_TZ)


# Load .env file
ENV_PATH = Path(__file__).parent / ".env"
load_dotenv(ENV_PATH)

def _safe_int(val: str, default: int = 0) -> int:
    try:
        s = str(val).strip() if val is not None else ""
        return int(s) if s else default
    except (ValueError, TypeError):
        return default

# ── Bot Tokens ──────────────────────────────────────────────
ORDER_BOT_TOKEN = os.getenv("ORDER_BOT_TOKEN", "").strip()
STOCK_BOT_TOKEN = os.getenv("STOCK_BOT_TOKEN", "").strip()

# ── DigitalCore Reseller API ────────────────────────────────
DIGITALCORE_API_KEY = os.getenv("DIGITALCORE_API_KEY", "c998239b-314b-4da8-97dd-c8e42d892d4d").strip()
DIGITALCORE_BASE_URL = os.getenv("DIGITALCORE_BASE_URL", "https://digitalcore.top").strip()

# ── Prime Digital AI Reseller API ───────────────────────────
PRIME_DIGITAL_API_KEY = os.getenv("PRIME_DIGITAL_API_KEY", "psk_046728128253e12b0559af2f7bbf0a008b26357ba34820c7").strip()
PRIME_DIGITAL_BASE_URL = os.getenv("PRIME_DIGITAL_BASE_URL", "https://prime-digital-ai.com/api/v1").strip()

# ── Blaze OTT Shop Reseller API ─────────────────────────────
BLAZE_API_KEY = os.getenv("BLAZE_API_KEY", "blaze_sk__e0liTbIn1dca3ppMIm0AQ0H1LL9FQn8SVYM6Vlq8W4").strip()
BLAZE_BASE_URL = os.getenv("BLAZE_BASE_URL", "https://api.blazecloud.host").strip()

# ── Nexvora Digital Shop Reseller API ───────────────────────
NEXVORA_API_KEY = os.getenv("NEXVORA_API_KEY", "").strip()
NEXVORA_BASE_URL = os.getenv("NEXVORA_BASE_URL", "http://14.128.14.249:8080/shop-api/v1").strip()

# ── Nanolaroma Store Reseller API v1 ────────────────────────
NANOLAROMA_API_KEY = os.getenv("NANOLAROMA_API_KEY", "").strip()
NANOLAROMA_BASE_URL = os.getenv("NANOLAROMA_BASE_URL", "https://nanolaroma.com/api/v1").strip()


# ── Userbot (Telethon) ──────────────────────────────────────
TELEGRAM_API_ID = _safe_int(os.getenv("TELEGRAM_API_ID", "0"), 0)
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH", "").strip()
TELEGRAM_PHONE = os.getenv("TELEGRAM_PHONE", "").strip()

# ── Admin ───────────────────────────────────────────────────
ADMIN_USER_ID = _safe_int(os.getenv("ADMIN_USER_ID", "0"), 0)

# ── Dashboard ───────────────────────────────────────────────
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT = _safe_int(os.getenv("DASHBOARD_PORT", "8080"), 8080)
DASHBOARD_USERNAME = os.getenv("DASHBOARD_USERNAME", "admin")
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "changeme123")

# ── Scanner ─────────────────────────────────────────────────
SCAN_INTERVAL = _safe_int(os.getenv("SCAN_INTERVAL", "300"), 300)

# ── Paths ───────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent
DB_PATH = BASE_DIR / "data" / "dropship.db"
SESSION_DIR = BASE_DIR / "sessions"
SUPPLIERS_CONFIG = Path(__file__).parent / "suppliers.json"
LOGS_DIR = BASE_DIR / "logs"

# Ensure directories exist
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
SESSION_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def load_suppliers() -> list[dict]:
    """Load supplier configurations from JSON file."""
    if SUPPLIERS_CONFIG.exists():
        with open(SUPPLIERS_CONFIG, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_suppliers(suppliers: list[dict]) -> None:
    """Save supplier configurations to JSON file."""
    with open(SUPPLIERS_CONFIG, "w", encoding="utf-8") as f:
        json.dump(suppliers, f, indent=2, ensure_ascii=False)
