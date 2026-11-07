"""
Admin Bot — Buyer Interaction Analytics screens.

Callback scheme (all < 64 bytes):
  ia:sum:<range>        Overview KPI + top features + funnel snapshot
  ia:feat:<range>       Full feature usage breakdown with % share
  ia:fun:<range>        Purchase funnel conversion
  ia:hour:<range>       Peak hours & days distribution
  ia:prod:<range>       Most viewed / checked-out products
  ia:usr:<range>        Most active buyers (tap for journey)
  ia:u:<uid>:<range>    Single buyer journey timeline
  ia:live               Realtime feed (online buyers + latest actions)
  ia:livego / ia:livestop  Auto-refresh live feed every 8s for ~3 minutes
  ia:adm:<range>        Toggle include/exclude admin's own interactions
"""
import asyncio
import html
import logging
import time

from aiogram import Router, F, Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config.settings import ADMIN_USER_ID, get_wib_now
from core.interaction_tracker import tracker, RANGE_PRESETS

logger = logging.getLogger("dropship.stock_bot.interactions")

router = Router()

TG_RANGES = [("1h", "1J"), ("today", "Hari Ini"), ("24h", "24J"),
             ("7d", "7H"), ("30d", "30H"), ("all", "Semua")]
LIVE_TICK_SECONDS = 8
LIVE_TICKS = 22
_live_tasks: dict[int, asyncio.Task] = {}


@router.callback_query.outer_middleware()
async def _ack_middleware(handler, event: CallbackQuery, data):
    cb_data = event.data or ""
    if cb_data.startswith("ia:") and not cb_data.startswith("ia:adm:"):
        try:
            await event.answer()
        except Exception:
            pass
    return await handler(event, data)


def _is_admin(user_id: int) -> bool:
    return user_id == ADMIN_USER_ID


def _bar(pct: float, width: int = 10) -> str:
    filled = max(0, min(width, round(pct / 100 * width)))
    if pct > 0 and filled == 0:
        filled = 1
    return "█" * filled + "░" * (width - filled)


def _delta(value) -> str:
    if value is None:
        return ""
    if value > 0:
        return f" <i>▲ +{value}%</i>"
    if value < 0:
        return f" <i>▼ {value}%</i>"
    return " <i>• 0%</i>"


def _who(username: str, first_name: str, user_id: int) -> str:
    if username:
        return f"@{html.escape(username)}"
    if first_name:
        return html.escape(first_name[:20])
    return f"ID {user_id}"


def _ago(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}d lalu"
    if seconds < 3600:
        return f"{seconds // 60}m lalu"
    return f"{seconds // 3600}j lalu"


def _range_rows(view: str, current: str) -> list[list[InlineKeyboardButton]]:
    btns = [
        InlineKeyboardButton(text=("✅ " if key == current else "") + lbl, callback_data=f"ia:{view}:{key}")
        for key, lbl in TG_RANGES
    ]
    return [btns[:3], btns[3:]]


