"""
Multi-Supplier Catalog Synchronizer & Auto-Sync Engine
Synchronizes DigitalCore, Prime Digital & Blaze OTT Shop, detects stock changes,
executes smart multi-supplier failover routing, and broadcasts restocks.
"""
import asyncio
import logging
from datetime import datetime
from typing import Optional, Callable

from core.database import Database
from core.digitalcore_client import DigitalCoreClient
from core.prime_client import PrimeDigitalClient
from core.blaze_client import BlazeClient
from core.nexvora_client import NexvoraClient
from core.nanolaroma_client import NanolaromaClient
from core.smart_router import run_smart_routing_optimization
from bots.common.formatters import format_restock_broadcast_message
from config.settings import get_wib_now

logger = logging.getLogger("dropship.sync")

# Global tracking of last sync
LAST_SYNC_TIME: Optional[datetime] = None
LAST_SYNC_STRING: str = "Belum sinkron"
LAST_SYNC_STATS: dict = {"total": 0, "dc": 0, "prime": 0, "blaze": 0, "nexvora": 0, "nanolaroma": 0}


def get_last_sync_time_str() -> str:
    global LAST_SYNC_STRING
    return LAST_SYNC_STRING


async def get_or_load_last_sync_str(db: Optional[Database] = None) -> str:
    global LAST_SYNC_STRING
    if LAST_SYNC_STRING and LAST_SYNC_STRING != "Belum sinkron":
        return LAST_SYNC_STRING
    if db:
        try:
            val = await db.get_setting("last_sync_time", "")
            if val:
                LAST_SYNC_STRING = val
                return LAST_SYNC_STRING
        except Exception:
            pass
    return LAST_SYNC_STRING


def _score_product_for_page1(prod) -> int:
    """
    Analyze product category, AI plan keywords, and live stock to determine
    whether it belongs on Page 1 of the catalog.
    """
    if not prod or not getattr(prod, "enabled", True):
        return -200
    stock = int(getattr(prod, "stock", 0) or 0)
    if stock <= 0:
        return -100
    n = (getattr(prod, "name", "") or "").lower()
    c = (getattr(prod, "category", "") or "").lower()
    if "test" in n or "demo" in n:
        return -50

    # Tier 1: AI Plans & Flagship AI Tools (Gemini, ChatGPT/GPT, Claude, Lovable, Cursor, etc.)
    ai_keywords = (
        "gemini", "chatgpt", "chat gpt", "gpt plus", "gpt pro", "openai",
        "claude", "lovable", "cursor", "perplexity", "midjourney",
        "copilot", "deepseek", "kimi", "elevenlabs", "grok", "sora", "runway",
    )
    if any(kw in n for kw in ai_keywords) or c == "ai tools":
        return 100

    # Tier 2: High-Demand Streaming & Design
    popular_keywords = ("canva", "capcut", "spotify", "netflix", "youtube", "adobe", "notion", "duolingo")
    if any(kw in n for kw in popular_keywords) or c in ("streaming", "design"):
        return 60

    return 20


