"""
Channel Gate, Mandatory Force-Join Verification, and Broadcast Studio Engine.

Shared across:
  - Order Bot (Store Bot): enforces Force-Join for new & returning users, handles
    fjoin:* verification callbacks, preserves /start deep links, and auto-invalidates
    cache when a member leaves the channel.
  - Stock Bot (Bot Utama Admin): auto-binds when promoted to channel admin, manages
    channel settings & toggles, and dispatches rich broadcasts (text/photo/pin/stock).
  - Web Dashboard: reads/updates configuration, probes bot admin health, provides
    dynamic live-stock templates, and logs broadcast history.
"""
from __future__ import annotations

import html
import json
import logging
import re
import time
from typing import Any, Optional, Union

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from bots.common.formatters import normalize_telegram_channel
from config.settings import get_wib_now
from core.currency import get_usd_to_idr_rate
from core.menu_icons import safe_telegram_html

logger = logging.getLogger("dropship.channel_gate")

DEFAULT_CHANNEL_TITLE = "Heyalk Store Information"
DEFAULT_CHANNEL_BIO = (
    "📢 Saluran Resmi Info Restock Akun Premium Real-Time, Flash Sale, "
    "& Klaim Promo Gratis (Canva Pro / CapCut Pro) — Belanja otomatis 24/7 "
    "di @heyalkstore_bot ⚡"
)
DEFAULT_ORDER_BOT_USERNAME = "heyalkstore_bot"
DEFAULT_STOCK_BOT_USERNAME = "heyalk_bot"

# In-memory TTL verification cache: {user_id: expire_monotonic_ts}
_VERIFIED_CACHE: dict[int, float] = {}
_VERIFIED_TTL_SECONDS = 60.0

# Pending deep-link payloads captured when /start <param> hits the gate
_PENDING_START_PAYLOAD: dict[int, str] = {}

# Cached bot usernames to avoid repeated get_me calls
_BOT_USERNAME_CACHE: dict[int, str] = {}

# Throttle fail-open admin alert to once per hour
_LAST_ADMIN_ALERT_TS: float = 0.0
_ADMIN_ALERT_COOLDOWN_SECONDS = 3600.0

_UNCONFIGURED_VALUES = {
    "",
    "none",
    "off",
    "disable",
    "disabled",
    "false",
    "@none",
    "-",
}


# ── Cache & Deep-Link Payload Helpers ───────────────────────────────


def invalidate_user_verification(user_id: int) -> None:
    """Remove a user from the in-memory verification cache immediately."""
    try:
        _VERIFIED_CACHE.pop(int(user_id), None)
    except Exception:
        pass


def clear_verification_cache() -> None:
    """Clear all cached channel membership records (e.g. after channel config change)."""
    _VERIFIED_CACHE.clear()


def save_pending_start_payload(user_id: int, payload: str) -> None:
    """Remember deep-link payload across the force-join gate."""
    cleaned = (payload or "").strip()
    if cleaned:
        _PENDING_START_PAYLOAD[int(user_id)] = cleaned[:64]


def peek_pending_start_payload(user_id: int) -> str:
    """Read pending deep-link payload without clearing it."""
    return _PENDING_START_PAYLOAD.get(int(user_id), "")


def pop_pending_start_payload(user_id: int) -> str:
    """Consume and return pending deep-link payload once user passes verification."""
    return _PENDING_START_PAYLOAD.pop(int(user_id), "")


# ── Channel Normalization & Config Helpers ──────────────────────────


def is_channel_configured(raw_channel: str) -> bool:
    """Return True if raw_channel points to a real channel target (not disabled/bot/title with spaces)."""
    val = (raw_channel or "").strip()
    if not val:
        return False
    if any(ch.isspace() for ch in val):
        return False
    low = val.lower()
    if low in _UNCONFIGURED_VALUES:
        return False
    if low.endswith("bot") and not val.lstrip("-").isdigit():
        return False
    # Ignore private invite-only t.me/+ link when stored accidentally as target ID
    if "t.me/+" in low or "joinchat/" in low:
        return False
    return True


def validate_channel_input(raw_channel: str) -> tuple[bool, str, str]:
    """
    Validate & normalize a Telegram channel target entered by the admin.
    Returns (is_valid, normalized_value, error_message).
    """
    val = (raw_channel or "").strip()
    if not val or val.lower() in _UNCONFIGURED_VALUES:
        return True, "none", ""

    low = val.lower()
    if "t.me/+" in low or "joinchat/" in low:
        return (
            False,
            "",
            "Link invite privat (t.me/+...) masukkan di kolom 'Link Invite Channel', bukan di Target ID Channel. "
            "Untuk Target ID channel privat, cukup kirim 1 pesan apa saja di channel 'Heyalk Store Information' "
            "(setelah bot online & menjadi Admin) atau forward 1 pesan channel ke @heyalk_bot agar ID (-100...) terisi otomatis!",
        )

    # Extract @username cleanly if a clean public URL https://t.me/username was pasted
    if ("t.me/" in low) and not any(ch.isspace() for ch in val):
        part = val.rstrip("/").split("/")[-1].strip()
        if part and not part.startswith("+"):
            val = f"@{part.lstrip('@')}"
            low = val.lower()

    if any(ch.isspace() for ch in val):
        clean_disp = val.lstrip("@")
        return (
            False,
            "",
            f"'{clean_disp}' adalah NAMA tampilan channel (mengandung spasi), bukan Target ID/@username Telegram. "
            "Masukkan @username publik tanpa spasi (contoh: @heyalkstoreinfo) atau ID angka (-100...). "
            "Cara termudah: cukup post 1 pesan apa saja di channel 'Heyalk Store Information' atau forward 1 pesan ke @heyalk_bot agar terhubung otomatis!",
        )

    if low.endswith("bot") and not val.lstrip("-").isdigit():
        return False, "", "Target channel tidak boleh berupa username bot. Masukkan @username channel atau Chat ID (-100...)."

    if val.lstrip("-").isdigit():
        if not val.startswith("-100") and not val.startswith("-"):
            return False, "", "Chat ID Channel Telegram harus diawali -100 (contoh: -1002345678901)."
        return True, val, ""

    clean_user = val.lstrip("@")
    if not re.match(r"^[A-Za-z][A-Za-z0-9_]{3,31}$", clean_user):
        return (
            False,
            "",
            "Username channel Telegram harus diawali huruf, minimal 5 karakter, dan hanya boleh huruf, angka, atau underscore (_).",
        )
    return True, f"@{clean_user}", ""


def extract_invite_link_from_channel(raw_channel: str, saved_invite_link: str = "") -> str:
    """Derive a clickable join URL for Telegram inline buttons."""
    saved = (saved_invite_link or "").strip()
    if saved and not any(ch.isspace() for ch in saved):
        if saved.startswith("http://") or saved.startswith("https://"):
            return saved
        if saved.startswith("t.me/"):
            return f"https://{saved}"

    val = (raw_channel or "").strip()
    if val and not any(ch.isspace() for ch in val):
        if val.startswith("http://") or val.startswith("https://"):
            return val
        if val.startswith("t.me/"):
            return f"https://{val}"
        if val.startswith("@") and len(val) > 1:
            return f"https://t.me/{val[1:]}"
    return ""