def _nav_keyboard(view: str, rng: str, extra: list[list[InlineKeyboardButton]] = None) -> InlineKeyboardMarkup:
    rows = _range_rows(view, rng)
    if extra:
        rows.extend(extra)
    rows.append([
        InlineKeyboardButton(text="📊 Ringkasan", callback_data=f"ia:sum:{rng}"),
        InlineKeyboardButton(text="🧩 Fitur", callback_data=f"ia:feat:{rng}"),
        InlineKeyboardButton(text="🎯 Funnel", callback_data=f"ia:fun:{rng}"),
    ])
    rows.append([
        InlineKeyboardButton(text="⏰ Jam Ramai", callback_data=f"ia:hour:{rng}"),
        InlineKeyboardButton(text="📦 Produk", callback_data=f"ia:prod:{rng}"),
        InlineKeyboardButton(text="👥 Pembeli", callback_data=f"ia:usr:{rng}"),
    ])
    rows.append([
        InlineKeyboardButton(text="🔴 Live Feed", callback_data="ia:live"),
        InlineKeyboardButton(text="🔄 Refresh", callback_data=f"ia:{view}:{rng}"),
    ])
    admin_lbl = "🙈 Sembunyikan Aksi Admin" if not tracker.exclude_admin else "👁️ Tampilkan Aksi Admin"
    rows.append([
        InlineKeyboardButton(text=admin_lbl, callback_data=f"ia:adm:{rng}"),
        InlineKeyboardButton(text="🏠 Menu Admin", callback_data="adm:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _header(title: str, data: dict) -> str:
    r = data["range"]
    live = data["live"]
    admin_note = " • tanpa admin" if data["exclude_admin"] else ""
    return (
        f"👁️ <b>{title}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📅 <b>{html.escape(r['label'])}</b>{admin_note}\n"
        f"🗓️ <code>{r['start']}</code> → <code>{r['end']}</code>\n"
        f"🟢 Online sekarang: <b>{live['online_now']}</b> • Aktif 15m: <b>{live['active_15m']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
    )


def _footer(data: dict) -> str:
    return f"\n━━━━━━━━━━━━━━━━━━━━\n🕒 <i>Diperbarui {data['generated_at']}</i>"


# ── Renderers ───────────────────────────────────────────────

def render_summary(d: dict) -> str:
    k, prev, o = d["kpi"], d["previous"], d["orders"]
    lines = [_header("DETEKSI INTERAKSI PEMBELI", d)]
    if k["total_interactions"] == 0:
        lines.append("📭 <i>Belum ada interaksi pembeli pada rentang waktu ini.</i>\n"
                     "Coba pilih rentang lebih panjang atau buka bot store untuk menguji.")
        return "".join(lines) + _footer(d)

    lines.append(
        "📈 <b>Ringkasan Aktivitas</b>\n"
        f"• Total interaksi: <b>{k['total_interactions']:,}</b>{_delta(prev['total_delta'])}\n"
        f"• Pembeli unik: <b>{k['unique_users']:,}</b>{_delta(prev['unique_delta'])}\n"
        f"• Pengguna baru: <b>{k['new_users']}</b> • Kembali: <b>{k['returning_users']}</b>\n"
        f"• Rata-rata aksi/orang: <b>{k['avg_actions_per_user']}</b>\n"
        f"• Sesi: <b>{k['sessions']}</b> • Durasi rata²: <b>{k['avg_session_label']}</b>\n"
        f"• Bounce rate: <b>{k['bounce_rate']}%</b>\n"
        f"• ⏰ Jam tersibuk: <b>{k['peak_hour_label']} WIB</b> • Hari: <b>{k['peak_day']}</b>\n\n"
        "💰 <b>Konversi Penjualan</b>\n"
        f"• Checkout rate: <b>{k['checkout_rate']}%</b> dari pengunjung\n"
        f"• Lanjut bayar: <b>{k['payment_rate']}%</b> dari yang checkout\n"
        f"• Jadi pembeli: <b>{k['buyer_conversion']}%</b> "
        f"({o['delivered_customers']} org • {o['delivered']} order terkirim)\n\n"
        "🧩 <b>Top 6 Fitur Dipakai</b>\n"
    )
    for f in d["features"][:6]:
        lines.append(f"<code>{_bar(f['share'], 8)}</code> {f['share']:>4}% {html.escape(f['label'])} "
                     f"<i>({f['count']}×, {f['users']} org)</i>\n")

    lines.append("\n🎯 <b>Funnel Singkat</b>\n")
    for st in d["funnel"]:
        lines.append(f"{html.escape(st['label'])}: <b>{st['users']}</b> ({st['pct_of_top']}%)\n")
    return "".join(lines) + _footer(d)


def render_features(d: dict) -> str:
    lines = [_header("PENGGUNAAN FITUR BOT STORE", d)]
    if not d["features"]:
        lines.append("📭 <i>Belum ada data fitur.</i>")
        return "".join(lines) + _footer(d)
    lines.append("📂 <b>Per Kategori</b>\n")
    for c in d["categories"]:
        lines.append(f"<code>{_bar(c['share'], 10)}</code> {c['share']:>4}% <b>{html.escape(c['category'])}</b> ({c['count']}×)\n")
    lines.append("\n🧩 <b>Semua Fitur</b> <i>(% total klik • jangkauan pembeli)</i>\n")
    for i, f in enumerate(d["features"][:30], 1):
        lines.append(
            f"{i}. {html.escape(f['label'])}\n"
            f"   <code>{_bar(f['share'], 10)}</code> <b>{f['share']}%</b> • {f['count']}× • "
            f"{f['users']} org ({f['user_reach']}%)\n"
        )
    return "".join(lines) + _footer(d)


def render_funnel(d: dict) -> str:
    lines = [_header("FUNNEL PEMBELIAN", d)]
    top = d["funnel"][0]["users"] if d["funnel"] else 0
    if not top:
        lines.append("📭 <i>Belum ada pengunjung pada rentang ini.</i>")
        return "".join(lines) + _footer(d)
    for st in d["funnel"]:
        step = f" • lanjut <b>{st['step_conversion']}%</b>" if st["step_conversion"] is not None else ""
        lines.append(
            f"{html.escape(st['label'])}\n"
            f"<code>{_bar(st['pct_of_top'], 14)}</code> <b>{st['users']}</b> org ({st['pct_of_top']}%){step}\n\n"
        )
    worst = None
    for a, b in zip(d["funnel"], d["funnel"][1:]):
        if a["users"] and (worst is None or (b["users"] / a["users"]) < worst[2]):
            worst = (a["label"], b["label"], b["users"] / a["users"])
    if worst:
        drop = round((1 - worst[2]) * 100, 1)
        lines.append(f"⚠️ <b>Titik bocor terbesar:</b> {html.escape(worst[0])} → {html.escape(worst[1])} "
                     f"(<b>{drop}%</b> berhenti)")
    return "".join(lines) + _footer(d)


def render_hours(d: dict) -> str:
    lines = [_header("JAM & HARI PALING RAMAI", d)]
    hours = d["hours"]
    mx = max(hours) if any(hours) else 0
    if not mx:
        lines.append("📭 <i>Belum ada data waktu.</i>")
        return "".join(lines) + _footer(d)
    lines.append("⏰ <b>Distribusi Per Jam (WIB)</b>\n")
    for h in range(24):
        if hours[h] == 0:
            continue
        pct = hours[h] / mx * 100
        star = " 🔥" if hours[h] == mx else ""
        lines.append(f"<code>{h:02d}:00 {_bar(pct, 12)}</code> {hours[h]}{star}\n")
    day_tot = [sum(r) for r in d["heatmap"]]
    dmx = max(day_tot) or 1
    lines.append("\n📅 <b>Distribusi Per Hari</b>\n")
    order = [1, 2, 3, 4, 5, 6, 0]
    for di in order:
        lines.append(f"<code>{d['day_names'][di]} {_bar(day_tot[di] / dmx * 100, 12)}</code> {day_tot[di]}\n")
    lines.append(f"\n💡 <i>Waktu terbaik broadcast/promo: sekitar <b>{d['kpi']['peak_hour_label']} WIB</b> "
                 f"pada hari <b>{d['kpi']['peak_day']}</b>.</i>")
    return "".join(lines) + _footer(d)


def render_products(d: dict) -> str:
    lines = [_header("PRODUK PALING DIMINATI", d)]
    if not d["top_products"]:
        lines.append("📭 <i>Belum ada produk yang dilihat pembeli.</i>")
        return "".join(lines) + _footer(d)
    for i, p in enumerate(d["top_products"], 1):
        stock = f" • stok {p['stock']}" if p["stock"] is not None else ""
        notify = f" • 🔔 {p['notify_requests']} minta restock" if p["notify_requests"] else ""
        lines.append(
            f"{i}. <b>{html.escape(p['name'][:48])}</b>\n"
            f"   👀 {p['views']} lihat ({p['viewers']} org) • 🛒 {p['checkouts']} checkout • "
            f"🎯 {p['conversion']}%{stock}{notify}\n"
        )
    return "".join(lines) + _footer(d)


def render_users(d: dict) -> str:
    lines = [_header("PEMBELI PALING AKTIF", d)]
    if not d["top_users"]:
        lines.append("📭 <i>Belum ada pembeli aktif.</i>")
        return "".join(lines) + _footer(d)
    for i, u in enumerate(d["top_users"], 1):
        tag = " 🛡️admin" if u["is_admin"] else ""
        lines.append(
            f"{i}. <b>{_who(u['username'], u['first_name'], u['user_id'])}</b>{tag} "
            f"<code>{u['user_id']}</code>\n"
            f"   ⚡ {u['interactions']} aksi • tahap {html.escape(u['deepest_stage_label'])} • "
            f"🧾 {u['total_orders']} order • 🕒 {u['last_seen']}\n"
        )
    lines.append("\n👇 <i>Ketuk nama untuk melihat jejak (journey) pembeli.</i>")
    return "".join(lines) + _footer(d)


def render_journey(j: dict) -> str:
    who = _who(j["username"], j["first_name"], j["user_id"])
    status = "🟢 Online" if j["online"] else "⚪ Offline"
    lines = [
        f"🧭 <b>JEJAK PEMBELI {who}</b>\n",
        "━━━━━━━━━━━━━━━━━━━━\n",
        f"🆔 <code>{j['user_id']}</code> • {status}\n",
        f"⚡ Total interaksi: <b>{j['total_interactions']}</b>\n",
        f"🎯 Tahap terdalam: <b>{html.escape(j['deepest_stage_label'])}</b>\n",
        f"🧾 Order: <b>{j['total_orders']}</b> • Belanja: <b>${j['total_spent']:.2f}</b>\n",
        f"🕐 Pertama: <code>{j['first_seen']}</code>\n",
        f"🕒 Terakhir: <code>{j['last_seen']}</code>\n",
    ]
    if j["favorites"]:
        lines.append("\n⭐ <b>Fitur Favorit</b>\n")
        for f in j["favorites"][:4]:
            lines.append(f"• {html.escape(f['label'])} — {f['count']}×\n")
    lines.append("\n📜 <b>15 Aksi Terakhir</b>\n")
    for e in j["events"][:15]:
        tgt = f" → <i>{html.escape(str(e['target_label'])[:32])}</i>" if e["target_label"] else ""
        lines.append(f"<code>{e['date'][:5]} {e['time']}</code> {html.escape(e['label'])}{tgt}\n")
    return "".join(lines)


def render_live() -> str:
    live = tracker.live_counts()
    online = tracker.online_users()
    events = tracker.recent_events(limit=15)
    lines = [
        "🔴 <b>LIVE — INTERAKSI PEMBELI REALTIME</b>\n",
        "━━━━━━━━━━━━━━━━━━━━\n",
        f"🟢 Online (5m): <b>{live['online_now']}</b> • Aktif 15m: <b>{live['active_15m']}</b> • "
        f"⚡ {live['events_last_minute']} aksi/menit\n",
        "━━━━━━━━━━━━━━━━━━━━\n",
    ]
    if online:
        lines.append("👥 <b>Sedang Online</b>\n")
        for p in online[:8]:
            tgt = f" → {html.escape(str(p['last_target'])[:24])}" if p.get("last_target") else ""
            lines.append(f"• {_who(p['username'], p['first_name'], p['user_id'])} — "
                         f"{html.escape(p['last_label'])}{tgt} <i>({_ago(p['ago'])})</i>\n")
        lines.append("\n")
    lines.append("📜 <b>Aktivitas Terbaru</b>\n")
    if not events:
        lines.append("<i>Menunggu interaksi pembeli...</i>\n")
    for e in events:
        tgt = f" → <i>{html.escape(str(e['target_label'])[:28])}</i>" if e["target_label"] else ""
        lines.append(f"<code>{e['time']}</code> {_who(e['username'], e['first_name'], e['user_id'])} "
                     f"{html.escape(e['label'])}{tgt}\n")
    lines.append(f"\n🕒 <i>Server {live['server_time']} WIB</i>")
    return "".join(lines)


def _live_keyboard(running: bool) -> InlineKeyboardMarkup:
    toggle = (InlineKeyboardButton(text="⏹️ Stop Auto-Live", callback_data="ia:livestop") if running
              else InlineKeyboardButton(text="▶️ Auto-Live 3 Menit", callback_data="ia:livego"))
    return InlineKeyboardMarkup(inline_keyboard=[
        [toggle, InlineKeyboardButton(text="🔄 Refresh", callback_data="ia:live")],
        [InlineKeyboardButton(text="📊 Ringkasan", callback_data="ia:sum:today"),
         InlineKeyboardButton(text="🏠 Menu Admin", callback_data="adm:menu")],
    ])


async def _safe_edit(message, text: str, kb: InlineKeyboardMarkup):
    try:
        await message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML,
                                disable_web_page_preview=True)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            logger.debug(f"Interaction screen edit failed: {e}")


# ── Handlers ────────────────────────────────────────────────

VIEW_RENDERERS = {
    "sum": render_summary, "feat": render_features, "fun": render_funnel,
    "hour": render_hours, "prod": render_products, "usr": render_users,
}


@router.message(Command("interaksi", "interactions", "analitik"))
async def cmd_interactions(message: Message):
    if not _is_admin(message.from_user.id):
        return
    data = await tracker.get_summary("today")
    await message.answer(render_summary(data), reply_markup=_nav_keyboard("sum", "today"),
                         parse_mode=ParseMode.HTML)


@router.callback_query(F.data.regexp(r"^ia:(sum|feat|fun|hour|prod|usr):\w+$"))
async def cb_view(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    _, view, rng = callback.data.split(":")
    rng = rng if rng in RANGE_PRESETS else "24h"
    data = await tracker.get_summary(rng)
    extra = None
    if view == "usr" and data["top_users"]:
        users = data["top_users"][:8]
        extra = [[
            InlineKeyboardButton(text=f"🧭 {(u['username'] or u['first_name'] or str(u['user_id']))[:14]}",
                                 callback_data=f"ia:u:{u['user_id']}:{rng}")
            for u in users[i:i + 2]
        ] for i in range(0, len(users), 2)]
    await _safe_edit(callback.message, VIEW_RENDERERS[view](data), _nav_keyboard(view, rng, extra))


@router.callback_query(F.data.startswith("ia:u:"))
async def cb_user_journey(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    parts = callback.data.split(":")
    try:
        uid = int(parts[2])
    except (IndexError, ValueError):
        return
    rng = parts[3] if len(parts) > 3 else "24h"
    j = await tracker.get_user_journey(uid)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Refresh Jejak", callback_data=f"ia:u:{uid}:{rng}")],
        [InlineKeyboardButton(text="👥 Kembali ke Pembeli", callback_data=f"ia:usr:{rng}"),
         InlineKeyboardButton(text="🏠 Menu Admin", callback_data="adm:menu")],
    ])
    await _safe_edit(callback.message, render_journey(j), kb)


@router.callback_query(F.data.startswith("ia:adm:"))
async def cb_toggle_admin(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    rng = callback.data.split(":")[2]
    await tracker.set_exclude_admin(not tracker.exclude_admin)
    try:
        await callback.answer("Aksi admin disembunyikan" if tracker.exclude_admin else "Aksi admin ditampilkan")
    except Exception:
        pass
    data = await tracker.get_summary(rng)
    await _safe_edit(callback.message, render_summary(data), _nav_keyboard("sum", rng))


@router.callback_query(F.data == "ia:live")
async def cb_live(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    running = callback.message.chat.id in _live_tasks and not _live_tasks[callback.message.chat.id].done()
    await _safe_edit(callback.message, render_live(), _live_keyboard(running))


@router.callback_query(F.data == "ia:livego")
async def cb_live_go(callback: CallbackQuery, bot: Bot):
    if not _is_admin(callback.from_user.id):
        return
    chat_id = callback.message.chat.id
    old = _live_tasks.pop(chat_id, None)
    if old and not old.done():
        old.cancel()

    message = callback.message

    async def _loop():
        try:
            for _ in range(LIVE_TICKS):
                await _safe_edit(message, render_live(), _live_keyboard(True))
                await asyncio.sleep(LIVE_TICK_SECONDS)
        except asyncio.CancelledError:
            pass
        finally:
            _live_tasks.pop(chat_id, None)
            await _safe_edit(message, render_live() + "\n⏸️ <i>Auto-live berhenti.</i>", _live_keyboard(False))

    _live_tasks[chat_id] = asyncio.create_task(_loop())


@router.callback_query(F.data == "ia:livestop")
async def cb_live_stop(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    task = _live_tasks.pop(callback.message.chat.id, None)
    if task and not task.done():
        task.cancel()
    else:
        await _safe_edit(callback.message, render_live(), _live_keyboard(False))
