"""
Menu icons and Telegram Custom Animated Emoji management for dropship-bot.
Provides centralized icon configuration, caching, safe Telegram HTML escaping,
and plain text extraction for inline keyboard buttons.
"""
import re
import html
import logging
from typing import Optional

logger = logging.getLogger("dropship.menu_icons")

DEFAULT_ICONS = {
    # Main menu buttons
    "icon_menu_store": "🛍️",
    "icon_menu_orders": "🧾",
    "icon_menu_balance": "💳",
    "icon_menu_notifications": "🔔",
    "icon_menu_lang": "🌐",
    "icon_menu_support": "💬",
    "icon_menu_api": "⚡",
    "icon_menu_home": "🏠",
    "icon_menu_back": "↩️",
    "icon_menu_refresh": "🔄",
    # Category filters
    "icon_cat_all": "🌟",
    "icon_cat_ai": "🤖",
    "icon_cat_api": "⚡",
    "icon_cat_stream": "▶️",
    "icon_cat_vpn": "🔐",
    "icon_cat_prod": "💼",
}

# In-memory caches
_CACHED_ICONS: dict[str, str] = {}
_CACHE_INITIALIZED: bool = False
_CACHED_WELCOME_TEXT: Optional[str] = None
_CACHED_TEST_MODE: bool = False
_CACHED_AUTO_CONFIRM: bool = False

# Regex matching valid Telegram HTML tags
_TG_TAG_PATTERN = re.compile(
    r'(<tg-emoji\s+emoji-id="[0-9]+">.*?</tg-emoji>'
    r'|<a\s+href="[^"]*">.*?</a>'
    r'|</?(?:b|strong|i|em|u|ins|s|strike|del|tg-spoiler|code|pre|blockquote(?:\s+expandable)?)>)',
    re.IGNORECASE | re.DOTALL
)


def safe_telegram_html(text: str) -> str:
    """
    Safely escapes arbitrary user text to valid Telegram HTML:
    - Preserves native Telegram animated emojis (<tg-emoji emoji-id="...">...</tg-emoji>).
    - Preserves standard formatting tags (<b>, <i>, <code>, <blockquote>, <blockquote expandable>).
    - Escapes loose '&', '<', '>' outside valid tags to prevent TelegramBadRequest parse errors.
    - Supports user shorthand: [emoji:ID:fallback] or tg:ID -> <tg-emoji emoji-id="ID">fallback</tg-emoji>.
    """
    if not text:
        return ""

    while "&amp;" in text:
        text = text.replace("&amp;", "&")
    # Convert shorthand formats if user entered them:
    # 1. [emoji:123456789:⚡] -> <tg-emoji emoji-id="123456789">⚡</tg-emoji>
    text = re.sub(
        r'\[emoji:(\d+):?([^\]]*)\]',
        lambda m: f'<tg-emoji emoji-id="{m.group(1)}">{m.group(2) or "⭐"}</tg-emoji>',
        text
    )
    # 2. tg-emoji://123456789 or tg:123456789
    text = re.sub(
        r'(?:tg-emoji://|tg:)(\d+)',
        r'<tg-emoji emoji-id="\1">⭐</tg-emoji>',
        text
    )

    tokens = []

    def _stash_tag(m):
        tokens.append(m.group(0))
        return f"___TG_TAG_{len(tokens)-1}___"

    # Stash valid tags
    stashed = _TG_TAG_PATTERN.sub(_stash_tag, text)

    # Escape the rest (raw &, <, >)
    escaped = html.escape(stashed, quote=False)

    # Restore valid tags
    for i, orig_tag in enumerate(tokens):
        escaped = escaped.replace(f"___TG_TAG_{i}___", orig_tag)

    return escaped


def clean_button_text(text: str) -> str:
    """
    Strips HTML tags like <tg-emoji emoji-id="...">⭐</tg-emoji> -> ⭐
    from inline keyboard button text because Telegram InlineKeyboardButton.text
    is strictly plain text (does not parse HTML entities).
    """
    if not text:
        return ""
    # Extract inner fallback emoji from <tg-emoji ...>EMOJI</tg-emoji>
    text = re.sub(r'<tg-emoji\s+emoji-id="[0-9]+">(.*?)</tg-emoji>', r'\1', text, flags=re.IGNORECASE)
    # Strip any other HTML tags
    text = re.sub(r'<[^>]+>', '', text)
    return text.strip()


