"""
Userbot Worker — Main coordinator for the Telethon userbot.
Manages the scraper, buyer, and catcher components.
"""
import asyncio
import logging
from pathlib import Path
from typing import Optional

from telethon import TelegramClient
from telethon.sessions import StringSession

from config.settings import (
    TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_PHONE,
    SESSION_DIR, load_suppliers
)
from core.database import Database
from core.engine import OrderEngine
from userbot.scraper import StockScraper
from userbot.buyer import AutoBuyer
from userbot.catcher import DeliveryCatcher

logger = logging.getLogger("dropship.worker")


class UserbotWorker:
    """Main userbot worker — coordinates scraper, buyer, and catcher."""

    def __init__(self, db: Database, engine: OrderEngine):
        self.db = db
        self.engine = engine

        session_path = str(SESSION_DIR / "dropship_userbot")
        self.client = TelegramClient(
            session_path,
            TELEGRAM_API_ID,
            TELEGRAM_API_HASH,
        )

        self.scraper: Optional[StockScraper] = None
        self.buyer: Optional[AutoBuyer] = None
        self.catcher: Optional[DeliveryCatcher] = None
        self._running = False

    async def start(self):
        """Start the userbot and all sub-components."""
        logger.info("Starting userbot worker...")

        await self.client.start(phone=TELEGRAM_PHONE)
        me = await self.client.get_me()
        logger.info(f"Userbot logged in as: {me.first_name} ({me.id})")

        # Initialize components
        self.scraper = StockScraper(self.client, self.db)
        self.buyer = AutoBuyer(self.client, self.db)
        self.catcher = DeliveryCatcher(self.client, self.db, self.engine)

        # Register buy callback in engine
        self.engine.set_buy_callback(self._handle_buy_request)

        # Start watching supplier bots for deliveries
        suppliers = load_suppliers()
        if suppliers:
            await self.catcher.start_watching(suppliers)

            # Sync supplier configs to database
            await self._sync_suppliers_to_db(suppliers)

        self._running = True
        logger.info("Userbot worker started successfully")

    async def stop(self):
        """Stop the userbot."""
        self._running = False
        if self.catcher:
            self.catcher.stop_watching()
        await self.client.disconnect()
        logger.info("Userbot worker stopped")

    async def scan_all_suppliers(self) -> dict:
        """Run a full stock scan of all suppliers."""
        if not self.scraper:
            logger.error("Scraper not initialized")
            return {}

        suppliers = load_suppliers()
        return await self.scraper.scan_all_suppliers(suppliers)

    async def scan_supplier(self, supplier_id: str) -> list[dict]:
        """Scan a specific supplier."""
        if not self.scraper:
            return []

        suppliers = load_suppliers()
        cfg = next((s for s in suppliers if s["id"] == supplier_id), None)
        if not cfg:
            logger.error(f"Supplier config not found: {supplier_id}")
            return []

        return await self.scraper.scan_supplier(cfg)

    async def _handle_buy_request(self, supplier_id: str, product_id: str,
                                   buy_button_text: str = None,
                                   order_id: int = None) -> bool:
        """Handle buy request from engine — delegates to auto-buyer."""
        if not self.buyer:
            logger.error("Buyer not initialized")
            return False

        suppliers = load_suppliers()
        return await self.buyer.buy_product(
            supplier_id=supplier_id,
            supplier_product_id=product_id,
            buy_button_text=buy_button_text,
            order_id=order_id,
            suppliers_config=suppliers,
        )

    async def _sync_suppliers_to_db(self, suppliers_config: list[dict]):
        """Sync supplier configurations to database."""
        from core.models import Supplier, SupplierStatus, Product

        for cfg in suppliers_config:
            supplier = Supplier(
                id=cfg["id"],
                name=cfg["name"],
                bot_username=cfg["bot_username"],
                chat_id=cfg.get("chat_id"),
                enabled=cfg.get("enabled", True),
                scan_interval=cfg.get("scan_interval", 300),
                deposit_balance=cfg.get("deposit_balance", 0),
                min_balance_alert=cfg.get("min_balance_alert", 5),
                currency=cfg.get("currency", "USD"),
                menu_command=cfg.get("menu_command", "/start"),
                balance_command=cfg.get("balance_command", "/balance"),
                notes=cfg.get("notes", ""),
            )
            await self.db.upsert_supplier(supplier)

            # Sync products
            for pcfg in cfg.get("products", []):
                product = Product(
                    supplier_id=cfg["id"],
                    supplier_product_id=pcfg.get("supplier_product_id", ""),
                    name=pcfg.get("name", ""),
                    duration=pcfg.get("duration", ""),
                    emoji=pcfg.get("emoji", ""),
                    category=pcfg.get("category", "General"),
                    supplier_price=pcfg.get("supplier_price", 0),
                    our_price=pcfg.get("our_price", 0),
                    buy_button_text=pcfg.get("buy_button_text", ""),
                    buy_command=pcfg.get("buy_command"),
                    enabled=pcfg.get("enabled", True),
                )
                await self.db.upsert_product(product)

        logger.info(f"Synced {len(suppliers_config)} suppliers to database")

    @property
    def is_running(self) -> bool:
        return self._running and self.client.is_connected()
