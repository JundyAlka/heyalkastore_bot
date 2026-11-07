"""
Scheduler — Manages periodic stock scanning jobs using APScheduler.
"""
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from core.database import Database
from core.orchestrator import Orchestrator
from userbot.worker import UserbotWorker
from config.settings import SCAN_INTERVAL

logger = logging.getLogger("dropship.scheduler")


class StockScheduler:
    """Manages periodic stock scanning and reporting jobs."""

    def __init__(self, db: Database, worker: UserbotWorker,
                 orchestrator: Orchestrator,
                 stock_notify_callback=None):
        self.db = db
        self.worker = worker
        self.orchestrator = orchestrator
        self.stock_notify_callback = stock_notify_callback
        self.scheduler = AsyncIOScheduler()

    def start(self):
        """Start the scheduler with configured jobs."""
        # Stock scan job
        self.scheduler.add_job(
            self._scan_job,
            IntervalTrigger(seconds=SCAN_INTERVAL),
            id="stock_scan",
            name="Stock Scanner",
            replace_existing=True,
        )

        # Balance check job (every 30 minutes)
        self.scheduler.add_job(
            self._balance_check_job,
            IntervalTrigger(minutes=30),
            id="balance_check",
            name="Balance Checker",
            replace_existing=True,
        )

        # Daily report job (every 24 hours)
        self.scheduler.add_job(
            self._daily_report_job,
            IntervalTrigger(hours=24),
            id="daily_report",
            name="Daily Report",
            replace_existing=True,
        )

        self.scheduler.start()
        logger.info(
            f"Scheduler started: scan every {SCAN_INTERVAL}s, "
            f"balance check every 30m, daily report every 24h"
        )

    def stop(self):
        """Stop the scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            logger.info("Scheduler stopped")

    async def force_scan(self):
        """Trigger an immediate scan."""
        await self._scan_job()

    async def _scan_job(self):
        """Periodic stock scanning job."""
        logger.info("Running scheduled stock scan...")

        try:
            if not self.worker.is_running:
                logger.warning("Userbot worker not running, skipping scan")
                return

            all_changes = await self.worker.scan_all_suppliers()

            for supplier_id, changes in all_changes.items():
                if changes and self.stock_notify_callback:
                    supplier = await self.db.get_supplier(supplier_id)
                    name = supplier.name if supplier else supplier_id
                    await self.stock_notify_callback(name, changes)

            if not all_changes:
                logger.info("Stock scan complete: no changes")
            else:
                total = sum(len(c) for c in all_changes.values())
                logger.info(f"Stock scan complete: {total} changes across {len(all_changes)} suppliers")

        except Exception as e:
            logger.error(f"Error in stock scan job: {e}")

    async def _balance_check_job(self):
        """Check supplier balances and alert if low."""
        logger.info("Running balance check...")

        try:
            suppliers = await self.db.get_all_suppliers()
            for supplier in suppliers:
                if supplier.needs_deposit and self.stock_notify_callback:
                    from bots.common.formatters import format_balance_alert
                    # Use stock notify callback to send alert
                    alert_text = format_balance_alert(supplier)
                    if self.stock_notify_callback:
                        await self.stock_notify_callback(
                            supplier.name,
                            [{"name": "BALANCE ALERT", "emoji": "💳",
                              "old_stock": f"${supplier.deposit_balance:.2f}",
                              "new_stock": f"min: ${supplier.min_balance_alert:.2f}"}]
                        )
        except Exception as e:
            logger.error(f"Error in balance check: {e}")

    async def _daily_report_job(self):
        """Generate and send daily report."""
        logger.info("Generating daily report...")

        try:
            report = await self.orchestrator.generate_full_report(days=1)
            text = self.orchestrator.format_report_text(report)

            if self.stock_notify_callback:
                await self.stock_notify_callback(
                    "DAILY REPORT",
                    [{"name": text, "emoji": "📊", "old_stock": "", "new_stock": ""}]
                )
        except Exception as e:
            logger.error(f"Error in daily report: {e}")