async def get_channel_gate_config(db) -> dict[str, Any]:
    """Read complete Channel & Force-Join configuration from app_settings."""
    raw_channel = (await db.get_setting("payment_store_channel", "")).strip()
    channel_title = (await db.get_setting("store_channel_title", DEFAULT_CHANNEL_TITLE)).strip() or DEFAULT_CHANNEL_TITLE
    saved_invite = (await db.get_setting("store_channel_invite_link", "")).strip()
    enabled_str = (await db.get_setting("force_join_enabled", "1")).strip()
    welcome_bonus_str = (await db.get_setting("force_join_welcome_bonus", "1")).strip()
    preferred_bot = (await db.get_setting("broadcast_preferred_bot", "stock_bot")).strip() or "stock_bot"
    custom_note_id = (await db.get_setting("force_join_custom_note_id", "")).strip()
    custom_note_en = (await db.get_setting("force_join_custom_note_en", "")).strip()
    verified_count_str = (await db.get_setting("channel_verified_count", "0")).strip()

    try:
        verified_count = int(verified_count_str or 0)
    except ValueError:
        verified_count = 0

    if not verified_count:
        try:
            raw_users = await db.get_setting("channel_verified_users_json", "[]")
            parsed = json.loads(raw_users or "[]")
            if isinstance(parsed, list):
                verified_count = len(parsed)
        except Exception:
            pass

    configured = is_channel_configured(raw_channel)
    # Handle legacy default placeholder safely: "@heyalk_store" was seeded in get_payment_settings()
    # when not explicitly configured yet, unless invite link exists or it was explicitly saved.
    channel_target: Union[str, int, None] = (
        normalize_telegram_channel(raw_channel) if configured else None
    )
    invite_link = extract_invite_link_from_channel(raw_channel, saved_invite)

    enabled = enabled_str == "1"
    if preferred_bot not in ("stock_bot", "order_bot"):
        preferred_bot = "stock_bot"

    return {
        "enabled": enabled,
        "is_configured": configured,
        "raw_channel": raw_channel,
        "channel_target": channel_target,
        "channel_title": channel_title,
        "channel_bio": DEFAULT_CHANNEL_BIO,
        "invite_link": invite_link,
        "welcome_bonus": welcome_bonus_str == "1",
        "preferred_bot": preferred_bot,
        "custom_note_id": custom_note_id,
        "custom_note_en": custom_note_en,
        "verified_count": verified_count,
    }


async def save_channel_gate_config(db, updates: dict[str, Any]) -> dict[str, Any]:
    """Persist channel & force-join configuration updates and invalidate cache."""
    if "channel" in updates or "payment_store_channel" in updates:
        raw_ch = str(updates.get("channel") if "channel" in updates else updates.get("payment_store_channel") or "").strip()
        ok, norm_ch, err_msg = validate_channel_input(raw_ch)
        if not ok:
            raise ValueError(err_msg)
        await db.set_setting("payment_store_channel", norm_ch)

    if "channel_title" in updates or "store_channel_title" in updates:
        title = str(updates.get("channel_title") if "channel_title" in updates else updates.get("store_channel_title") or "").strip()
        await db.set_setting("store_channel_title", title or DEFAULT_CHANNEL_TITLE)

    if "invite_link" in updates or "store_channel_invite_link" in updates:
        link = str(updates.get("invite_link") if "invite_link" in updates else updates.get("store_channel_invite_link") or "").strip()
        if link:
            if any(ch.isspace() for ch in link):
                raise ValueError(
                    "Link Invite Channel tidak boleh mengandung spasi. Gunakan format https://t.me/+... atau https://t.me/usernamechannel."
                )
            if not link.startswith("http") and link.startswith("t.me/"):
                link = f"https://{link}"
            elif not link.startswith(("http://", "https://")):
                raise ValueError("Link Invite Channel harus diawali https://t.me/...")
        await db.set_setting("store_channel_invite_link", link)

    if "enabled" in updates or "force_join_enabled" in updates:
        val = updates.get("enabled") if "enabled" in updates else updates.get("force_join_enabled")
        is_on = val in (True, 1, "1", "true", "on")
        await db.set_setting("force_join_enabled", "1" if is_on else "0")

    if "welcome_bonus" in updates or "force_join_welcome_bonus" in updates:
        val = updates.get("welcome_bonus") if "welcome_bonus" in updates else updates.get("force_join_welcome_bonus")
        is_on = val in (True, 1, "1", "true", "on")
        await db.set_setting("force_join_welcome_bonus", "1" if is_on else "0")

    if "preferred_bot" in updates or "broadcast_preferred_bot" in updates:
        pref = str(updates.get("preferred_bot") if "preferred_bot" in updates else updates.get("broadcast_preferred_bot") or "stock_bot").strip()
        if pref in ("stock_bot", "order_bot"):
            await db.set_setting("broadcast_preferred_bot", pref)

    if "custom_note_id" in updates or "force_join_custom_note_id" in updates:
        note_id = str(updates.get("custom_note_id") if "custom_note_id" in updates else updates.get("force_join_custom_note_id") or "").strip()
        await db.set_setting("force_join_custom_note_id", note_id)

    if "custom_note_en" in updates or "force_join_custom_note_en" in updates:
        note_en = str(updates.get("custom_note_en") if "custom_note_en" in updates else updates.get("force_join_custom_note_en") or "").strip()
        await db.set_setting("force_join_custom_note_en", note_en)

    clear_verification_cache()
    return await get_channel_gate_config(db)


async def mark_user_verified_in_db(
    db,
    user_id: int,
    username: str = "",
    first_name: str = "",
) -> bool:
    """
    Record a user who successfully passed channel verification.
    Returns True if this is their first verified entry, False otherwise.
    """
    uid = int(user_id)
    _VERIFIED_CACHE[uid] = time.monotonic() + _VERIFIED_TTL_SECONDS
    try:
        raw = await db.get_setting("channel_verified_users_json", "[]")
        users = json.loads(raw or "[]")
        if not isinstance(users, list):
            users = []
    except Exception:
        users = []

    is_new = uid not in users
    if is_new:
        users.append(uid)
        if len(users) > 5000:
            users = users[-5000:]
        try:
            await db.set_setting("channel_verified_users_json", json.dumps(users))
            await db.set_setting("channel_verified_count", str(len(users)))
        except Exception as e:
            logger.debug(f"Failed persisting verified user count: {e}")
    return is_new


# ── Bot Identity & Channel Resolution Helpers ──────────────────────


async def get_bot_username(bot: Optional[Bot], default_username: str) -> str:
    """Safely fetch and cache bot username without crashing offline."""
    if not bot:
        return default_username
    bid = id(bot)
    if bid in _BOT_USERNAME_CACHE:
        return _BOT_USERNAME_CACHE[bid]
    try:
        me = await bot.get_me()
        uname = (me.username or "").lstrip("@").strip() or default_username
        _BOT_USERNAME_CACHE[bid] = uname
        return uname
    except Exception:
        return default_username


async def resolve_store_bot_username(
    db,
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
) -> str:
    """
    Strictly resolve the customer-facing Bot Store username (e.g. 'heyalkstore_bot').
    Never accidentally return Bot Utama (@heyalk_bot) even if ORDER_BOT_TOKEN on server
    was temporarily pointed to the same token as STOCK_BOT_TOKEN.
    """
    custom_store = ""
    if db:
        try:
            custom_store = (await db.get_setting("store_bot_username", "")).strip().lstrip("@")
        except Exception:
            custom_store = ""

    order_uname = ""
    if order_bot:
        order_uname = (await get_bot_username(order_bot, "")).strip().lstrip("@")

    stock_uname = DEFAULT_STOCK_BOT_USERNAME
    if stock_bot:
        stock_uname = (await get_bot_username(stock_bot, DEFAULT_STOCK_BOT_USERNAME)).strip().lstrip("@")

    if (
        not order_uname
        or order_uname.lower() == stock_uname.lower()
        or order_uname.lower() == DEFAULT_STOCK_BOT_USERNAME.lower()
    ):
        return custom_store or DEFAULT_ORDER_BOT_USERNAME

    return order_uname


