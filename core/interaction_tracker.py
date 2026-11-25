"""
Buyer Interaction Tracker — realtime detection & analytics of every customer
action inside the Store Bot (order bot).

Architecture (think of it as a CCTV + analyst for the store):
  1. CAPTURE   — aiogram outer middleware hands every Message/CallbackQuery to
                 `tracker.capture()` (fire-and-forget, never blocks handlers).
  2. CLASSIFY  — raw callback_data / commands are mapped to human-friendly
                 features, categories and purchase-funnel stages.
  3. STREAM    — events land instantly in an in-memory ring buffer + presence
                 map and are pushed to SSE subscribers (web dashboard live feed).
  4. PERSIST   — events are batch-inserted into SQLite every ~1.5s.
  5. ANALYZE   — range-based aggregates: KPIs with period-over-period deltas,
                 feature share %, funnel conversion, heatmap, sessions, etc.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import time
from collections import deque
from datetime import datetime, timedelta
from typing import Any, Optional

from config.settings import WIB_TZ, ADMIN_USER_ID

logger = logging.getLogger("dropship.interactions")

SESSION_GAP_SECONDS = 30 * 60
ONLINE_WINDOW_SECONDS = 5 * 60
FLUSH_INTERVAL_SECONDS = 1.5
DEFAULT_RETENTION_DAYS = 180

# ── Feature Catalog ─────────────────────────────────────────
# key -> (label, category, funnel_stage or 0)
FEATURES: dict[str, tuple[str, str, int]] = {
    "cmd:start":          ("🏁 Buka Bot (/start)", "Navigasi", 1),
    "cmd:start_deeplink": ("🔗 Deep Link Produk (Channel)", "Produk", 3),
    "cmd:store":          ("🛍️ Perintah /store", "Katalog", 2),
    "cmd:orders":         ("💼 Perintah /orders", "Akun & Saldo", 0),
    "cmd:balance":        ("💳 Perintah /balance", "Akun & Saldo", 0),
    "cmd:bantuan":        ("👥 Perintah /bantuan", "Bantuan", 0),
    "cmd:admin":          ("🛡️ Perintah /admin", "Lainnya", 0),
    "cmd:other":          ("⌨️ Perintah Lain", "Lainnya", 0),
    "menu:main":          ("🏠 Menu Utama", "Navigasi", 1),
    "menu:browse":        ("🛍️ Buka Katalog", "Katalog", 2),
    "cat":                ("🗂️ Filter Kategori", "Katalog", 2),
    "page":               ("📄 Pindah Halaman Katalog", "Katalog", 2),
    "store_stk_pg":       ("📄 Halaman Stok Produk", "Katalog", 2),
    "prod":               ("🔍 Lihat Detail Produk", "Produk", 3),
    "notify":             ("🔔 Minta Notif Restock", "Produk", 3),
    "buy":                ("🛒 Klik Beli / Checkout", "Checkout", 4),
    "buy_custom":         ("✏️ Beli Jumlah Custom", "Checkout", 4),
    "qty_input":          ("🔢 Input Jumlah Manual", "Checkout", 4),
    "cancel":             ("❌ Batalkan Checkout", "Checkout", 0),
    "pay_method":         ("💳 Pilih Metode Bayar", "Pembayaran", 5),
    "pay_retry":          ("🔁 Ulangi Pembayaran", "Pembayaran", 5),
    "midtrans_check":     ("🔎 Cek Status Bayar (Midtrans)", "Pembayaran", 6),
    "tripay_check":       ("🔎 Cek Status Bayar (Tripay)", "Pembayaran", 6),
    "paid":               ("✅ Konfirmasi Sudah Bayar", "Pembayaran", 6),
    "menu:orders":        ("💼 Riwayat Pesanan", "Akun & Saldo", 0),
    "opage":              ("📄 Halaman Riwayat Pesanan", "Akun & Saldo", 0),
    "order_view":         ("🧾 Lihat Detail Pesanan", "Akun & Saldo", 0),
    "order_cancel":       ("🚫 Batalkan Pesanan", "Akun & Saldo", 0),
    "menu:balance":       ("💰 Menu Saldo Dompet", "Akun & Saldo", 0),
    "topup:start":        ("➕ Mulai Top-Up", "Akun & Saldo", 0),
    "topup_amt":          ("💵 Pilih Nominal Top-Up", "Akun & Saldo", 0),
    "topup:request":      ("📨 Request Top-Up", "Akun & Saldo", 0),
    "promo:claim_canva":  ("🎁 Klaim Promo Canva Pro", "Kampanye Promo", 2),
    "promo:claim_capcut": ("🎬 Klaim Promo CapCut Pro", "Kampanye Promo", 2),
    "promo:view_canva":   ("👀 Buka Layar Promo Canva", "Kampanye Promo", 1),
    "promo:view_capcut":  ("👀 Buka Layar Promo CapCut", "Kampanye Promo", 1),
    "promo:ignore_canva": ("🙈 Abaikan Promo Canva", "Kampanye Promo", 0),
    "promo:ignore_capcut":("🙈 Abaikan Promo CapCut", "Kampanye Promo", 0),
    "fjoin:gate":         ("🔒 Tampil Gate Wajib Join Channel", "Navigasi", 1),
    "fjoin:verified":     ("✅ Lolos Verifikasi Join Channel", "Navigasi", 1),
    "fjoin":              ("🔄 Cek Verifikasi Join Channel", "Navigasi", 1),
    "menu:notifications": ("🔔 Pengaturan Notifikasi", "Akun & Saldo", 0),
    "menu:reseller_api":  ("🔌 Reseller API", "Akun & Saldo", 0),
    "api:regen_key":      ("🔑 Regenerate API Key", "Akun & Saldo", 0),
    "menu:support":       ("🆘 Bantuan CS", "Bantuan", 0),
    "menu:lang":          ("🌐 Menu Bahasa", "Pengaturan", 0),
    "set_lang":           ("🌐 Ganti Bahasa", "Pengaturan", 0),
    "text":               ("💬 Kirim Pesan Teks", "Lainnya", 0),
    "media":              ("📎 Kirim Foto/File", "Lainnya", 0),
    "other":              ("❓ Aksi Lainnya", "Lainnya", 0),
}

FUNNEL_STAGES: list[tuple[int, str]] = [
    (1, "🏁 Masuk Bot"),
    (2, "🛍️ Buka Katalog"),
    (3, "🔍 Lihat Produk"),
    (4, "🛒 Checkout"),
    (5, "💳 Pilih Pembayaran"),
    (6, "✅ Konfirmasi Bayar"),
]

CATEGORY_COLORS: dict[str, str] = {
    "Navigasi": "#6c63ff",
    "Katalog": "#22d3ee",
    "Produk": "#a855f7",
    "Checkout": "#f97316",
    "Pembayaran": "#10b981",
    "Akun & Saldo": "#eab308",
    "Bantuan": "#ec4899",
    "Kampanye Promo": "#f43f5e",
    "Pengaturan": "#64748b",
    "Lainnya": "#475569",
}

CATEGORY_LABELS: dict[str, str] = {
    "ai": "🤖 AI Tools", "stream": "🎬 Streaming", "vpn": "🛡️ VPN & Proxy",
    "prod": "💼 Produktivitas", "api": "🔌 API", "all": "🗂️ Semua",
}

PAY_LABELS: dict[str, str] = {
    "qris": "QRIS", "dana": "DANA", "bank": "Transfer Bank", "balance": "Saldo Akun",
}

RANGE_PRESETS: dict[str, str] = {
    "1h": "1 Jam Terakhir",
    "today": "Hari Ini",
    "yesterday": "Kemarin",
    "24h": "24 Jam Terakhir",
    "7d": "7 Hari Terakhir",
    "30d": "30 Hari Terakhir",
    "90d": "90 Hari Terakhir",
    "all": "Semua Waktu",
}

DAY_NAMES = ["Min", "Sen", "Sel", "Rab", "Kam", "Jum", "Sab"]


def _safe_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def classify(event_type: str, raw: str) -> dict:
    """
    Map a raw interaction to a feature descriptor.
    event_type: 'command' | 'callback' | 'text' | 'media'
    raw: full command text / callback_data / message text
    """
    raw = (raw or "").strip()
    target: Optional[str] = None
    target_kind: Optional[str] = None
    key = "other"

    if event_type == "command":
        parts = raw.split()
        cmd = parts[0].lstrip("/").split("@")[0].lower() if parts else ""
        if cmd == "start":
            if len(parts) > 1:
                arg = parts[1].strip()
                if arg.startswith("prod_"):
                    key = "cmd:start_deeplink"
                    target, target_kind = arg.replace("prod_", ""), "product"
                elif arg.lower() in ("canva", "promo", "claim_canva", "canva_free", "canvapro"):
                    key = "promo:view_canva"
                    target, target_kind = "canva_pro", "promo"
                elif arg.lower() in ("capcut", "claim_capcut", "capcut_free", "capcutpro"):
                    key = "promo:view_capcut"
                    target, target_kind = "capcut_pro", "promo"
                else:
                    key = "cmd:start"
            else:
                key = "cmd:start"
        elif cmd in ("canva", "klaim"):
            key = "promo:view_canva"
            target, target_kind = "canva_pro", "promo"
        elif cmd == "capcut":
            key = "promo:view_capcut"
            target, target_kind = "capcut_pro", "promo"
        elif cmd in ("store", "toko", "produk", "products"):
            key = "cmd:store"
        elif cmd in ("orders", "pesanan"):
            key = "cmd:orders"
        elif cmd in ("balance", "saldo"):
            key = "cmd:balance"
        elif cmd in ("bantuan", "support", "help"):
            key = "cmd:bantuan"
        elif cmd == "admin":
            key = "cmd:admin"
        else:
            key = "cmd:other"
            target, target_kind = cmd, "command"

    elif event_type == "callback":
        if raw in FEATURES:
            key = raw
        else:
            prefix, _, rest = raw.partition(":")
            args = rest.split(":") if rest else []
            if prefix in FEATURES:
                key = prefix
            if prefix in ("prod", "buy", "buy_custom", "notify") and args:
                target, target_kind = args[0], "product"
            elif prefix in ("cat", "page") and args:
                target, target_kind = args[0], "category"
            elif prefix == "pay_method" and len(args) >= 2:
                target, target_kind = args[1], "payment"
            elif prefix in ("paid", "pay_retry", "cancel", "order_view", "order_cancel",
                            "midtrans_check", "tripay_check") and args:
                target, target_kind = args[0], "order"
            elif prefix == "topup_amt" and args:
                target, target_kind = args[0], "amount"
            elif prefix == "promo":
                key = raw
                if args:
                    target, target_kind = args[0], "promo"
            elif prefix == "set_lang" and args:
                target, target_kind = args[0], "lang"
            elif key == "other":
                target, target_kind = prefix[:24], "raw"

    elif event_type == "text":
        if raw.isdigit():
            key = "qty_input"
            target, target_kind = raw[:8], "qty"
        else:
            key = "text"

    elif event_type == "media":
        key = "media"

    label, category, stage = FEATURES.get(key, FEATURES["other"])
    return {
        "action_key": key,
        "label": label,
        "category": category,
        "stage": stage,
        "target": target,
        "target_kind": target_kind,
    }


def resolve_range(range_key: str = "24h", start: Optional[str] = None,
                  end: Optional[str] = None) -> tuple[float, float, str, str]:
    """Return (start_ts, end_ts, normalized_key, human_label). Dates are WIB."""
    now = time.time()
    now_wib = datetime.now(WIB_TZ)
    midnight = now_wib.replace(hour=0, minute=0, second=0, microsecond=0)

    if start:
        try:
            s_dt = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=WIB_TZ)
            e_dt = datetime.strptime(end or start, "%Y-%m-%d").replace(tzinfo=WIB_TZ) + timedelta(days=1)
            if e_dt <= s_dt:
                s_dt, e_dt = e_dt - timedelta(days=1), s_dt + timedelta(days=1)
            label = f"{s_dt.strftime('%d/%m/%Y')} – {(e_dt - timedelta(days=1)).strftime('%d/%m/%Y')}"
            return s_dt.timestamp(), min(e_dt.timestamp(), now), "custom", label
        except ValueError:
            pass

    key = range_key if range_key in RANGE_PRESETS else "24h"
    if key == "1h":
        s = now - 3600
    elif key == "today":
        s = midnight.timestamp()
    elif key == "yesterday":
        return (midnight - timedelta(days=1)).timestamp(), midnight.timestamp(), key, RANGE_PRESETS[key]
    elif key == "24h":
        s = now - 86400
    elif key == "7d":
        s = now - 7 * 86400
    elif key == "30d":
        s = now - 30 * 86400
    elif key == "90d":
        s = now - 90 * 86400
    else:
        s = 0.0
    return s, now, key, RANGE_PRESETS[key]


def _fmt_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds}d"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}d"
    return f"{seconds // 3600}j {(seconds % 3600) // 60:02d}m"


def _pct_delta(current: float, previous: float) -> Optional[float]:
    if previous <= 0:
        return None if current <= 0 else 100.0
    return round((current - previous) / previous * 100.0, 1)


class InteractionTracker:
    """Singleton service: capture, stream, persist and analyze buyer interactions."""

    def __init__(self):
        self.db = None
        self.exclude_admin: bool = False
        self.retention_days: int = DEFAULT_RETENTION_DAYS
        self._queue: list[tuple] = []
        self._recent: deque[dict] = deque(maxlen=400)
        self._presence: dict[int, dict] = {}
        self._subscribers: set[asyncio.Queue] = set()
        self._product_names: dict[int, str] = {}
        self._flush_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        self._last_prune = 0.0
        self.started_at = time.time()

    # ── Lifecycle ───────────────────────────────────────────

    async def attach(self, db, start_writer: bool = True):
        """Bind to the shared Database, create schema, warm caches, start writer."""
        self.db = db
        await self._ensure_schema()
        self.exclude_admin = (await db.get_setting("interaction_exclude_admin", "0")) == "1"
        try:
            self.retention_days = max(7, int(await db.get_setting("interaction_retention_days",
                                                                   str(DEFAULT_RETENTION_DAYS))))
        except ValueError:
            self.retention_days = DEFAULT_RETENTION_DAYS
        await self._warm_from_db()
        if start_writer and not self._flush_task:
            self._flush_task = asyncio.create_task(self._flush_loop())
        logger.info("Interaction tracker attached (exclude_admin=%s, retention=%sd)",
                    self.exclude_admin, self.retention_days)

    async def stop(self):
        if self._flush_task:
            self._flush_task.cancel()
            self._flush_task = None
        await self.flush()

    async def _ensure_schema(self):
        await self.db.db.executescript("""
            CREATE TABLE IF NOT EXISTS user_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                event_type TEXT NOT NULL,
                action_key TEXT NOT NULL,
                category TEXT NOT NULL,
                stage INTEGER DEFAULT 0,
                target TEXT,
                target_kind TEXT,
                target_label TEXT,
                raw TEXT DEFAULT '',
                is_admin INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_ui_ts ON user_interactions(ts);
            CREATE INDEX IF NOT EXISTS idx_ui_user_ts ON user_interactions(user_id, ts);
            CREATE INDEX IF NOT EXISTS idx_ui_action_ts ON user_interactions(action_key, ts);
        """)
        await self.db.db.commit()

    async def _warm_from_db(self):
        """Restore presence + recent feed after a restart so 'live' views are never empty."""
        try:
            cur = await self.db.db.execute(
                "SELECT * FROM user_interactions ORDER BY id DESC LIMIT 200"
            )
            rows = await cur.fetchall()
            for r in reversed(rows):
                evt = self._row_to_event(r)
                self._recent.append(evt)
                if evt["ts"] >= time.time() - 15 * 60:
                    self._touch_presence(evt)
        except Exception as e:
            logger.debug(f"Warm-up skipped: {e}")

    # ── Capture ─────────────────────────────────────────────

    def capture(self, event) -> None:
        """Called from middleware. Extracts fields synchronously, persists async."""
        from aiogram.types import Message, CallbackQuery

        user = getattr(event, "from_user", None)
        if not user or user.is_bot:
            return

        if isinstance(event, CallbackQuery):
            data = event.data or ""
            if data in ("noop", ""):
                return
            event_type, raw = "callback", data
        elif isinstance(event, Message):
            if event.chat and event.chat.type != "private":
                return
            text = event.text or event.caption or ""
            if text.startswith("/"):
                event_type, raw = "command", text
            elif event.text:
                event_type, raw = "text", text
            else:
                event_type, raw = "media", event.content_type or "media"
        else:
            return

        asyncio.create_task(self.record(
            user_id=user.id,
            username=user.username or "",
            first_name=user.full_name or user.first_name or "",
            event_type=event_type,
            raw=raw,
        ))

    async def record(self, user_id: int, username: str, first_name: str,
                     event_type: str, raw: str, ts: Optional[float] = None) -> Optional[dict]:
        try:
            info = classify(event_type, raw)
            ts = ts or time.time()
            target_label = await self._target_label(info["target"], info["target_kind"])
            is_admin = 1 if (ADMIN_USER_ID and user_id == ADMIN_USER_ID) else 0
            # Never persist free-form chat text (privacy) — only structured actions.
            stored_raw = raw[:120] if event_type in ("callback", "command") else event_type

            evt = {
                "ts": ts,
                "user_id": user_id,
                "username": username,
                "first_name": first_name,
                "event_type": event_type,
                "action_key": info["action_key"],
                "label": info["label"],
                "category": info["category"],
                "stage": info["stage"],
                "target": info["target"],
                "target_kind": info["target_kind"],
                "target_label": target_label,
                "is_admin": bool(is_admin),
            }
            self._queue.append((
                ts, user_id, username, first_name, event_type, info["action_key"],
                info["category"], info["stage"], info["target"], info["target_kind"],
                target_label, stored_raw, is_admin,
            ))
            self._recent.append(evt)
            self._touch_presence(evt)
            self._publish({"type": "event", "event": self._public_event(evt),
                           "live": self.live_counts()})
            return evt
        except Exception as e:
            logger.warning(f"Interaction record failed: {e}")
            return None

    async def _target_label(self, target: Optional[str], kind: Optional[str]) -> Optional[str]:
        if not target:
            return None
        if kind == "product":
            pid = _safe_int(target)
            if pid is None:
                return None
            if pid not in self._product_names and self.db:
                try:
                    prod = await self.db.get_product(pid)
                    if prod:
                        name = prod.display_name() if hasattr(prod, "display_name") else prod.name
                        self._product_names[pid] = name
                except Exception:
                    pass
            return self._product_names.get(pid, f"Produk #{pid}")
        if kind == "category":
            return CATEGORY_LABELS.get(target, target)
        if kind == "payment":
            return PAY_LABELS.get(target, target.upper())
        if kind == "order":
            oid = _safe_int(target)
            return f"#ORD-{oid:06d}" if oid is not None else target
        if kind == "amount":
            amt = _safe_int(target)
            return f"Rp {amt:,}".replace(",", ".") if amt else target
        if kind == "lang":
            return {"id": "🇮🇩 Indonesia", "en": "🇬🇧 English"}.get(target, target)
        if kind == "qty":
            return f"{target} unit"
        return target

    def _touch_presence(self, evt: dict):
        self._presence[evt["user_id"]] = {
            "user_id": evt["user_id"],
            "username": evt["username"],
            "first_name": evt["first_name"],
            "last_seen": evt["ts"],
            "last_label": evt["label"],
            "last_target": evt.get("target_label"),
            "is_admin": evt.get("is_admin", False),
        }

    # ── Persistence ─────────────────────────────────────────

    async def _flush_loop(self):
        while True:
            try:
                await asyncio.sleep(FLUSH_INTERVAL_SECONDS)
                await self.flush()
                if time.time() - self._last_prune > 6 * 3600:
                    await self.prune()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(f"Interaction flush loop error: {e}")

    async def flush(self):
        if not self._queue or not self.db:
            return
        async with self._lock:
            batch, self._queue = self._queue, []
            try:
                await self.db.db.executemany("""
                    INSERT INTO user_interactions (
                        ts, user_id, username, first_name, event_type, action_key,
                        category, stage, target, target_kind, target_label, raw, is_admin
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, batch)
                await self.db.db.commit()
            except Exception as e:
                logger.error(f"Interaction flush failed ({len(batch)} rows re-queued): {e}")
                self._queue = batch + self._queue

    async def prune(self):
        self._last_prune = time.time()
        cutoff = time.time() - self.retention_days * 86400
        try:
            cur = await self.db.db.execute("DELETE FROM user_interactions WHERE ts < ?", (cutoff,))
            await self.db.db.commit()
            if cur.rowcount:
                logger.info(f"Pruned {cur.rowcount} interactions older than {self.retention_days} days")
        except Exception as e:
            logger.debug(f"Prune failed: {e}")

    async def set_exclude_admin(self, value: bool):
        self.exclude_admin = bool(value)
        if self.db:
            await self.db.set_setting("interaction_exclude_admin", "1" if value else "0")

    async def reset_all(self) -> int:
        await self.flush()
        cur = await self.db.db.execute("DELETE FROM user_interactions")
        await self.db.db.commit()
        self._recent.clear()
        self._presence.clear()
        return cur.rowcount or 0

    # ── Realtime (SSE pub/sub) ──────────────────────────────

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        self._subscribers.discard(q)

    def _publish(self, payload: dict):
        for q in list(self._subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def _visible(self, evt: dict) -> bool:
        return not (self.exclude_admin and evt.get("is_admin"))

    @staticmethod
    def _public_event(evt: dict) -> dict:
        dt = datetime.fromtimestamp(evt["ts"], WIB_TZ)
        return {
            "ts": evt["ts"],
            "time": dt.strftime("%H:%M:%S"),
            "date": dt.strftime("%d/%m/%Y"),
            "user_id": evt["user_id"],
            "username": evt["username"],
            "first_name": evt["first_name"],
            "action_key": evt["action_key"],
            "label": evt.get("label") or FEATURES.get(evt["action_key"], FEATURES["other"])[0],
            "category": evt["category"],
            "color": CATEGORY_COLORS.get(evt["category"], "#475569"),
            "stage": evt.get("stage", 0),
            "target_label": evt.get("target_label"),
            "is_admin": bool(evt.get("is_admin")),
        }

    @staticmethod
    def _row_to_event(r) -> dict:
        key = r["action_key"]
        return {
            "ts": r["ts"],
            "user_id": r["user_id"],
            "username": r["username"] or "",
            "first_name": r["first_name"] or "",
            "event_type": r["event_type"],
            "action_key": key,
            "label": FEATURES.get(key, FEATURES["other"])[0],
            "category": r["category"],
            "stage": r["stage"] or 0,
            "target": r["target"],
            "target_kind": r["target_kind"],
            "target_label": r["target_label"],
            "is_admin": bool(r["is_admin"]),
        }

    def live_counts(self) -> dict:
        now = time.time()
        people = [p for p in self._presence.values()
                  if not (self.exclude_admin and p.get("is_admin"))]
        online = [p for p in people if now - p["last_seen"] <= ONLINE_WINDOW_SECONDS]
        active_15 = [p for p in people if now - p["last_seen"] <= 15 * 60]
        last_min = sum(1 for e in self._recent if now - e["ts"] <= 60 and self._visible(e))
        return {
            "online_now": len(online),
            "active_15m": len(active_15),
            "events_last_minute": last_min,
            "server_time": datetime.now(WIB_TZ).strftime("%H:%M:%S"),
        }

    def online_users(self, window: int = ONLINE_WINDOW_SECONDS) -> list[dict]:
        now = time.time()
        res = []
        for p in sorted(self._presence.values(), key=lambda x: -x["last_seen"]):
            if now - p["last_seen"] > window:
                continue
            if self.exclude_admin and p.get("is_admin"):
                continue
            res.append({**p, "ago": int(now - p["last_seen"])})
        return res

    def recent_events(self, limit: int = 30, since: float = 0.0) -> list[dict]:
        items = [e for e in self._recent if e["ts"] > since and self._visible(e)]
        return [self._public_event(e) for e in items[-limit:]][::-1]

    # ── Analytics ───────────────────────────────────────────

    def _admin_clause(self, alias: str = "") -> str:
        col = f"{alias}is_admin" if alias else "is_admin"
        return f" AND {col}=0" if self.exclude_admin else ""

    async def _scalar(self, sql: str, params: tuple) -> Any:
        cur = await self.db.db.execute(sql, params)
        row = await cur.fetchone()
        return row[0] if row else None

    async def get_summary(self, range_key: str = "24h", start: Optional[str] = None,
                          end: Optional[str] = None) -> dict:
        await self.flush()
        s_ts, e_ts, key, label = resolve_range(range_key, start, end)
        adm = self._admin_clause()
        base = f"FROM user_interactions WHERE ts >= ? AND ts < ?{adm}"
        p = (s_ts, e_ts)

        if key == "all":
            first = await self._scalar(f"SELECT MIN(ts) FROM user_interactions WHERE 1=1{adm}", ())
            s_ts = float(first) if first else e_ts - 86400
            p = (s_ts, e_ts)

        total = await self._scalar(f"SELECT COUNT(*) {base}", p) or 0
        unique = await self._scalar(f"SELECT COUNT(DISTINCT user_id) {base}", p) or 0
        new_users = await self._scalar(f"""
            SELECT COUNT(*) FROM (
                SELECT user_id, MIN(ts) AS first_ts FROM user_interactions
                WHERE 1=1{adm} GROUP BY user_id
            ) WHERE first_ts >= ? AND first_ts < ?
        """, p) or 0

        # Previous period comparison (same length, immediately before)
        prev = {"total": None, "unique": None, "total_delta": None, "unique_delta": None}
        if key != "all":
            span = e_ts - s_ts
            pp = (s_ts - span, s_ts)
            p_total = await self._scalar(f"SELECT COUNT(*) {base}", pp) or 0
            p_unique = await self._scalar(f"SELECT COUNT(DISTINCT user_id) {base}", pp) or 0
            prev = {
                "total": p_total, "unique": p_unique,
                "total_delta": _pct_delta(total, p_total),
                "unique_delta": _pct_delta(unique, p_unique),
            }

        # Feature breakdown
        cur = await self.db.db.execute(f"""
            SELECT action_key, category, COUNT(*) AS cnt, COUNT(DISTINCT user_id) AS users
            {base} GROUP BY action_key ORDER BY cnt DESC
        """, p)
        features = []
        for r in await cur.fetchall():
            lbl, cat, stage = FEATURES.get(r["action_key"], FEATURES["other"])
            features.append({
                "key": r["action_key"], "label": lbl, "category": r["category"] or cat,
                "count": r["cnt"], "users": r["users"],
                "share": round(r["cnt"] / total * 100, 1) if total else 0.0,
                "user_reach": round(r["users"] / unique * 100, 1) if unique else 0.0,
                "color": CATEGORY_COLORS.get(r["category"] or cat, "#475569"),
            })

        categories: dict[str, dict] = {}
        for f in features:
            c = categories.setdefault(f["category"], {
                "category": f["category"], "count": 0,
                "color": CATEGORY_COLORS.get(f["category"], "#475569")})
            c["count"] += f["count"]
        cat_list = sorted(categories.values(), key=lambda x: -x["count"])
        for c in cat_list:
            c["share"] = round(c["count"] / total * 100, 1) if total else 0.0

        # Funnel — users whose deepest stage reached >= N
        cur = await self.db.db.execute(f"""
            SELECT user_id, MAX(stage) AS max_stage {base} GROUP BY user_id
        """, p)
        max_stages = [r["max_stage"] or 0 for r in await cur.fetchall()]
        orders_info = await self._orders_in_range(s_ts, e_ts)
        funnel = []
        base_count = len(max_stages) or 0
        prev_count = None
        for stage, stage_label in FUNNEL_STAGES:
            cnt = sum(1 for m in max_stages if m >= stage) if stage > 1 else base_count
            funnel.append({
                "stage": stage, "label": stage_label, "users": cnt,
                "pct_of_top": round(cnt / base_count * 100, 1) if base_count else 0.0,
                "step_conversion": (round(cnt / prev_count * 100, 1) if prev_count else None),
            })
            prev_count = cnt if cnt else prev_count
        buyers = orders_info["delivered_customers"]
        funnel.append({
            "stage": 7, "label": "📦 Order Terkirim", "users": buyers,
            "pct_of_top": round(buyers / base_count * 100, 1) if base_count else 0.0,
            "step_conversion": (round(buyers / prev_count * 100, 1) if prev_count else None),
        })

        # Sessions & engagement
        cur = await self.db.db.execute(f"SELECT user_id, ts {base} ORDER BY user_id, ts", p)
        sessions = 0
        bounce = 0
        durations: list[float] = []
        last_uid, sess_start, sess_last, sess_events = None, 0.0, 0.0, 0
        async for r in cur:
            uid, ts = r["user_id"], r["ts"]
            if uid != last_uid or ts - sess_last > SESSION_GAP_SECONDS:
                if last_uid is not None:
                    sessions += 1
                    durations.append(sess_last - sess_start)
                    bounce += 1 if sess_events == 1 else 0
                last_uid, sess_start, sess_events = uid, ts, 0
            sess_last = ts
            sess_events += 1
        if last_uid is not None:
            sessions += 1
            durations.append(sess_last - sess_start)
            bounce += 1 if sess_events == 1 else 0
        avg_session = sum(durations) / len(durations) if durations else 0.0

        # Heatmap (WIB day-of-week x hour)
        cur = await self.db.db.execute(f"""
            SELECT CAST(strftime('%w', ts, 'unixepoch', '+7 hours') AS INTEGER) AS dow,
                   CAST(strftime('%H', ts, 'unixepoch', '+7 hours') AS INTEGER) AS hr,
                   COUNT(*) AS cnt
            {base} GROUP BY dow, hr
        """, p)
        heatmap = [[0] * 24 for _ in range(7)]
        hours = [0] * 24
        for r in await cur.fetchall():
            heatmap[r["dow"]][r["hr"]] = r["cnt"]
            hours[r["hr"]] += r["cnt"]
        day_totals = [sum(row) for row in heatmap]
        peak_hour = max(range(24), key=lambda h: hours[h]) if total else None
        peak_day = max(range(7), key=lambda d: day_totals[d]) if total else None

        timeline = await self._timeline(s_ts, e_ts, adm)
        top_products = await self._top_products(s_ts, e_ts, adm)
        top_users = await self._top_users(s_ts, e_ts, adm)

        checkout_users = next((f["users"] for f in funnel if f["stage"] == 4), 0)
        paid_users = next((f["users"] for f in funnel if f["stage"] == 6), 0)

        return {
            "range": {
                "key": key, "label": label, "start_ts": s_ts, "end_ts": e_ts,
                "start": datetime.fromtimestamp(s_ts, WIB_TZ).strftime("%d/%m/%Y %H:%M"),
                "end": datetime.fromtimestamp(e_ts, WIB_TZ).strftime("%d/%m/%Y %H:%M"),
            },
            "generated_at": datetime.now(WIB_TZ).strftime("%d/%m/%Y %H:%M:%S WIB"),
            "exclude_admin": self.exclude_admin,
            "kpi": {
                "total_interactions": total,
                "unique_users": unique,
                "new_users": new_users,
                "returning_users": max(0, unique - new_users),
                "avg_actions_per_user": round(total / unique, 1) if unique else 0.0,
                "sessions": sessions,
                "avg_session_seconds": round(avg_session, 1),
                "avg_session_label": _fmt_duration(avg_session),
                "bounce_rate": round(bounce / sessions * 100, 1) if sessions else 0.0,
                "checkout_rate": round(checkout_users / unique * 100, 1) if unique else 0.0,
                "payment_rate": round(paid_users / checkout_users * 100, 1) if checkout_users else 0.0,
                "buyer_conversion": round(buyers / unique * 100, 1) if unique else 0.0,
                "peak_hour": peak_hour,
                "peak_hour_label": f"{peak_hour:02d}:00–{(peak_hour + 1) % 24:02d}:00" if peak_hour is not None else "—",
                "peak_day": DAY_NAMES[peak_day] if peak_day is not None else "—",
            },
            "previous": prev,
            "orders": orders_info,
            "features": features,
            "categories": cat_list,
            "funnel": funnel,
            "heatmap": heatmap,
            "hours": hours,
            "day_names": DAY_NAMES,
            "timeline": timeline,
            "top_products": top_products,
            "top_users": top_users,
            "live": self.live_counts(),
        }

    async def _orders_in_range(self, s_ts: float, e_ts: float) -> dict:
        excl = f" AND customer_id != {int(ADMIN_USER_ID)}" if (self.exclude_admin and ADMIN_USER_ID) else ""
        try:
            cur = await self.db.db.execute(f"""
                SELECT COUNT(*) AS created,
                       COALESCE(SUM(CASE WHEN status='delivered' THEN 1 ELSE 0 END), 0) AS delivered,
                       COUNT(DISTINCT CASE WHEN status='delivered' THEN customer_id END) AS delivered_customers,
                       COALESCE(SUM(CASE WHEN status='delivered' THEN our_price ELSE 0 END), 0) AS revenue
                FROM orders
                WHERE created_at >= datetime(?, 'unixepoch') AND created_at < datetime(?, 'unixepoch')
                  AND supplier_id != 'topup'{excl}
            """, (s_ts, e_ts))
            r = await cur.fetchone()
            return {
                "created": r["created"] or 0,
                "delivered": r["delivered"] or 0,
                "delivered_customers": r["delivered_customers"] or 0,
                "revenue_usd": round(r["revenue"] or 0.0, 2),
            }
        except Exception as e:
            logger.debug(f"Order range stats failed: {e}")
            return {"created": 0, "delivered": 0, "delivered_customers": 0, "revenue_usd": 0.0}

    async def _timeline(self, s_ts: float, e_ts: float, adm: str) -> dict:
        span = max(1.0, e_ts - s_ts)
        if span <= 3 * 3600:
            step, fmt, gran = 300, "%H:%M", "5 menit"
        elif span <= 2 * 86400 + 1:
            step, fmt, gran = 3600, "%d/%m %H:00", "per jam"
        else:
            step, fmt, gran = 86400, "%d/%m", "per hari"

        if step == 86400:
            first = datetime.fromtimestamp(s_ts, WIB_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
            origin = first.timestamp()
        else:
            origin = s_ts - (s_ts % step)

        buckets = int((e_ts - origin) // step) + 1
        if buckets > 400:
            step = int(span / 200) + 1
            buckets = int((e_ts - origin) // step) + 1

        cur = await self.db.db.execute(f"""
            SELECT CAST((ts - ?) / ? AS INTEGER) AS b, COUNT(*) AS cnt, COUNT(DISTINCT user_id) AS users
            FROM user_interactions WHERE ts >= ? AND ts < ?{adm}
            GROUP BY b
        """, (origin, step, s_ts, e_ts))
        counts = {r["b"]: (r["cnt"], r["users"]) for r in await cur.fetchall()}
        labels, interactions, users = [], [], []
        for i in range(buckets):
            labels.append(datetime.fromtimestamp(origin + i * step, WIB_TZ).strftime(fmt))
            c, u = counts.get(i, (0, 0))
            interactions.append(c)
            users.append(u)
        return {"labels": labels, "interactions": interactions, "users": users, "granularity": gran}

    async def _top_products(self, s_ts: float, e_ts: float, adm: str, limit: int = 10) -> list[dict]:
        cur = await self.db.db.execute(f"""
            SELECT ui.target AS pid,
                   MAX(ui.target_label) AS label,
                   p.name AS pname, p.emoji AS emoji, p.duration AS duration, p.stock AS stock,
                   SUM(CASE WHEN ui.action_key IN ('prod','cmd:start_deeplink') THEN 1 ELSE 0 END) AS views,
                   COUNT(DISTINCT CASE WHEN ui.action_key IN ('prod','cmd:start_deeplink') THEN ui.user_id END) AS viewers,
                   SUM(CASE WHEN ui.action_key IN ('buy','buy_custom') THEN 1 ELSE 0 END) AS checkouts,
                   SUM(CASE WHEN ui.action_key = 'notify' THEN 1 ELSE 0 END) AS notify_req
            FROM user_interactions ui
            LEFT JOIN products p ON p.id = CAST(ui.target AS INTEGER)
            WHERE ui.ts >= ? AND ui.ts < ? AND ui.target_kind = 'product'{self._admin_clause('ui.')}
            GROUP BY ui.target
            ORDER BY views DESC, checkouts DESC
            LIMIT ?
        """, (s_ts, e_ts, limit))
        res = []
        for r in await cur.fetchall():
            name = r["pname"]
            if name:
                name = f"{r['emoji'] or ''} {name}".strip() + (f" • {r['duration']}" if r["duration"] else "")
            else:
                name = r["label"] or f"Produk #{r['pid']}"
            views = r["views"] or 0
            checkouts = r["checkouts"] or 0
            res.append({
                "product_id": _safe_int(r["pid"]),
                "name": name,
                "stock": r["stock"],
                "views": views,
                "viewers": r["viewers"] or 0,
                "checkouts": checkouts,
                "notify_requests": r["notify_req"] or 0,
                "conversion": round(checkouts / views * 100, 1) if views else 0.0,
            })
        return res

    async def _top_users(self, s_ts: float, e_ts: float, adm: str, limit: int = 10) -> list[dict]:
        cur = await self.db.db.execute(f"""
            SELECT ui.user_id, MAX(ui.username) AS username, MAX(ui.first_name) AS first_name,
                   COUNT(*) AS cnt, MAX(ui.stage) AS max_stage, MAX(ui.ts) AS last_ts,
                   MIN(ui.ts) AS first_ts, MAX(ui.is_admin) AS is_admin,
                   c.total_orders AS total_orders, c.total_spent AS total_spent
            FROM user_interactions ui
            LEFT JOIN customers c ON c.id = ui.user_id
            WHERE ui.ts >= ? AND ui.ts < ?{self._admin_clause('ui.')}
            GROUP BY ui.user_id ORDER BY cnt DESC LIMIT ?
        """, (s_ts, e_ts, limit))
        stage_names = dict(FUNNEL_STAGES)
        res = []
        for r in await cur.fetchall():
            ms = r["max_stage"] or 0
            res.append({
                "user_id": r["user_id"],
                "username": r["username"] or "",
                "first_name": r["first_name"] or "",
                "interactions": r["cnt"],
                "deepest_stage": ms,
                "deepest_stage_label": stage_names.get(ms, "—"),
                "last_seen": datetime.fromtimestamp(r["last_ts"], WIB_TZ).strftime("%d/%m %H:%M"),
                "total_orders": r["total_orders"] or 0,
                "total_spent": round(r["total_spent"] or 0.0, 2),
                "is_admin": bool(r["is_admin"]),
            })
        return res

    async def get_events_since(self, since_ts: float = 0.0, limit: int = 50) -> list[dict]:
        """Newest-first events after `since_ts` (DB-backed; works across processes)."""
        await self.flush()
        cur = await self.db.db.execute(f"""
            SELECT * FROM user_interactions WHERE ts > ?{self._admin_clause()}
            ORDER BY ts DESC LIMIT ?
        """, (since_ts, limit))
        return [self._public_event(self._row_to_event(r)) for r in await cur.fetchall()]

    async def get_minute_series(self, minutes: int = 60) -> dict:
        """Per-minute counts for the last N minutes (live sparkline)."""
        await self.flush()
        now = time.time()
        origin = now - minutes * 60
        cur = await self.db.db.execute(f"""
            SELECT CAST((ts - ?) / 60 AS INTEGER) AS b, COUNT(*) AS cnt
            FROM user_interactions WHERE ts >= ?{self._admin_clause()} GROUP BY b
        """, (origin, origin))
        counts = {r["b"]: r["cnt"] for r in await cur.fetchall()}
        labels = [datetime.fromtimestamp(origin + (i + 1) * 60, WIB_TZ).strftime("%H:%M") for i in range(minutes)]
        return {"labels": labels, "counts": [counts.get(i, 0) for i in range(minutes)]}

    async def get_user_journey(self, user_id: int, limit: int = 150) -> dict:
        await self.flush()
        cur = await self.db.db.execute(
            "SELECT * FROM user_interactions WHERE user_id=? ORDER BY ts DESC LIMIT ?",
            (user_id, limit),
        )
        events = [self._public_event(self._row_to_event(r)) for r in await cur.fetchall()]
        cur = await self.db.db.execute("""
            SELECT COUNT(*) AS total, MIN(ts) AS first_ts, MAX(ts) AS last_ts, MAX(stage) AS max_stage
            FROM user_interactions WHERE user_id=?
        """, (user_id,))
        agg = await cur.fetchone()
        cur = await self.db.db.execute("""
            SELECT action_key, COUNT(*) AS cnt FROM user_interactions
            WHERE user_id=? GROUP BY action_key ORDER BY cnt DESC LIMIT 5
        """, (user_id,))
        fav = [{"label": FEATURES.get(r["action_key"], FEATURES["other"])[0], "count": r["cnt"]}
               for r in await cur.fetchall()]
        cur = await self.db.db.execute(
            "SELECT username, first_name, total_orders, total_spent, joined_at, balance FROM customers WHERE id=?",
            (user_id,),
        )
        cust = await cur.fetchone()
        presence = self._presence.get(user_id)
        return {
            "user_id": user_id,
            "username": (cust["username"] if cust else "") or (events[0]["username"] if events else ""),
            "first_name": (cust["first_name"] if cust else "") or (events[0]["first_name"] if events else ""),
            "total_orders": (cust["total_orders"] if cust else 0) or 0,
            "total_spent": round((cust["total_spent"] if cust else 0) or 0.0, 2),
            "balance": round((cust["balance"] if cust else 0) or 0.0, 2),
            "joined_at": cust["joined_at"] if cust else None,
            "total_interactions": agg["total"] or 0,
            "first_seen": datetime.fromtimestamp(agg["first_ts"], WIB_TZ).strftime("%d/%m/%Y %H:%M") if agg["first_ts"] else "—",
            "last_seen": datetime.fromtimestamp(agg["last_ts"], WIB_TZ).strftime("%d/%m/%Y %H:%M:%S") if agg["last_ts"] else "—",
            "deepest_stage_label": dict(FUNNEL_STAGES).get(agg["max_stage"] or 0, "—"),
            "online": bool(presence and time.time() - presence["last_seen"] <= ONLINE_WINDOW_SECONDS),
            "favorites": fav,
            "events": events,
        }

    async def export_csv(self, range_key: str = "7d", start: Optional[str] = None,
                         end: Optional[str] = None) -> str:
        await self.flush()
        s_ts, e_ts, _, _ = resolve_range(range_key, start, end)
        cur = await self.db.db.execute(f"""
            SELECT ts, user_id, username, first_name, event_type, action_key, category,
                   stage, target_label, is_admin
            FROM user_interactions WHERE ts >= ? AND ts < ?{self._admin_clause()} ORDER BY ts
        """, (s_ts, e_ts))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["waktu_wib", "user_id", "username", "nama", "tipe", "fitur", "kategori",
                    "tahap_funnel", "target", "admin"])
        async for r in cur:
            w.writerow([
                datetime.fromtimestamp(r["ts"], WIB_TZ).strftime("%Y-%m-%d %H:%M:%S"),
                r["user_id"], r["username"], r["first_name"], r["event_type"],
                FEATURES.get(r["action_key"], FEATURES["other"])[0], r["category"],
                r["stage"], r["target_label"] or "", "ya" if r["is_admin"] else "tidak",
            ])
        return buf.getvalue()


tracker = InteractionTracker()
