"""
Stock Notification Batcher & Interactive Aggregator.
Consolidates all stock changes across multi-suppliers into 10/15-minute batch intervals.
Provides interactive 5-item pagination controls (Prev/Next) for Admin Bot,
and formats clean, supplier-free per-product broadcasts for the Store Bot.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple, Any
import html
import math
import asyncio
import logging
from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from config.settings import get_wib_now, ADMIN_USER_ID
from core.database import Database

logger = logging.getLogger("dropship.stock_batcher")


@dataclass
class AggregatedStockItem:
    product_id: int
    name: str
    emoji: str
    duration: str
    category: str
    supplier_id: str
    supplier_name: str
    initial_stock: int
    current_stock: int
    diff: int
    our_price: float
    last_updated: str


class StockBatchManager:
    """
    Manages stock change batching over 10-15 minute windows.
    Aggregates net stock changes, eliminates spam, and delivers a single
    paginated notification (5 items/page) to the Admin Bot.
    """

    def __init__(
        self,
        bot: Optional[Bot] = None,
        store_bot: Optional[Bot] = None,
        db: Optional[Database] = None,
        interval_seconds: int = 900,  # 15 minutes (900 seconds)
    ):
        self.bot = bot
        self.store_bot = store_bot
        self.db = db
        self.interval_seconds = interval_seconds
        self.window_start_time = get_wib_now()
        self.pending_items: Dict[int, AggregatedStockItem] = {}
        self.recent_batches: Dict[str, dict] = {}  # batch_id -> batch dict
        self._loop_task: Optional[asyncio.Task] = None
        self._debounce_task: Optional[asyncio.Task] = None
        self._is_running = False

    def set_interval(self, new_interval_seconds: int):
        """Update interval dynamically in seconds and restart loop."""
        self.interval_seconds = max(60, new_interval_seconds)
        logger.info(f"StockBatchManager interval updated to {self.interval_seconds}s ({self.interval_seconds // 60}m)")
        if self._is_running:
            self.stop()
            self.start()

    def start(self):
        if not self._is_running:
            self._is_running = True
            self.window_start_time = get_wib_now()
            self._loop_task = asyncio.create_task(self._batch_loop())
            logger.info(f"StockBatchManager started: interval={self.interval_seconds}s ({self.interval_seconds // 60}m)")

    def stop(self):
        self._is_running = False
        if self._loop_task:
            self._loop_task.cancel()
        if self._debounce_task:
            self._debounce_task.cancel()

    def add_changes(self, all_changes: List[dict]):
        """
        Record and accumulate stock changes detected during sync.
        Tracks initial_stock and current_stock across the batch window.
        """
        if not all_changes:
            return

        now_str = get_wib_now().strftime("%H:%M:%S")

        for ch in all_changes:
            prod = ch.get("product")
            if not prod:
                continue

            prod_id = prod.id
            sup_id = ch.get("supplier_id") or prod.supplier_id or "supplier"
            if "digitalcore" in sup_id.lower():
                sup_name = "DigitalCore"
            elif "prime" in sup_id.lower():
                sup_name = "Prime Digital"
            elif "blaze" in sup_id.lower():
                sup_name = "Blaze OTT"
            elif "nexvora" in sup_id.lower():
                sup_name = "Nexvora Digital"
            elif "nanolaroma" in sup_id.lower():
                sup_name = "Nanolaroma Store"
            else:
                sup_name = sup_id.title()

            old_qty = int(ch.get("old_stock", 0))
            new_qty = int(ch.get("new_stock", 0))

            if prod_id in self.pending_items:
                existing = self.pending_items[prod_id]
                existing.current_stock = new_qty
                existing.diff = existing.current_stock - existing.initial_stock
                existing.last_updated = now_str
            else:
                diff = new_qty - old_qty
                self.pending_items[prod_id] = AggregatedStockItem(
                    product_id=prod_id,
                    name=prod.name,
                    emoji=prod.emoji or "📦",
                    duration=prod.duration or "",
                    category=prod.category or "",
                    supplier_id=sup_id,
                    supplier_name=sup_name,
                    initial_stock=old_qty,
                    current_stock=new_qty,
                    diff=diff,
                    our_price=float(prod.our_price or 0.0),
                    last_updated=now_str,
                )

        active_count = sum(1 for it in self.pending_items.values() if it.diff != 0)
        logger.info(
            f"StockBatchManager: buffer updated, {active_count} changed item(s) buffered (interval={self.interval_seconds}s)."
        )

        # For short default intervals (<=5m), dispatch promptly once 5 items accumulate.
        # For longer scheduled windows (e.g. 15m, 30m, 1h), wait for _batch_loop so all window updates are sorted together.
        if self.interval_seconds <= 300 and active_count >= 5:
            try:
                if self._debounce_task and not self._debounce_task.done():
                    self._debounce_task.cancel()
                self._debounce_task = asyncio.create_task(self._debounced_dispatch(delay=5.0))
            except Exception as deb_err:
                logger.debug(f"Could not schedule debounced dispatch: {deb_err}")

    async def _debounced_dispatch(self, delay: float = 15.0):
        try:
            await asyncio.sleep(delay)
            if self.pending_items:
                logger.info("StockBatchManager: executing debounced dispatch following multi-supplier sync...")
                await self.dispatch_batch()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Error in debounced dispatch: {e}")

    async def _batch_loop(self):
        """Periodic background task that fires every interval_seconds."""
        while self._is_running:
            try:
                await asyncio.sleep(self.interval_seconds)
                await self.dispatch_batch(scheduled=True)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in StockBatchManager loop: {e}", exc_info=True)

    async def dispatch_batch(self, force: bool = False, scheduled: bool = False) -> Optional[str]:
        """
        Compile accumulated stock-changed items, order them strictly by Bot Store
        catalog position (Page 1 first), exclude unchanged/disabled products,
        and send up to 5 items to Channel Information.
        """
        end_time = get_wib_now()
        start_time = self.window_start_time

        # Filter ONLY items whose stock actually changed
        active_items = [item for item in self.pending_items.values() if item.diff != 0]

        if not active_items:
            self.window_start_time = end_time
            self.pending_items.clear()
            return None

        # Hold only during non-scheduled/non-forced sub-5m debounces
        if not force and not scheduled and len(active_items) < 5:
            logger.info(
                f"StockBatchManager: holding {len(active_items)} changed item(s) in buffer until threshold (5) or timer."
            )
            return None

        # Sort strictly by Bot Store catalog order (Page 1 Slot #1 upward) and exclude disabled products
        if self.db:
            try:
                enabled_prods = await self.db.get_all_products(enabled_only=True)
                catalog_rank = {p.id: idx for idx, p in enumerate(enabled_prods)}
                prod_map = {p.id: p for p in enabled_prods}
                filtered_items: List[AggregatedStockItem] = []
                for item in active_items:
                    if item.product_id not in catalog_rank:
                        continue
                    p_live = prod_map[item.product_id]
                    item.name = p_live.name
                    item.emoji = p_live.emoji or "📦"
                    item.duration = p_live.duration or ""
                    item.our_price = float(p_live.our_price or item.our_price or 0.0)
                    filtered_items.append(item)
                filtered_items.sort(key=lambda x: catalog_rank[x.product_id])
                active_items = filtered_items
            except Exception as rank_err:
                logger.warning(f"StockBatchManager: could not load Bot Store catalog order: {rank_err}")

        if not active_items:
            self.window_start_time = end_time
            self.pending_items.clear()
            return None

        per_page = 5
        if self.db:
            try:
                pp_val = await self.db.get_setting("channel_stock_per_page", "5")
                per_page = 10 if pp_val == "10" else 5
            except Exception:
                per_page = 5

        # Keep ALL sorted updated items in batch_data so channel pagination (◀️ / ▶️) can browse every page
        batch_items = active_items

        interval_min = max(1, self.interval_seconds // 60)
        elapsed_sec = (end_time - start_time).total_seconds()
        if elapsed_sec < (self.interval_seconds * 0.7):
            effective_start = end_time - timedelta(seconds=self.interval_seconds)
            start_time_str = effective_start.strftime("%H:%M:%S")
        else:
            start_time_str = start_time.strftime("%H:%M:%S")

        end_time_str = end_time.strftime("%H:%M:%S WIB")

        batch_id = f"sb_{int(end_time.timestamp())}"
        batch_data = {
            "batch_id": batch_id,
            "start_time": start_time_str,
            "end_time": end_time_str,
            "interval_minutes": interval_min,
            "per_page": per_page,
            "items": [asdict(item) for item in batch_items],
            "total_items": len(batch_items),
            "total_plus": sum(item.diff for item in batch_items if item.diff > 0),
            "total_minus": sum(item.diff for item in batch_items if item.diff < 0),
        }

        # Cache in memory
        self.recent_batches[batch_id] = batch_data
        if len(self.recent_batches) > 50:
            oldest_key = next(iter(self.recent_batches))
            del self.recent_batches[oldest_key]

        # Persist to database so Quick-Order 1-5 & pagination work even after restarts
        if self.db:
            try:
                import json
                await self.db.set_setting(f"stk_batch_{batch_id}", json.dumps(batch_data))
            except Exception as e:
                logger.debug(f"Could not persist batch to db: {e}")

        # Clear window buffer so next interval only reports fresh updates in that window
        self.pending_items.clear()
        self.window_start_time = end_time

        # 1. Dispatch Page 1 to admin bot (bot utama)
        # Note: Disabled by default per user request: "matikan notif update stok di bot utama kita, cukup di bot store aja"
        send_to_bot_utama = False
        if self.db:
            try:
                setting_val = await self.db.get_setting("stock_notify_bot_utama", "0")
                send_to_bot_utama = (setting_val == "1")
            except Exception:
                send_to_bot_utama = False

        if send_to_bot_utama and self.bot and ADMIN_USER_ID:
            text, kb = self.format_page(batch_data, page=1)
            try:
                await self.bot.send_message(
                    ADMIN_USER_ID,
                    text,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML
                )
                logger.info(f"Dispatched stock batch notification #{batch_id} to admin in Bot Utama ({len(active_items)} items).")
            except Exception as e:
                logger.error(f"Failed to send stock batch message to admin in Bot Utama: {e}")

        # 2. Dispatch Store Version to Channel Stok & Promo Informasi (and optionally Store Bot if enabled)
        usd_rate = 18082.0
        if self.db:
            try:
                from core.currency import get_usd_to_idr_rate
                usd_rate = await get_usd_to_idr_rate(self.db)
            except Exception:
                pass

        store_text, store_kb = self.format_store_page(batch_data, page=1, usd_rate=usd_rate)

        # 2a. Store Bot DM notifications are disabled by default (routed to Channel instead)
        send_to_bot_store = False
        if self.db:
            try:
                store_notif_val = await self.db.get_setting("stock_notify_bot_store", "0")
                send_to_bot_store = (store_notif_val == "1")
            except Exception:
                send_to_bot_store = False

        if send_to_bot_store and self.store_bot and ADMIN_USER_ID:
            try:
                await self.store_bot.send_message(
                    ADMIN_USER_ID,
                    store_text,
                    reply_markup=store_kb,
                    parse_mode=ParseMode.HTML
                )
                logger.info(f"Dispatched store stock update notification #{batch_id} to admin in Store Bot.")
            except Exception as e:
                logger.warning(f"Failed to send store stock batch to admin in Store Bot: {e}")

        # 2b. Send to Store Channel (Channel Stok & Promo Informasi) with Quick Order 1-5 CTA
        if self.db and (self.bot or self.store_bot):
            try:
                from core.channel_gate import (
                    get_channel_gate_config,
                    get_promo_cta_flags,
                    resolve_store_bot_username,
                    build_stock_batch_channel_keyboard,
                    append_broadcast_history,
                )
                gate_cfg = await get_channel_gate_config(self.db)
                if gate_cfg.get("is_configured"):
                    store_uname = await resolve_store_bot_username(
                        self.db, order_bot=self.store_bot, stock_bot=self.bot
                    )
                    promo_flags = await get_promo_cta_flags(self.db)
                    ch_kb = build_stock_batch_channel_keyboard(
                        batch_id=batch_id,
                        items=batch_data.get("items", []),
                        store_bot_username=store_uname,
                        canva_enabled=promo_flags.get("canva_enabled", True),
                        expanded=True,
                        page=1,
                        per_page=per_page,
                    )
                    target_ch = gate_cfg["channel_target"]
                    pref = gate_cfg.get("preferred_bot", "stock_bot")
                    sender = (self.bot if pref == "stock_bot" else self.store_bot) or self.bot or self.store_bot
                    sent = await sender.send_message(
                        target_ch,
                        store_text,
                        reply_markup=ch_kb,
                        parse_mode=ParseMode.HTML,
                        disable_web_page_preview=True,
                    )
                    if sent:
                        await append_broadcast_history(
                            self.db,
                            channel=str(target_ch),
                            bot_used="Bot Utama Admin" if sender == self.bot else "Bot Store",
                            snippet=store_text,
                            cta_mode="quick_order_5",
                        )
                        logger.info(f"Dispatched 5-item stock update #{batch_id} to channel {target_ch}.")
            except Exception as e:
                logger.debug(f"Could not dispatch store batch to channel: {e}")

        return batch_id

    async def get_batch(self, batch_id: str) -> Optional[dict]:
        """Retrieve batch from memory cache or database."""
        if batch_id in self.recent_batches:
            return self.recent_batches[batch_id]

        if self.db:
            try:
                import json
                raw = await self.db.get_setting(f"stk_batch_{batch_id}")
                if raw:
                    batch_data = json.loads(raw)
                    self.recent_batches[batch_id] = batch_data
                    return batch_data
            except Exception as e:
                logger.debug(f"Could not load batch from db: {e}")

        return None

    def format_page(self, batch_data: dict, page: int = 1, per_page: int = 5) -> Tuple[str, InlineKeyboardMarkup]:
        items = batch_data.get("items", [])
        total_items = len(items)
        total_pages = max(1, math.ceil(total_items / per_page))
        page = max(1, min(page, total_pages))

        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        page_items = items[start_idx:end_idx]

        start_time_str = batch_data.get("start_time", "-")
        end_time_str = batch_data.get("end_time", "-")
        interval_min = batch_data.get("interval_minutes") or max(1, self.interval_seconds // 60)
        total_plus = batch_data.get("total_plus", 0)
        total_minus = batch_data.get("total_minus", 0)

        lines = [
            f"📊 <b>REKAP UPDATE STOK SUPPLIER (SYNC OTOMATIS TIAP {interval_min} MENIT)</b>",
            f"━━━━━━━━━━━━━━━━━━━━",
            f"🔄 <b>Sinkronisasi:</b> <code>Tersync Tiap {interval_min} Menit</code>",
            f"📦 <b>Total Produk Berubah:</b> <b>{total_items} Produk</b>",
            f"📈 <b>Restock:</b> <b>+{total_plus} item</b> | 📉 <b>Pengurangan:</b> <b>{total_minus} item</b>",
            f"━━━━━━━━━━━━━━━━━━━━",
            "",
        ]

        number_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]

        for i, it in enumerate(page_items):
            num = number_emojis[i] if i < len(number_emojis) else f"#{start_idx + i + 1}"
            emoji = it.get("emoji") or "📦"
            p_name = html.escape(str(it.get("name", "Unknown")))
            dur = f" • {html.escape(it.get('duration'))}" if it.get("duration") else ""
            sup_name = html.escape(str(it.get("supplier_name", "Supplier")))

            old_stk = it.get("initial_stock", 0)
            new_stk = it.get("current_stock", 0)
            diff = it.get("diff", 0)

            if diff > 0:
                icon_st = "🟢"
                diff_label = f"+{diff} (Restock)"
            elif new_stk == 0:
                icon_st = "🔴"
                diff_label = f"{diff} ⚠️ <i>HABIS</i>"
            else:
                icon_st = "🔴"
                diff_label = f"{diff}"

            lines.append(
                f"{num} {emoji} <b>{p_name}{dur}</b>\n"
                f"   🏢 Supplier: <code>{sup_name}</code>\n"
                f"   🔄 Stok: {old_stk} → <b>{new_stk}</b> ({diff_label}) {icon_st}\n"
            )

        lines.append(f"━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"📄 <b>Halaman {page} dari {total_pages}</b> <i>(Menampilkan 5 per halaman)</i>")

        # Build Pagination Keyboard
        buttons = []
        batch_id = batch_data.get("batch_id", "")

        if total_pages > 1:
            nav_row = []
            if page > 1:
                nav_row.append(InlineKeyboardButton(text="⬅️ Sebelumnya", callback_data=f"stk_pg:{batch_id}:{page - 1}"))
            else:
                nav_row.append(InlineKeyboardButton(text="⏹️ Awal", callback_data="stk_pg:noop"))

            nav_row.append(InlineKeyboardButton(text=f"📌 {page}/{total_pages}", callback_data="stk_pg:noop"))

            if page < total_pages:
                nav_row.append(InlineKeyboardButton(text="Selanjutnya ➡️", callback_data=f"stk_pg:{batch_id}:{page + 1}"))
            else:
                nav_row.append(InlineKeyboardButton(text="⏹️ Akhir", callback_data="stk_pg:noop"))

            buttons.append(nav_row)

        buttons.append([
            InlineKeyboardButton(text="🌐 Buka Dashboard Web", url="https://heyalk-bot.101.32.245.240.nip.io/"),
            InlineKeyboardButton(text="🔄 Sinkron Manual", callback_data="adm_cmd:sync")
        ])

        return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)

    def format_store_page(self, batch_data: dict, page: int = 1, per_page: Optional[int] = None, usd_rate: float = 18082.0) -> Tuple[str, InlineKeyboardMarkup]:
        """
        Clean, minimal-icon HTML stock update (5 or 10 products per page) for Channel Stok & Promo Informasi.
        Truncates long product names cleanly and displays crisp aligned Stok & Harga.
        """
        all_items = batch_data.get("items", [])
        per_page = 10 if int(per_page or batch_data.get("per_page") or 5) >= 10 else 5
        total_pages = max(1, math.ceil(len(all_items) / per_page)) if all_items else 1
        page = max(1, min(int(page or 1), total_pages))
        start_idx = (page - 1) * per_page
        items = all_items[start_idx:start_idx + per_page]
        end_time_str = batch_data.get("end_time", "-")

        hdr_suffix = f" (Hal {page}/{total_pages})" if total_pages > 1 else ""
        lines = [
            f"📦 <b>UPDATE STOK HEYALK STORE{hdr_suffix}</b>",
            "",
        ]

        item_blocks = []
        for idx, it in enumerate(items, start=1):
            raw_name = " ".join(str(it.get("name", "Unknown")).split())
            if len(raw_name) > 28:
                raw_name = raw_name[:27].rstrip() + "…"
            p_name = html.escape(raw_name)

            our_p = float(it.get("our_price", 0.0))
            price_idr = int(math.ceil(our_p * usd_rate / 1000.0) * 1000) if our_p > 0 else 0
            idr_str = f"Rp {price_idr:,}".replace(",", ".")

            old_stk = int(it.get("initial_stock", 0))
            new_stk = int(it.get("current_stock", 0))
            diff = int(it.get("diff", 0))

            old_fmt = f"{old_stk:,}".replace(",", ".")
            new_fmt = f"{new_stk:,}".replace(",", ".")

            if diff > 0:
                diff_label = f"+{diff}"
            elif new_stk == 0:
                diff_label = "Habis"
            elif diff < 0:
                diff_label = f"{diff}"
            else:
                diff_label = "Ready"

            item_blocks.append(
                f"<b>{idx}. {p_name}</b>\n"
                f"Stok: {old_fmt} → <b>{new_fmt}</b> <i>({diff_label})</i>  •  Harga: <b>{idr_str}</b>"
            )

        if item_blocks:
            lines.append("<blockquote>" + "\n\n".join(item_blocks) + "</blockquote>")
        else:
            lines.append("<i>Belum ada perubahan stok terbaru.</i>")

        lines.append("")
        lines.append(f"👇 <i>Klik angka 1–{len(items) or per_page} di bawah untuk order cepat • {html.escape(end_time_str)}</i>")

        buttons = [[
            InlineKeyboardButton(text="🛍️ Buka Katalog", callback_data="menu:browse"),
            InlineKeyboardButton(text="📦 Pesanan Saya", callback_data="menu:orders"),
        ]]

        return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


# Global singleton manager
stock_batch_manager = StockBatchManager()