async def get_promo_cta_flags(db) -> dict[str, Any]:
    """Read active Canva & Slot-2 (CapCut/Custom) promo toggles and channel button labels."""
    canva_enabled = True
    capcut_enabled = True
    capcut_title = "CapCut Pro"
    capcut_subtitle = "Akses Editing Pro Gratis"
    capcut_ch_btn = ""

    if db:
        try:
            canva_cfg = await db.get_canva_promo_settings()
            canva_enabled = canva_cfg.get("enabled", "1") == "1"
        except Exception:
            pass
        try:
            cc_cfg = await db.get_capcut_promo_settings()
            capcut_enabled = cc_cfg.get("enabled", "1") == "1"
            capcut_title = (cc_cfg.get("title") or "CapCut Pro").strip() or "CapCut Pro"
            capcut_subtitle = (cc_cfg.get("subtitle") or "Akses Editing Pro Gratis").strip()
            capcut_ch_btn = (cc_cfg.get("channel_btn_text") or "").strip()
        except Exception:
            pass

    if capcut_ch_btn:
        capcut_label = capcut_ch_btn
    elif "capcut" in capcut_title.lower():
        capcut_label = f"🎬 {capcut_title} Gratis"
    else:
        capcut_label = f"🎁 {capcut_title} Gratis"

    return {
        "canva_enabled": canva_enabled,
        "canva_label": "🎨 Canva Pro Gratis",
        "capcut_enabled": capcut_enabled,
        "capcut_title": capcut_title,
        "capcut_subtitle": capcut_subtitle,
        "capcut_label": capcut_label,
    }


def build_admin_deep_link(bot_username: str) -> str:
    """One-tap Telegram URL to add a bot as Channel Administrator with full needed rights."""
    uname = (bot_username or DEFAULT_ORDER_BOT_USERNAME).lstrip("@").strip()
    return (
        f"https://t.me/{uname}"
        "?startchannel=true"
        "&admin=post_messages+edit_messages+delete_messages+invite_users+pin_messages"
    )


async def ensure_channel_invite_link(
    db,
    channel_target: Union[str, int, None],
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
) -> str:
    """
    Ensure we have a working clickable invite link for public or private channels.
    For private -100... channels where no link is saved yet, tries get_chat /
    create_chat_invite_link / export_chat_invite_link and persists it in DB.
    """
    saved_link = (await db.get_setting("store_channel_invite_link", "")).strip()
    if saved_link.startswith("http://") or saved_link.startswith("https://"):
        return saved_link

    if not channel_target:
        return ""

    if isinstance(channel_target, str) and channel_target.startswith("@"):
        return f"https://t.me/{channel_target[1:]}"

    for bot in (stock_bot, order_bot):
        if not bot:
            continue
        try:
            chat = await bot.get_chat(channel_target)
            if getattr(chat, "title", None):
                await db.set_setting("store_channel_title", chat.title)
            if getattr(chat, "username", None):
                link = f"https://t.me/{chat.username}"
                await db.set_setting("store_channel_invite_link", link)
                return link
            if getattr(chat, "invite_link", None):
                await db.set_setting("store_channel_invite_link", chat.invite_link)
                return chat.invite_link
        except Exception as e:
            logger.debug(f"get_chat invite resolve failed: {e}")

        try:
            created = await bot.create_chat_invite_link(
                channel_target,
                name="Akses Bot Store HeyAlk",
            )
            if created and getattr(created, "invite_link", None):
                await db.set_setting("store_channel_invite_link", created.invite_link)
                return created.invite_link
        except Exception as e:
            logger.debug(f"create_chat_invite_link failed: {e}")

        try:
            exported = await bot.export_chat_invite_link(channel_target)
            if exported:
                await db.set_setting("store_channel_invite_link", exported)
                return exported
        except Exception as e:
            logger.debug(f"export_chat_invite_link failed: {e}")

    return ""