def format_tg_emoji(emoji_str: str, for_html: bool = True) -> str:
    """
    Format an emoji string appropriately:
    - If for_html=True: preserves or wraps custom emoji ID as <tg-emoji>.
    - If for_html=False (for buttons): extracts clean plain unicode emoji.
    """
    if not emoji_str:
        return "📦"
    s = emoji_str.strip()
    if s.isdigit():
        return f'<tg-emoji emoji-id="{s}">⭐</tg-emoji>' if for_html else "⭐"
    if "<tg-emoji" in s:
        return s if for_html else clean_button_text(s)
    return s


async def load_menu_icons(db) -> dict[str, str]:
    """Load all menu icon settings and system config from app_settings."""
    global _CACHED_ICONS, _CACHE_INITIALIZED, _CACHED_WELCOME_TEXT, _CACHED_TEST_MODE, _CACHED_AUTO_CONFIRM
    icons = dict(DEFAULT_ICONS)
    if db:
        try:
            for k in DEFAULT_ICONS.keys():
                val = await db.get_setting(k, "")
                if val and val.strip():
                    icons[k] = val.strip()

            welcome_val = await db.get_setting("bot_welcome_text", "")
            _CACHED_WELCOME_TEXT = welcome_val.strip() if welcome_val and welcome_val.strip() else None

            test_val = await db.get_setting("test_mode", "0")
            _CACHED_TEST_MODE = test_val in ("1", "true", "True")

            auto_conf = await db.get_setting("auto_confirm_payment", "0")
            _CACHED_AUTO_CONFIRM = auto_conf in ("1", "true", "True")

            try:
                from core.bot_panels import load_bot_panels
                await load_bot_panels(db)
            except Exception as bpe:
                logger.debug(f"bot_panels load notice: {bpe}")
        except Exception as e:
            logger.warning(f"Error loading settings from DB: {e}")
    _CACHED_ICONS = icons
    _CACHE_INITIALIZED = True
    return _CACHED_ICONS


def get_icon(key: str) -> str:
    """Get raw icon string (may contain <tg-emoji> or unicode emoji)."""
    return _CACHED_ICONS.get(key, DEFAULT_ICONS.get(key, ""))


def get_button_icon(key: str) -> str:
    """Get clean icon for Telegram inline buttons (plain text without HTML tags)."""
    raw = get_icon(key)
    return clean_button_text(raw) or DEFAULT_ICONS.get(key, "")


def get_welcome_text() -> Optional[str]:
    """Get custom main menu welcome text if set."""
    try:
        from core.bot_panels import get_panel_desc
        desc = get_panel_desc("main", lang="en")
        if desc and desc.strip():
            return desc
    except Exception:
        pass
    return _CACHED_WELCOME_TEXT


async def set_welcome_text(db, text: str):
    """Set custom main menu welcome text in DB and cache."""
    global _CACHED_WELCOME_TEXT
    val = (text or "").strip()
    _CACHED_WELCOME_TEXT = val if val else None
    if db:
        await db.set_setting("bot_welcome_text", val)


def get_test_mode() -> bool:
    """Check if sandbox/test mode is active."""
    return _CACHED_TEST_MODE


async def set_test_mode(db, enabled: bool):
    """Set test mode in DB and cache."""
    global _CACHED_TEST_MODE
    _CACHED_TEST_MODE = bool(enabled)
    if db:
        await db.set_setting("test_mode", "1" if enabled else "0")


def get_auto_confirm_payment() -> bool:
    """Check if auto-confirm payment is active."""
    return _CACHED_AUTO_CONFIRM


async def set_auto_confirm_payment(db, enabled: bool):
    """Set auto confirm payment in DB and cache."""
    global _CACHED_AUTO_CONFIRM
    _CACHED_AUTO_CONFIRM = bool(enabled)
    if db:
        await db.set_setting("auto_confirm_payment", "1" if enabled else "0")


def invalidate_icons_cache():
    """Clear memory cache so next call refreshes from DB."""
    global _CACHE_INITIALIZED, _CACHED_WELCOME_TEXT, _CACHED_TEST_MODE, _CACHED_AUTO_CONFIRM
    _CACHE_INITIALIZED = False
    _CACHED_ICONS.clear()
    _CACHED_WELCOME_TEXT = None
    _CACHED_TEST_MODE = False
    _CACHED_AUTO_CONFIRM = False
    try:
        from core.bot_panels import invalidate_panels_cache
        invalidate_panels_cache()
    except Exception:
        pass