async def analyze_and_promote_new_products(db: Database, new_products: list[dict]) -> list[int]:
    """
    Analyze newly arrived products: if high-demand (especially AI plans like Gemini/ChatGPT/Claude)
    and in stock, automatically promote them to Page 1 (slots 1..10), displacing out-of-stock
    or low-demand products from Page 1. Returns list of promoted product IDs.
    """
    if not new_products:
        return []
    import json

    all_prods = await db.get_all_products(enabled_only=True)
    if not all_prods:
        return []

    prod_by_id = {p.id: p for p in all_prods}
    candidates = []
    for item in new_products:
        pid = item.get("id")
        p = prod_by_id.get(pid)
        if not p:
            continue
        score = _score_product_for_page1(p)
        if score >= 60:  # In-stock AI Plan (100) or popular flagship (60)
            candidates.append((score, p))

    if not candidates:
        return []

    candidates.sort(key=lambda x: (-x[0], x[1].our_price))
    promoted_ids = [p.id for _, p in candidates]

    # Preserve Pages 1-2 (slots 1..20) untouched! Place newly arrived high-demand products on Page 3 (slots 21+)
    try:
        raw_pins = await db.get_setting("catalog_custom_pins", "[]")
        current_pins = [int(x) for x in (json.loads(raw_pins) if raw_pins else [])]
    except Exception:
        current_pins = []

    top_fixed_ids = [p.id for p in all_prods[:20]]
    page3_candidates = [pid for pid in promoted_ids if pid not in top_fixed_ids]
    tail_pins = [
        pid for pid in current_pins
        if pid not in top_fixed_ids and pid not in page3_candidates
    ]
    # Keep any enabled products not yet in current_pins
    seen = set(top_fixed_ids) | set(page3_candidates) | set(tail_pins)
    for p in all_prods:
        if p.id not in seen:
            tail_pins.append(p.id)
            seen.add(p.id)
    updated_pins = top_fixed_ids + page3_candidates + tail_pins

    await db.set_setting("catalog_custom_pins", json.dumps(updated_pins))
    db.clear_products_cache()
    logger.info(
        f"New Product Analyzer: preserved Pages 1-2 (20 slots) and placed {len(page3_candidates)} "
        f"high-demand/AI product(s) ({page3_candidates}) onto Page 3."
    )
    return promoted_ids