async def _send_throttled_admin_gate_alert(
    stock_bot: Optional[Bot],
    order_bot: Optional[Bot],
    admin_user_id: int,
    channel_target: Any,
    error_reason: str,
) -> None:
    """Alert admin at most once per hour when Force-Join fails open due to missing permissions."""
    global _LAST_ADMIN_ALERT_TS
    if not admin_user_id:
        return
    now_m = time.monotonic()
    if now_m - _LAST_ADMIN_ALERT_TS < _ADMIN_ALERT_COOLDOWN_SECONDS:
        return
    _LAST_ADMIN_ALERT_TS = now_m

    sender = stock_bot or order_bot
    if not sender:
        return

    order_uname = await get_bot_username(order_bot, DEFAULT_ORDER_BOT_USERNAME)
    stock_uname = await get_bot_username(stock_bot, DEFAULT_STOCK_BOT_USERNAME)
    text = (
        "⚠️ <b>PERHATIAN: GATE WAJIB JOIN CHANNEL BELUM BISA MEMVERIFIKASI USER</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📡 Target Channel: <code>{html.escape(str(channel_target))}</code>\n"
        f"❌ Penyebab: <code>{html.escape(str(error_reason)[:180])}</code>\n\n"
        "🛡️ Demi keamanan agar pembeli tidak terkunci, sistem otomatis <b>meloloskan sementara (Fail-Open)</b>.\n\n"
        "💡 <b>Cara Perbaiki Cepat (10 Detik):</b>\n"
        "1. Pastikan Channel <b>Channel Stok &amp; Promo Informasi</b> sudah dibuat.\n"
        "2. Klik tombol di bawah untuk mengangkat Bot Store &amp; Bot Utama sebagai <b>Administrator</b> channel.\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 +Admin Bot Utama (1-Klik)", url=build_admin_deep_link(stock_uname))],
        [InlineKeyboardButton(text="🔗 +Admin Bot Store (1-Klik)", url=build_admin_deep_link(order_uname))],
        [InlineKeyboardButton(text="📢 Buka Menu Channel", callback_data="adm:broadcast_prompt")],
    ])
    try:
        await sender.send_message(admin_user_id, text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.debug(f"Could not notify admin about channel gate fail-open: {e}")


# ── Force-Join Membership Verification ──────────────────────────────


async def check_channel_membership(
    user_id: int,
    db,
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
    bypass_cache: bool = False,
    admin_user_id: int = 0,
) -> tuple[bool, str, dict[str, Any]]:
    """
    Verify whether `user_id` is currently a member of the configured Store Channel.
    Returns (is_allowed, reason_code, channel_config).
    """
    cfg = await get_channel_gate_config(db)

    if admin_user_id and int(user_id) == int(admin_user_id):
        return True, "admin_bypass", cfg

    if not cfg["enabled"]:
        return True, "gate_disabled", cfg

    if not cfg["is_configured"] or not cfg["channel_target"]:
        return True, "channel_unconfigured", cfg

    uid = int(user_id)
    now_m = time.monotonic()
    if not bypass_cache and _VERIFIED_CACHE.get(uid, 0.0) > now_m:
        return True, "cached_member", cfg

    bots = [b for b in (order_bot, stock_bot) if b is not None]
    if not bots:
        return True, "no_bot_instance", cfg

    last_err = ""
    saw_definite_non_member = False

    for bot in bots:
        try:
            member = await bot.get_chat_member(cfg["channel_target"], uid)
            status = str(getattr(member, "status", "")).lower()
            # Enum values in aiogram 3 may look like 'member' or 'ChatMemberStatus.MEMBER'
            if "." in status:
                status = status.split(".")[-1]

            if status in ("creator", "administrator", "member"):
                _VERIFIED_CACHE[uid] = now_m + _VERIFIED_TTL_SECONDS
                return True, "joined", cfg
            if status == "restricted" and bool(getattr(member, "is_member", False)):
                _VERIFIED_CACHE[uid] = now_m + _VERIFIED_TTL_SECONDS
                return True, "joined_restricted", cfg

            # status is 'left' or 'kicked' (or restricted with is_member=False)
            saw_definite_non_member = True
            break
        except Exception as e:
            err_s = str(e)
            last_err = err_s
            low_e = err_s.lower()
            # In Telegram Bot API, "user not found" for a valid channel means user never joined
            if "user not found" in low_e or "participant_id_invalid" in low_e:
                saw_definite_non_member = True
                break
            logger.debug(f"get_chat_member check error via bot for {cfg['channel_target']}: {err_s}")
            continue

    if saw_definite_non_member:
        invalidate_user_verification(uid)
        if not cfg["invite_link"]:
            resolved = await ensure_channel_invite_link(
                db, cfg["channel_target"], order_bot=order_bot, stock_bot=stock_bot
            )
            if resolved:
                cfg["invite_link"] = resolved
        if not cfg["invite_link"]:
            # Never lock a user into an unclickable wall if no link can be resolved
            logger.warning(
                f"Channel {cfg['channel_target']} has no resolvable invite link; failing open for user {uid}."
            )
            await _send_throttled_admin_gate_alert(
                stock_bot, order_bot, admin_user_id, cfg["channel_target"],
                "Invite link channel privat belum terisi & gagal auto-generate (jadikan bot admin dengan izin Invite Users)."
            )
            return True, "fail_open_no_invite_link", cfg
        return False, "not_joined", cfg

    # Neither bot could read the channel membership (bot not admin / wrong channel ID) -> Fail Open
    logger.warning(
        f"Force-Join fail-open for user {uid} on channel {cfg['channel_target']}: {last_err}"
    )
    await _send_throttled_admin_gate_alert(
        stock_bot, order_bot, admin_user_id, cfg["channel_target"], last_err
    )
    return True, f"fail_open:{last_err}", cfg


def build_force_join_prompt(
    cfg: dict[str, Any],
    first_name: str = "Sobat",
    lang: str = "id",
    payload: str = "",
    promo_flags: Optional[dict[str, Any]] = None,
) -> tuple[str, InlineKeyboardMarkup]:
    """Build bilingual Force-Join Gate card and inline keyboard."""
    ch_title = html.escape(cfg.get("channel_title") or DEFAULT_CHANNEL_TITLE)
    invite_link = cfg.get("invite_link") or ""
    safe_name = html.escape((first_name or "Sobat").strip()[:40])
    clean_payload = re.sub(r"[^a-zA-Z0-9_-]", "", (payload or "").strip())[:36]
    verify_cb = f"fjoin:verify:{clean_payload}" if clean_payload else "fjoin:verify"

    pf = promo_flags or {}
    canva_on = False
    capcut_on = pf.get("capcut_enabled", True)
    cc_title = html.escape(str(pf.get("capcut_title") or "CapCut Pro"))
    if capcut_on:
        promo_bullet_en = f"• 🎁 Exclusive member promos &amp; channel vouchers (<b>{cc_title}</b>)\n"
        promo_bullet_id = f"• 🎁 Akses voucher &amp; promo spesial channel (<b>{cc_title}</b>)\n"
    else:
        promo_bullet_en = "• 🎁 Exclusive subscriber perks, featured picks &amp; giveaways\n"
        promo_bullet_id = "• 🎁 Akses voucher, produk favorit &amp; giveaway khusus member channel\n"
    promo_bullet = promo_bullet_en if lang == "en" else promo_bullet_id

    if lang == "en":
        custom_note = (cfg.get("custom_note_en") or "").strip()
        extra_block = f"\n<blockquote>{safe_telegram_html(custom_note)}</blockquote>\n" if custom_note else ""
        text = (
            f"🔒 <b>CHANNEL VERIFICATION REQUIRED</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Hello <b>{safe_name}</b>! Before starting or using <b>HeyAlk Store</b>, "
            f"please join our official broadcast channel first:\n\n"
            f"📢 <b>{ch_title}</b>\n\n"
            f"✨ <b>Inside our channel you'll get:</b>\n"
            f"• 📦 Real-time restock alerts &amp; lowest prices\n"
            f"• 🔥 Flash sales &amp; exclusive discount vouchers\n"
            f"{promo_bullet}"
            f"{extra_block}"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👉 <b>2 Quick Steps to Unlock the Bot:</b>\n"
            f"1️⃣ Tap <b>📢 Join {ch_title}</b> below and join.\n"
            f"2️⃣ Return here and tap <b>✅ I Have Joined — Verify</b>!"
        )
        join_btn_text = f"📢 Join {cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE}"
        verify_btn_text = "✅ I Have Joined — Verify Access"
    else:
        custom_note = (cfg.get("custom_note_id") or "").strip()
        extra_block = f"\n<blockquote>{safe_telegram_html(custom_note)}</blockquote>\n" if custom_note else ""
        text = (
            f"🔒 <b>VERIFIKASI WAJIB JOIN CHANNEL TOKO</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Halo <b>{safe_name}</b>! Sebelum menggunakan layanan <b>HeyAlk Store</b>, "
            f"seluruh pengguna (baru maupun lama) wajib bergabung ke channel resmi kami terlebih dahulu:\n\n"
            f"📢 <b>{ch_title}</b>\n\n"
            f"✨ <b>Keuntungan gabung di channel kami:</b>\n"
            f"• 📦 Info restock produk premium &amp; stok termurah real-time\n"
            f"• 🔥 Notifikasi Flash Sale &amp; kode promo spesial\n"
            f"{promo_bullet}"
            f"{extra_block}"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👉 <b>2 Langkah Mudah Membuka Bot:</b>\n"
            f"1️⃣ Klik tombol <b>📢 Gabung Channel</b> di bawah lalu tekan <i>Join/Gabung</i>.\n"
            f"2️⃣ Kembali ke bot ini lalu klik <b>✅ Saya Sudah Join — Verifikasi</b>!"
        )
        join_btn_text = f"📢 Gabung {cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE}"
        verify_btn_text = "✅ Saya Sudah Join — Verifikasi"

    rows: list[list[InlineKeyboardButton]] = []
    if invite_link:
        rows.append([InlineKeyboardButton(text=join_btn_text[:60], url=invite_link, style="primary")])
    rows.append([InlineKeyboardButton(text=verify_btn_text, callback_data=verify_cb, style="success")])
    rows.append([
        InlineKeyboardButton(
            text="🇮🇩 Indonesia" + (" ✓" if lang == "id" else ""),
            callback_data="fjoin:lang:id",
            style="primary" if lang == "id" else None,
        ),
        InlineKeyboardButton(
            text="🇬🇧 English" + (" ✓" if lang == "en" else ""),
            callback_data="fjoin:lang:en",
            style="primary" if lang == "en" else None,
        ),
    ])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


# ── Channel Health & Bot Admin Diagnostics ──────────────────────────


async def _probe_single_bot_in_channel(
    bot: Optional[Bot],
    role_label: str,
    default_username: str,
    channel_target: Union[str, int, None],
) -> dict[str, Any]:
    """Check whether a bot is online and holds admin permissions in `channel_target`."""
    uname = await get_bot_username(bot, default_username)
    result: dict[str, Any] = {
        "role": role_label,
        "online": False,
        "username": f"@{uname}",
        "admin_deep_link": build_admin_deep_link(uname),
        "status": "offline",
        "is_admin": False,
        "can_post_messages": False,
        "can_invite_users": False,
        "can_pin_messages": False,
        "error": "",
    }
    if not bot:
        result["error"] = "Bot token tidak aktif (mode dashboard-only)"
        return result

    try:
        me = await bot.get_me()
        result["online"] = True
        if me.username:
            result["username"] = f"@{me.username}"
            result["admin_deep_link"] = build_admin_deep_link(me.username)
    except Exception as e:
        result["error"] = f"get_me gagal: {e}"
        return result

    if not channel_target:
        result["status"] = "unconfigured"
        return result

    try:
        cm = await bot.get_chat_member(channel_target, me.id)
        st = str(getattr(cm, "status", "")).lower()
        if "." in st:
            st = st.split(".")[-1]
        result["status"] = st
        result["is_admin"] = st in ("creator", "administrator")
        result["can_post_messages"] = st == "creator" or bool(getattr(cm, "can_post_messages", False))
        result["can_invite_users"] = st == "creator" or bool(getattr(cm, "can_invite_users", False))
        result["can_pin_messages"] = st == "creator" or bool(getattr(cm, "can_pin_messages", False))
    except Exception as e:
        result["status"] = "not_member"
        result["error"] = str(e)

    return result


async def probe_channel_bot_health(
    db,
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
) -> dict[str, Any]:
    """
    Run non-destructive health diagnostics across Channel, Bot Utama, and Bot Store.
    Also auto-populates missing channel title or private invite link if possible.
    """
    cfg = await get_channel_gate_config(db)
    target = cfg["channel_target"] if cfg["is_configured"] else None

    stock_status = await _probe_single_bot_in_channel(
        stock_bot, "Bot Utama (Admin & Siaran)", DEFAULT_STOCK_BOT_USERNAME, target
    )
    order_status = await _probe_single_bot_in_channel(
        order_bot, "Bot Store (Pembeli)", DEFAULT_ORDER_BOT_USERNAME, target
    )

    chat_info: dict[str, Any] = {
        "connected": False,
        "chat_id": str(target) if target else "",
        "title": cfg["channel_title"],
        "username": "",
        "type": "",
        "member_count": 0,
        "invite_link": cfg["invite_link"],
    }

    if target:
        for bot in (stock_bot, order_bot):
            if not bot:
                continue
            try:
                chat = await bot.get_chat(target)
                chat_info["connected"] = True
                chat_info["chat_id"] = str(chat.id)
                chat_info["type"] = str(getattr(chat, "type", "channel"))
                if getattr(chat, "title", None):
                    chat_info["title"] = chat.title
                    await db.set_setting("store_channel_title", chat.title)
                if getattr(chat, "username", None):
                    chat_info["username"] = f"@{chat.username}"
                if not chat_info["invite_link"]:
                    resolved = await ensure_channel_invite_link(
                        db, target, order_bot=order_bot, stock_bot=stock_bot
                    )
                    if resolved:
                        chat_info["invite_link"] = resolved
                try:
                    chat_info["member_count"] = await bot.get_chat_member_count(target)
                except Exception:
                    pass
                break
            except Exception:
                continue

    can_force_join = bool(
        cfg["is_configured"]
        and (order_status["is_admin"] or stock_status["is_admin"])
        and bool(chat_info["invite_link"] or chat_info["username"])
    )
    can_broadcast = bool(
        cfg["is_configured"]
        and (
            (stock_status["is_admin"] and stock_status["can_post_messages"])
            or (order_status["is_admin"] and order_status["can_post_messages"])
        )
    )

    warnings: list[str] = []
    if not cfg["is_configured"]:
        warnings.append(
            f"Channel target belum terhubung. Jika bot sudah jadi Admin di '{cfg['channel_title']}', "
            f"kirim 1 pesan di channel tersebut atau forward 1 pesan ke {stock_status['username']}."
        )
    else:
        if not stock_status["online"] and not order_status["online"]:
            warnings.append("Bot Telegram sedang tidak aktif di proses server saat ini (mode Web Dashboard standalone).")
        elif not stock_status["is_admin"] and not order_status["is_admin"]:
            warnings.append("Bot Utama maupun Bot Store belum dijadikan Administrator di channel target.")
        if not stock_status["is_admin"] and stock_status["online"]:
            warnings.append(f"Bot Utama ({stock_status['username']}) belum Admin di channel — klik tombol +Admin Bot Utama.")
        if not order_status["is_admin"] and order_status["online"]:
            warnings.append(f"Bot Store ({order_status['username']}) disarankan jadi Admin agar cek Force-Join super cepat.")
        if not cfg["invite_link"]:
            resolved = await ensure_channel_invite_link(
                db, cfg["channel_target"], order_bot=order_bot, stock_bot=stock_bot
            )
            if resolved:
                cfg["invite_link"] = resolved
        if not chat_info["invite_link"]:
            warnings.append("Link invite channel belum tersedia. Isi manual https://t.me/+... atau beri izin 'Invite Users via Link' ke bot.")

    if stock_status["online"] and order_status["online"] and stock_status["username"].lower() == order_status["username"].lower():
        warnings.append(
            f"Bot Utama dan Bot Store saat ini memakai token yang sama ({stock_status['username']}). "
            "Masukkan token @heyalkstore_bot di menu Token Bot → ORDER_BOT_TOKEN agar Bot Store aktif dan Gate Wajib Join berjalan di Bot Store."
        )

    return {
        "config": cfg,
        "chat": chat_info,
        "stock_bot": stock_status,
        "order_bot": order_status,
        "can_force_join": can_force_join,
        "can_broadcast": can_broadcast,
        "warnings": warnings,
    }


# ── Broadcast Composition, CTA Buttons & History ────────────────────


def build_broadcast_cta_keyboard(
    cta_mode: str = "store",
    store_bot_username: str = DEFAULT_ORDER_BOT_USERNAME,
    product_id: Optional[int] = None,
    canva_enabled: bool = False,
    capcut_enabled: bool = True,
    canva_label: str = "🎁 Claim Canva Pro Gratis",
    capcut_label: str = "🎬 Claim CapCut Pro Gratis",
) -> Optional[InlineKeyboardMarkup]:
    """Build deep-linked inline CTA buttons attached below channel broadcasts (without exposing Canva promo)."""
    uname = (store_bot_username or DEFAULT_ORDER_BOT_USERNAME).lstrip("@").strip()
    if uname.lower() == DEFAULT_STOCK_BOT_USERNAME.lower():
        uname = DEFAULT_ORDER_BOT_USERNAME
    base_url = f"https://t.me/{uname}"
    mode = (cta_mode or "store").strip().lower()

    if mode == "none":
        return None

    if mode == "store_only":
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🛍️ Buka Katalog Lengkap", url=base_url, style="primary")],
        ])

    if mode == "favorites":
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⭐ Lihat Produk Favorit", url=f"{base_url}?start=favorites", style="success")],
            [InlineKeyboardButton(text="🛍️ Buka Katalog Lengkap", url=base_url, style="primary")],
        ])

    if mode == "product" and product_id:
        rows = [
            [InlineKeyboardButton(text="⚡ Beli Produk Ini Sekarang", url=f"{base_url}?start=prod_{int(product_id)}", style="success")],
            [
                InlineKeyboardButton(text="⭐ Produk Favorit", url=f"{base_url}?start=favorites"),
                InlineKeyboardButton(text="🛍️ Buka Katalog", url=base_url, style="primary"),
            ],
        ]
    elif mode == "capcut":
        rows = [
            [InlineKeyboardButton(text=capcut_label[:48], url=f"{base_url}?start=capcut", style="success")],
            [InlineKeyboardButton(text="🛍️ Buka Katalog Lengkap", url=base_url, style="primary")],
        ]
    elif mode == "all_promos":
        rows = [
            [InlineKeyboardButton(text="⭐ Lihat Produk Favorit", url=f"{base_url}?start=favorites")],
        ]
        if capcut_enabled:
            rows.append([InlineKeyboardButton(text=capcut_label[:48], url=f"{base_url}?start=capcut", style="success")])
        rows.append([InlineKeyboardButton(text="🛍️ Buka Katalog Lengkap", url=base_url, style="primary")])
    else:
        rows = [
            [InlineKeyboardButton(text="🛍️ Buka Katalog Lengkap", url=base_url, style="primary")],
            [InlineKeyboardButton(text="⭐ Lihat Produk Favorit", url=f"{base_url}?start=favorites")],
        ]

    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_stock_batch_channel_keyboard(
    batch_id: str,
    items: list[dict[str, Any]],
    store_bot_username: str = DEFAULT_ORDER_BOT_USERNAME,
    canva_enabled: bool = True,
    expanded: bool = True,
    page: int = 1,
    per_page: int = 5,
) -> InlineKeyboardMarkup:
    """
    Build 1-click channel keyboard for 5- or 10-product paginated stock notifications:
    - Number rows: [ 1 ]..[ 5 ] (or 2 rows of 5 when per_page=10)
    - Bottom nav row: [ ◀️ ] [ 🛍️ Buka Katalog (page/total) ] [ ▶️ ]
    """
    import math

    uname = (store_bot_username or DEFAULT_ORDER_BOT_USERNAME).lstrip("@").strip()
    if uname.lower() == DEFAULT_STOCK_BOT_USERNAME.lower():
        uname = DEFAULT_ORDER_BOT_USERNAME
    base_url = f"https://t.me/{uname}"

    per_page = 10 if int(per_page or 5) >= 10 else 5
    total_pages = max(1, math.ceil(len(items) / per_page)) if items else 1
    page = max(1, min(int(page or 1), total_pages))
    start_idx = (page - 1) * per_page
    page_items = items[start_idx:start_idx + per_page] if items else []

    rows: list[list[InlineKeyboardButton]] = []
    if page_items:
        num_btns: list[InlineKeyboardButton] = []
        for idx, it in enumerate(page_items, start=1):
            pid = it.get("product_id") or it.get("id")
            if pid:
                num_btns.append(
                    InlineKeyboardButton(text=str(idx), url=f"{base_url}?start=prod_{int(pid)}")
                )
        for i in range(0, len(num_btns), 5):
            rows.append(num_btns[i:i + 5])

    if total_pages > 1:
        prev_cb = f"stk_ch:{batch_id}:{page - 1}" if page > 1 else "stk_ch:noop:0"
        next_cb = f"stk_ch:{batch_id}:{page + 1}" if page < total_pages else "stk_ch:noop:0"
        rows.append([
            InlineKeyboardButton(text="◀️", callback_data=prev_cb),
            InlineKeyboardButton(text=f"📄 {page} / {total_pages}", callback_data="stk_ch:noop:0"),
            InlineKeyboardButton(text="▶️", callback_data=next_cb),
        ])

    rows.append([
        InlineKeyboardButton(text="🛍️ Buka Katalog Lengkap", url=base_url, style="primary"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def append_broadcast_history(
    db,
    channel: str,
    bot_used: str,
    snippet: str,
    cta_mode: str = "store",
    pinned: bool = False,
    has_photo: bool = False,
) -> list[dict[str, Any]]:
    """Save last 15 broadcasts in app_settings for audit in the Dashboard."""
    try:
        raw = await db.get_setting("broadcast_history_json", "[]")
        items = json.loads(raw or "[]")
        if not isinstance(items, list):
            items = []
    except Exception:
        items = []

    clean_snip = re.sub(r"<[^>]+>", "", snippet or "").replace("*", "").replace("_", "").strip()
    if len(clean_snip) > 130:
        clean_snip = clean_snip[:127] + "..."

    entry = {
        "time": get_wib_now().strftime("%d/%m %H:%M WIB"),
        "channel": str(channel),
        "bot_used": bot_used,
        "snippet": clean_snip,
        "cta_mode": cta_mode,
        "pinned": bool(pinned),
        "has_photo": bool(has_photo),
    }
    items.insert(0, entry)
    items = items[:15]
    try:
        await db.set_setting("broadcast_history_json", json.dumps(items, ensure_ascii=False))
    except Exception as e:
        logger.debug(f"Failed saving broadcast history: {e}")
    return items


async def get_broadcast_history(db) -> list[dict[str, Any]]:
    """Return recent broadcast log list."""
    try:
        raw = await db.get_setting("broadcast_history_json", "[]")
        items = json.loads(raw or "[]")
        return items if isinstance(items, list) else []
    except Exception:
        return []


async def build_auto_stock_promo_broadcast(
    db,
    store_bot_username: str = DEFAULT_ORDER_BOT_USERNAME,
) -> tuple[str, InlineKeyboardMarkup]:
    """
    Generate a high-converting HTML post listing real-time in-stock products & active promos.
    """
    usd_rate = await get_usd_to_idr_rate(db)
    all_prods = await db.get_all_products(enabled_only=True)
    ready_prods = [p for p in all_prods if p.stock > 0]
    total_units = sum(p.stock for p in ready_prods)

    canva_cfg = await db.get_canva_promo_settings()
    capcut_cfg = await db.get_capcut_promo_settings()
    canva_on = canva_cfg.get("enabled", "1") == "1"
    capcut_on = capcut_cfg.get("enabled", "1") == "1"

    per_page = 10 if (await db.get_setting("channel_stock_per_page", "5")) == "10" else 5
    now_str = get_wib_now().strftime("%d/%m/%Y • %H:%M WIB")
    import math
    total_pages = max(1, math.ceil(len(ready_prods) / per_page)) if ready_prods else 1
    hdr_suffix = f" (Hal 1/{total_pages})" if total_pages > 1 else ""
    lines = [
        f"📦 <b>UPDATE STOK READY HEYALK STORE{hdr_suffix}</b>",
        "",
    ]

    top_prods = ready_prods[:per_page]
    if top_prods:
        item_blocks = []
        for idx, p in enumerate(top_prods, start=1):
            idr_price = int(round(p.our_price * usd_rate))
            idr_str = f"Rp {idr_price:,}".replace(",", ".")
            trunc_name = _trunc_channel_product_name(p.name, max_len=28)
            stk_fmt = f"{int(p.stock):,}".replace(",", ".")
            item_blocks.append(
                f"<b>{idx}. {html.escape(trunc_name)}</b>\n"
                f"Stok: <b>{stk_fmt}</b>  •  Harga: <b>{idr_str}</b>"
            )
        lines.append("<blockquote>" + "\n\n".join(item_blocks) + "</blockquote>")
    else:
        lines.append("<i>Stok produk sedang disinkronkan secara otomatis.</i>")

    promo_flags = await get_promo_cta_flags(db)
    canva_on = promo_flags["canva_enabled"]
    capcut_on = promo_flags["capcut_enabled"]

    lines.append("")
    lines.append(f"👇 <i>Klik angka 1–{len(top_prods) or per_page} di bawah untuk order cepat • {html.escape(now_str)}</i>")

    batch_items = [
        {
            "product_id": p.id,
            "name": p.name,
            "our_price": float(p.our_price or 0.0),
            "initial_stock": int(p.stock),
            "current_stock": int(p.stock),
            "diff": 0,
        }
        for p in ready_prods
    ]
    if batch_items:
        import json
        batch_id = f"auto_{int(get_wib_now().timestamp())}"
        try:
            await db.set_setting(
                f"stk_batch_{batch_id}",
                json.dumps({
                    "batch_id": batch_id,
                    "per_page": per_page,
                    "end_time": now_str,
                    "items": batch_items,
                }),
            )
        except Exception:
            pass
        kb = build_stock_batch_channel_keyboard(
            batch_id=batch_id,
            items=batch_items,
            store_bot_username=store_bot_username,
            canva_enabled=canva_on,
            expanded=True,
            page=1,
            per_page=per_page,
        )
    else:
        kb = build_broadcast_cta_keyboard(
            "favorites",
            store_bot_username,
            canva_enabled=False,
            capcut_enabled=capcut_on,
            canva_label=promo_flags["canva_label"],
            capcut_label=promo_flags["capcut_label"],
        )
    return "\n".join(lines), kb


def _mask_member_identity(first_name: str, username: str, user_id: int) -> tuple[str, str]:
    """Mask member name and Telegram ID for public channel social-proof cards."""
    raw_name = (first_name or username or "Member").strip().lstrip("@")
    if len(raw_name) <= 3:
        masked_name = raw_name[0] + "•••" if raw_name else "Mem•••"
    else:
        masked_name = raw_name[:3] + "•••"
    uid_str = str(user_id or "000000")
    masked_id = (uid_str[:3] + "••••••") if len(uid_str) > 3 else (uid_str + "••••")
    return masked_name, masked_id


async def broadcast_promo_claim_to_channel(
    db,
    promo_name: str,
    user_id: int,
    first_name: str = "",
    username: str = "",
    promo_slug: str = "canva",
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
) -> dict[str, Any]:
    """Send a clean masked promo claim social-proof notification to Channel Information."""
    cfg = await get_channel_gate_config(db)
    if not cfg.get("is_configured"):
        return {"success": False, "error": "channel_not_configured"}

    masked_name, masked_id = _mask_member_identity(first_name, username, user_id)
    now_str = get_wib_now().strftime("%A, %d %B %Y • %H:%M:%S WIB")
    text = (
        f"🎁 <b>Promo Claimed</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Member  :</b> <code>{html.escape(masked_name)} ({html.escape(masked_id)})</code>\n"
        f"🎯 <b>Promo   :</b> <b>{html.escape(promo_name)}</b>\n"
        f"✅ <b>Status  :</b> Berhasil Diklaim (Gratis)\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📅 <i>{html.escape(now_str)}</i>"
    )
    cta_mode = "capcut" if promo_slug == "capcut" else "store_only"
    return await send_rich_channel_broadcast(
        db,
        text=text,
        order_bot=order_bot,
        stock_bot=stock_bot,
        cta_mode=cta_mode,
        pin_message=False,
        wrap_header=False,
        content_is_html=True,
    )


def _trunc_channel_product_name(name: str, max_len: int = 28) -> str:
    clean = re.sub(r"\s+", " ", (name or "Produk").strip())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


async def broadcast_new_products_to_channel(
    db,
    new_products: list[dict[str, Any]],
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
) -> dict[str, Any]:
    """Send a clean new-product arrival notification to Channel Information."""
    if not new_products:
        return {"success": False, "error": "no_new_products"}
    cfg = await get_channel_gate_config(db)
    if not cfg.get("is_configured"):
        return {"success": False, "error": "channel_not_configured"}

    usd_rate = await get_usd_to_idr_rate(db)
    now_str = get_wib_now().strftime("%d/%m/%Y • %H:%M WIB")
    lines = [
        "🆕 <b>PRODUK BARU HEYALK STORE</b>",
        "",
    ]
    first_pid: Optional[int] = None
    blocks = []
    for idx, item in enumerate(new_products[:5], start=1):
        prod = item.get("product")
        pid = item.get("id") or (prod.id if prod else None)
        if first_pid is None and pid:
            first_pid = int(pid)
        pname = _trunc_channel_product_name(item.get("name") or (prod.name if prod else "Produk Baru"), max_len=28)
        stock_val = int(item.get("stock", getattr(prod, "stock", 0) if prod else 0))
        our_price = float(getattr(prod, "our_price", 0.0) if prod else 0.0)
        if our_price > 0:
            idr_price = int(round(our_price * usd_rate))
            price_str = f"Rp {idr_price:,}".replace(",", ".")
        else:
            price_str = "-"
        blocks.append(
            f"<b>{idx}. {html.escape(pname)}</b>\n"
            f"Stok: <b>{stock_val:,}".replace(",", ".") + f"</b>  •  Harga: <b>{price_str}</b>"
        )

    lines.append("<blockquote>" + "\n\n".join(blocks) + "</blockquote>")
    lines.append("")
    lines.append(f"<i>Update: {html.escape(now_str)}</i>")

    cta = "product" if (len(new_products) == 1 and first_pid) else "store_only"
    return await send_rich_channel_broadcast(
        db,
        text="\n".join(lines),
        order_bot=order_bot,
        stock_bot=stock_bot,
        cta_mode=cta,
        product_id=first_pid if cta == "product" else None,
        pin_message=False,
        wrap_header=False,
        content_is_html=True,
    )


async def build_welcome_pin_broadcast(
    cfg: dict[str, Any],
    store_bot_username: str = DEFAULT_ORDER_BOT_USERNAME,
    promo_flags: Optional[dict[str, Any]] = None,
) -> tuple[str, Optional[InlineKeyboardMarkup]]:
    """Official pinned welcome guide message for Channel Stok & Promo Informasi."""
    ch_title = html.escape(cfg.get("channel_title") or DEFAULT_CHANNEL_TITLE)
    uname = (store_bot_username or DEFAULT_ORDER_BOT_USERNAME).lstrip("@").strip()
    pf = promo_flags or {}
    capcut_on = pf.get("capcut_enabled", True)
    cc_title = html.escape(str(pf.get("capcut_title") or "CapCut Pro"))
    promo_line = (
        f"3️⃣ <b>Event Voucher &amp; Promo Spesial</b> (<b>{cc_title}</b>) &amp; ⭐ <b>Top Produk Favorit</b> langsung di bot.\n\n"
        if capcut_on
        else "3️⃣ <b>Rekomendasi Top Produk Favorit</b> &amp; <b>Event Voucher Spesial</b> khusus member channel.\n\n"
    )
    text = (
        f"📌 <b>SELAMAT DATANG DI {ch_title.upper()}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Channel resmi pusat update stok, harga promo, dan giveaway member <b>@{html.escape(uname)}</b>!\n\n"
        f"✨ <b>Apa saja yang dibagikan di sini?</b>\n"
        f"1️⃣ <b>Info Restock Real-Time</b> akun AI, Streaming, VPN, &amp; Produktivitas.\n"
        f"2️⃣ <b>Flash Sale &amp; Voucher Diskon</b> khusus member channel.\n"
        f"{promo_line}"
        f"⚡ <b>Cara Order Super Cepat 24/7:</b>\n"
        f"• Pastikan Anda tetap bergabung di channel ini agar akses bot selalu aktif.\n"
        f"• Klik tombol <b>🛍️ Buka Katalog</b> di bawah, pilih produk, bayar via QRIS/DANA/Saldo, dan akun dikirim otomatis dalam hitungan detik!\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    kb = build_broadcast_cta_keyboard(
        "favorites",
        uname,
        canva_enabled=False,
        capcut_enabled=capcut_on,
        canva_label="",
        capcut_label=str(pf.get("capcut_label") or "🎬 CapCut Pro Gratis"),
    )
    return text, kb


async def send_rich_channel_broadcast(
    db,
    text: str,
    order_bot: Optional[Bot] = None,
    stock_bot: Optional[Bot] = None,
    channel_override: str = "",
    image_url: str = "",
    photo_bytes: Optional[bytes] = None,
    cta_mode: str = "store",
    product_id: Optional[int] = None,
    pin_message: bool = False,
    preferred_bot: str = "",
    wrap_header: bool = True,
    content_is_html: bool = False,
    reply_markup_override: Optional[InlineKeyboardMarkup] = None,
) -> dict[str, Any]:
    """
    Send a formatted announcement (text or photo + caption + CTA buttons + optional pin)
    to the configured Store Channel.
    Uses `preferred_bot` ('stock_bot' Bot Utama by default) with automatic fallback.
    """
    cfg = await get_channel_gate_config(db)
    raw_channel = (channel_override or "").strip() or cfg.get("raw_channel", "")
    if not is_channel_configured(raw_channel):
        return {
            "success": False,
            "error": (
                "Target Channel belum dikonfigurasi! Silakan isi ID Channel (-100...) atau "
                "@username channel 'Channel Stok & Promo Informasi' terlebih dahulu."
            ),
        }

    target_channel = normalize_telegram_channel(raw_channel)
    pref = (preferred_bot or cfg.get("preferred_bot") or "stock_bot").strip()

    bots_to_try: list[tuple[str, Bot]] = []
    if pref == "order_bot":
        if order_bot:
            bots_to_try.append(("Bot Store", order_bot))
        if stock_bot:
            bots_to_try.append(("Bot Utama Admin", stock_bot))
    else:
        if stock_bot:
            bots_to_try.append(("Bot Utama Admin", stock_bot))
        if order_bot:
            bots_to_try.append(("Bot Store", order_bot))

    if not bots_to_try:
        return {
            "success": False,
            "error": (
                "Tidak ada bot Telegram aktif di server saat ini (server berjalan dalam mode "
                "Web Dashboard standalone — pastikan ORDER_BOT_TOKEN / STOCK_BOT_TOKEN aktif di .env)."
            ),
        }

    store_username = await resolve_store_bot_username(db, order_bot=order_bot, stock_bot=stock_bot)
    promo_flags = await get_promo_cta_flags(db)
    kb = reply_markup_override or build_broadcast_cta_keyboard(
        cta_mode,
        store_bot_username=store_username,
        product_id=product_id,
        canva_enabled=promo_flags["canva_enabled"],
        capcut_enabled=promo_flags["capcut_enabled"],
        canva_label=promo_flags["canva_label"],
        capcut_label=promo_flags["capcut_label"],
    )

    clean_body = (text or "").strip()
    has_image = bool(photo_bytes or (image_url and image_url.strip()))
    if not clean_body and has_image:
        if wrap_header:
            ch_label = html.escape((cfg.get("channel_title") or DEFAULT_CHANNEL_TITLE).upper())
            html_msg = (
                f"📢 <b>{ch_label}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🛍️ <b>Order Instan 24/7:</b> @{html.escape(store_username)}"
            )
            plain_msg = (
                f"📢 {(cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE).upper()}\n"
                f"Order Instan 24/7: @{store_username}"
            )
        else:
            html_msg = ""
            plain_msg = ""
    elif wrap_header:
        safe_body = clean_body if content_is_html else safe_telegram_html(clean_body)
        ch_label = html.escape((cfg.get("channel_title") or DEFAULT_CHANNEL_TITLE).upper())
        html_msg = (
            f"📢 <b>{ch_label} — PENGUMUMAN RESMI</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{safe_body}\n\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🛍️ <b>Order Instan 24/7:</b> @{html.escape(store_username)}"
        )
        plain_msg = (
            f"📢 {(cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE).upper()}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{re.sub(r'<[^>]+>', '', clean_body)}\n\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🛍️ Order Instan 24/7: @{store_username}"
        )
    else:
        html_msg = clean_body if content_is_html else safe_telegram_html(clean_body)
        plain_msg = re.sub(r"<[^>]+>", "", clean_body)

    img_url_clean = (image_url or "").strip()

    sent_msg = None
    bot_used = ""
    last_err = ""

    for b_name, b_inst in bots_to_try:
        # Step A: Attempt Photo + Caption if image provided & caption fits Telegram 1024-char limit
        if has_image and len(re.sub(r"<[^>]+>", "", html_msg)) <= 1020:
            photo_arg: Any = (
                BufferedInputFile(photo_bytes, filename="channel_broadcast.jpg")
                if photo_bytes
                else img_url_clean
            )
            try:
                sent_msg = await b_inst.send_photo(
                    target_channel,
                    photo=photo_arg,
                    caption=html_msg,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML,
                )
                bot_used = b_name
                break
            except Exception as photo_html_err:
                logger.debug(f"send_photo HTML failed via {b_name}: {photo_html_err}")
                photo_arg_retry: Any = (
                    BufferedInputFile(photo_bytes, filename="channel_broadcast.jpg")
                    if photo_bytes
                    else img_url_clean
                )
                try:
                    sent_msg = await b_inst.send_photo(
                        target_channel,
                        photo=photo_arg_retry,
                        caption=plain_msg[:1020],
                        reply_markup=kb,
                        parse_mode=None,
                    )
                    bot_used = b_name
                    break
                except Exception as photo_plain_err:
                    last_err = str(photo_plain_err)
                    logger.warning(f"send_photo failed via {b_name}: {photo_plain_err}")

        # Step B: Attempt Text Message (HTML -> Markdown -> Plain)
        try:
            sent_msg = await b_inst.send_message(
                target_channel,
                html_msg,
                reply_markup=kb,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False if has_image else True,
            )
            bot_used = b_name
            break
        except Exception as html_err:
            logger.debug(f"HTML broadcast failed via {b_name} ({html_err}), trying Markdown/plain...")
            if not content_is_html and not wrap_header:
                try:
                    sent_msg = await b_inst.send_message(
                        target_channel,
                        clean_body,
                        reply_markup=kb,
                        parse_mode=ParseMode.MARKDOWN,
                    )
                    bot_used = b_name
                    break
                except Exception:
                    pass
            try:
                sent_msg = await b_inst.send_message(
                    target_channel,
                    plain_msg,
                    reply_markup=kb,
                    parse_mode=None,
                )
                bot_used = b_name
                break
            except Exception as plain_err:
                last_err = str(plain_err)
                logger.warning(f"Broadcast failed via {b_name}: {plain_err}")

    if not sent_msg:
        return {
            "success": False,
            "channel": str(target_channel),
            "error": (
                f"Gagal mengirim ke channel '{target_channel}': {last_err}.\n\n"
                f"💡 Pastikan Bot Utama & Bot Store sudah dijadikan Administrator di channel "
                f"dengan izin 'Post Messages'!"
            ),
        }

    pinned_ok = False
    if pin_message:
        # Try pinning with the bot that sent it, or fallback to the other bot
        for _, b_inst in bots_to_try:
            try:
                await b_inst.pin_chat_message(
                    target_channel,
                    sent_msg.message_id,
                    disable_notification=False,
                )
                pinned_ok = True
                break
            except Exception as pe:
                logger.debug(f"pin_chat_message failed: {pe}")

    await append_broadcast_history(
        db,
        channel=str(target_channel),
        bot_used=bot_used,
        snippet=clean_body,
        cta_mode=cta_mode,
        pinned=pinned_ok,
        has_photo=has_image,
    )

    return {
        "success": True,
        "channel": str(target_channel),
        "bot_used": bot_used,
        "message_id": getattr(sent_msg, "message_id", None),
        "pinned": pinned_ok,
        "message": (
            f"Siaran berhasil dikirim ke {target_channel} via {bot_used}"
            + (" & di-Pin!" if pinned_ok else "!")
        ),
    }