async def perform_multi_supplier_sync(
    db: Database,
    dc_client: Optional[DigitalCoreClient] = None,
    prime_client: Optional[PrimeDigitalClient] = None,
    blaze_client: Optional[BlazeClient] = None,
    nexvora_client: Optional[NexvoraClient] = None,
    nanolaroma_client: Optional[NanolaromaClient] = None,
    on_restock: Optional[Callable] = None,
    on_stock_change: Optional[Callable] = None,
    on_new_products: Optional[Callable] = None,
) -> dict:
    """
    Executes full synchronization for all configured wholesale suppliers.
    Detects all stock changes (both restocks diff > 0 and stockouts diff < 0)
    and notifies callbacks.
    """
    global LAST_SYNC_TIME, LAST_SYNC_STRING, LAST_SYNC_STATS

    logger.info("Starting multi-supplier sync (DigitalCore, Prime Digital, Blaze OTT, Nexvora & Nanolaroma)...")

    # 1. Snapshot stock & active states before sync
    old_states = await db.get_all_product_states()

    dc_count = 0
    prime_count = 0
    blaze_count = 0
    nexvora_count = 0
    nanolaroma_count = 0
    dc_bal = 0.0
    prime_bal = 0.0
    blaze_bal = 0.0
    nexvora_bal = 0.0
    nanolaroma_bal = 0.0

    # 2. Sync DigitalCore
    if dc_client:
        try:
            dc_count = await dc_client.sync_to_database(db)
            me = await dc_client.get_me()
            if me.get("success"):
                dc_bal = float(me.get("balance", 0.0))
        except Exception as e:
            logger.warning(f"Error during DigitalCore sync: {e}")

    # 3. Sync Prime Digital
    if prime_client:
        try:
            prime_count = await prime_client.sync_to_database(db)
            b = await prime_client.get_balance()
            if b.get("success"):
                prime_bal = float(b.get("balance", 0.0))
        except Exception as e:
            logger.warning(f"Error during Prime Digital sync: {e}")

    # 4. Sync Blaze OTT Shop
    if blaze_client:
        try:
            blaze_count = await blaze_client.sync_to_database(db)
            bb = await blaze_client.get_balance()
            if bb.get("success"):
                blaze_bal = float(bb.get("balance", 0.0))
        except Exception as e:
            logger.warning(f"Error during Blaze OTT sync: {e}")

    # 4b. Sync Nexvora Digital Shop
    if nexvora_client:
        try:
            nexvora_count = await nexvora_client.sync_to_database(db)
            nb = await nexvora_client.get_balance()
            if nb.get("success"):
                nexvora_bal = float(nb.get("balance", 0.0))
        except Exception as e:
            logger.warning(f"Error during Nexvora sync: {e}")

    # 4c. Sync Nanolaroma Store
    if nanolaroma_client:
        try:
            nanolaroma_count = await nanolaroma_client.sync_to_database(db)
            nlb = await nanolaroma_client.get_balance(db=db)
            if nlb.get("success"):
                nanolaroma_bal = float(nlb.get("balance", 0.0))
        except Exception as e:
            logger.warning(f"Error during Nanolaroma sync: {e}")

    # 5. Execute Smart Routing & Auto-Failover
    try:
        routing_res = await run_smart_routing_optimization(db)
        if routing_res.get("actions_taken", 0) > 0:
            logger.info(f"Smart router executed {routing_res['actions_taken']} failover / price adjustments.")
    except Exception as re_err:
        logger.warning(f"Smart router optimization error during sync: {re_err}")

    # 6. Snapshot stock & enabled states after sync/routing -> calculate customer-visible diffs
    # Only enabled (active catalog) products trigger Store Bot restock/change alerts so Store Bot notifications
    # always match what is actually available for purchase in the catalog!
    new_states = await db.get_all_product_states()
    all_changes = []
    restocked_items = []
    new_products = []

    for key, (new_qty, new_enabled) in new_states.items():
        is_new_key = key not in old_states
        old_qty, old_enabled = old_states.get(key, (0, False))
        newly_activated = (not old_enabled) and new_enabled and new_qty > 0 and not is_new_key
        effective_old = 0 if newly_activated else old_qty
        diff = new_qty - effective_old

        if not new_enabled:
            # Skip standby duplicates / disabled products in Store Bot restock updates
            continue

        if diff != 0 or is_new_key or newly_activated:
            parts = key.split(":", 1)
            if len(parts) == 2:
                sup_id, sup_prod_id = parts
                prod = await db.get_product_by_supplier_item(sup_id, sup_prod_id)
                if prod and prod.enabled:
                    if is_new_key:
                        new_products.append({
                            "id": prod.id,
                            "name": prod.display_name(),
                            "supplier_id": sup_id,
                            "stock": new_qty,
                        })
                    if diff != 0 or newly_activated:
                        change_item = {
                            "product": prod,
                            "supplier_id": sup_id,
                            "name": prod.name,
                            "emoji": prod.emoji or "📦",
                            "old_stock": effective_old,
                            "new_stock": new_qty,
                            "diff": diff,
                            "is_new": is_new_key or newly_activated,
                        }
                        all_changes.append(change_item)
                        if diff > 0 and effective_old >= 0:
                            restocked_items.append(change_item)

    # Update global stats
    now = get_wib_now()
    LAST_SYNC_TIME = now
    LAST_SYNC_STRING = now.strftime("%H:%M:%S WIB")
    total_count = dc_count + prime_count + blaze_count + nexvora_count + nanolaroma_count
    LAST_SYNC_STATS = {
        "total": total_count,
        "dc": dc_count,
        "prime": prime_count,
        "blaze": blaze_count,
        "nexvora": nexvora_count,
        "nanolaroma": nanolaroma_count,
        "dc_bal": dc_bal,
        "prime_bal": prime_bal,
        "blaze_bal": blaze_bal,
        "nexvora_bal": nexvora_bal,
        "nanolaroma_bal": nanolaroma_bal,
        "restocked": len(restocked_items),
        "changes": len(all_changes),
        "new_products_count": len(new_products),
        "new_products": new_products,
        "timestamp": LAST_SYNC_STRING,
    }

    # Persist last sync time to database
    try:
        await db.set_setting("last_sync_time", LAST_SYNC_STRING)
    except Exception as set_err:
        logger.debug(f"Could not persist last_sync_time to database: {set_err}")

    # Invalidate products cache so bots and web API immediately see new stock
    try:
        db.clear_products_cache()
    except Exception:
        pass

    logger.info(
        f"Multi-supplier sync complete: {total_count} products (DC: {dc_count}, Prime: {prime_count}, Blaze: {blaze_count}, Nexvora: {nexvora_count}, Nanolaroma: {nanolaroma_count}), "
        f"{len(all_changes)} stock changes detected ({len(restocked_items)} restocked)."
    )

    # 5. Note: Selling prices are preserved! Background sync updates stock and suppliers,
    # but does NOT overwrite merchant selling prices that were set in bot or dashboard.

    # 6. Trigger all stock changes callback (e.g. admin notification in stock bot)
    if all_changes and on_stock_change:
        try:
            await on_stock_change(all_changes)
        except Exception as e:
            logger.error(f"Error calling on_stock_change callback: {e}")

    # 7. Trigger restock broadcast callback (e.g. channel post & subscriber alerts)
    if restocked_items and on_restock:
        try:
            await on_restock(restocked_items)
        except Exception as e:
            logger.error(f"Error calling on_restock callback: {e}")

    # 8. Analyze newly arrived products & auto-promote AI / high-demand products to Page 1
    if new_products:
        try:
            await analyze_and_promote_new_products(db, new_products)
        except Exception as an_err:
            logger.warning(f"Error analyzing/promoting new products to Page 1: {an_err}")

    # 9. Trigger new products callback (e.g. broadcast new product arrivals to Channel)
    if new_products and on_new_products:
        try:
            enriched_new = []
            for np_item in new_products:
                p_obj = await db.get_product(np_item["id"])
                enriched_new.append({**np_item, "product": p_obj})
            await on_new_products(enriched_new)
        except Exception as e:
            logger.error(f"Error calling on_new_products callback: {e}")

    return LAST_SYNC_STATS


GLOBAL_AUTO_SYNC_TIMER: Optional["AutoSyncTimer"] = None


def get_global_auto_sync() -> Optional["AutoSyncTimer"]:
    """Retrieve running global auto-sync timer instance."""
    return GLOBAL_AUTO_SYNC_TIMER


class AutoSyncTimer:
    """Background periodic sync task running every interval_minutes."""

    def __init__(
        self,
        db: Database,
        dc_client: Optional[DigitalCoreClient],
        prime_client: Optional[PrimeDigitalClient],
        blaze_client: Optional[BlazeClient] = None,
        nexvora_client: Optional[NexvoraClient] = None,
        nanolaroma_client: Optional[NanolaromaClient] = None,
        interval_seconds: int = 300,
        on_restock_callback: Optional[Callable] = None,
        on_stock_change_callback: Optional[Callable] = None,
        on_new_products_callback: Optional[Callable] = None,
    ):
        global GLOBAL_AUTO_SYNC_TIMER
        self.db = db
        self.dc_client = dc_client
        self.prime_client = prime_client
        self.blaze_client = blaze_client
        self.nexvora_client = nexvora_client
        self.nanolaroma_client = nanolaroma_client
        self.interval_seconds = interval_seconds
        self.on_restock_callback = on_restock_callback
        self.on_stock_change_callback = on_stock_change_callback
        self.on_new_products_callback = on_new_products_callback
        self.task: Optional[asyncio.Task] = None
        self.is_running = False
        GLOBAL_AUTO_SYNC_TIMER = self

    def set_interval(self, new_interval_seconds: int):
        """Update interval dynamically in seconds and restart the loop."""
        self.interval_seconds = max(60, new_interval_seconds)
        logger.info(f"AutoSyncTimer interval updated to {self.interval_seconds}s ({self.interval_seconds // 60}m)")
        if self.is_running:
            self.stop()
            self.start()

    def start(self):
        if not self.is_running:
            self.is_running = True
            self.task = asyncio.create_task(self._run_loop())
            logger.info(f"AutoSyncTimer started: scheduled every {self.interval_seconds}s ({self.interval_seconds // 60}m)")

    async def _run_loop(self):
        # Initial wait before first background loop (initial sync already ran on startup)
        await asyncio.sleep(self.interval_seconds)
        while self.is_running:
            try:
                await perform_multi_supplier_sync(
                    self.db,
                    self.dc_client,
                    self.prime_client,
                    self.blaze_client,
                    nexvora_client=self.nexvora_client,
                    nanolaroma_client=self.nanolaroma_client,
                    on_restock=self.on_restock_callback,
                    on_stock_change=self.on_stock_change_callback,
                    on_new_products=self.on_new_products_callback,
                )
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in AutoSyncTimer loop: {e}")

            await asyncio.sleep(self.interval_seconds)

    def stop(self):
        self.is_running = False
        if self.task and not self.task.done():
            self.task.cancel()
            logger.info("AutoSyncTimer stopped")
