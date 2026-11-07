"""
Userbot Scraper — Uses Telethon to scrape stock data from supplier bots.
Reads inline button text to extract product names, prices, and stock counts.
"""
import re
import logging
import asyncio
from datetime import datetime
from typing import Optional

from telethon import TelegramClient
from telethon.tl.types import (
    ReplyInlineMarkup, KeyboardButtonCallback,
    KeyboardButtonUrl, Message as TelethonMessage
)

from core.database import Database
from core.models import Product

logger = logging.getLogger("dropship.scraper")


class StockScraper:
    """Scrapes supplier bots for product stock and price data."""

    def __init__(self, client: TelegramClient, db: Database):
        self.client = client
        self.db = db

    async def scan_supplier(self, supplier_config: dict) -> list[dict]:
        """
        Scan a single supplier bot for stock updates.
        Returns list of changes detected.
        """
        bot_username = supplier_config["bot_username"]
        supplier_id = supplier_config["id"]
        menu_command = supplier_config.get("menu_command", "/start")

        logger.info(f"Scanning supplier: {bot_username}")
        changes = []

        try:
            # Send menu command to get product list
            entity = await self.client.get_entity(bot_username)

            # Send /start or menu command
            await self.client.send_message(entity, menu_command)
            await asyncio.sleep(2)  # Wait for bot response

            # Get the latest messages from the bot
            messages = await self.client.get_messages(entity, limit=5)

            for msg in messages:
                if not msg.reply_markup:
                    continue

                if isinstance(msg.reply_markup, ReplyInlineMarkup):
                    products_found = self._parse_inline_buttons(
                        msg.reply_markup, supplier_id, supplier_config
                    )

                    for product_data in products_found:
                        change = await self._update_product_stock(
                            supplier_id, product_data
                        )
                        if change:
                            changes.append(change)

            # Update scan timestamp
            await self.db.update_supplier_scan_time(supplier_id)
            logger.info(
                f"Scan complete for {bot_username}: {len(changes)} changes detected"
            )

        except Exception as e:
            logger.error(f"Error scanning {bot_username}: {e}")

        return changes

    def _parse_inline_buttons(self, markup: ReplyInlineMarkup,
                               supplier_id: str,
                               supplier_config: dict) -> list[dict]:
        """
        Parse inline keyboard buttons to extract product info.
        Expected format: "✨ Gemini Pro • 3 Months • from $0.50 • 📦 91"
        """
        products = []

        for row in markup.rows:
            for button in row.buttons:
                if not isinstance(button, KeyboardButtonCallback):
                    continue

                text = button.text.strip()
                parsed = self._parse_button_text(text)

                if parsed:
                    parsed["supplier_id"] = supplier_id
                    parsed["callback_data"] = button.data
                    parsed["buy_button_text"] = text

                    # Try to match with configured products for pricing
                    configured = self._find_configured_product(
                        parsed, supplier_config.get("products", [])
                    )
                    if configured:
                        parsed["our_price"] = configured.get("our_price", parsed.get("price", 0) * 1.5)
                        parsed["category"] = configured.get("category", "General")
                        parsed["enabled"] = configured.get("enabled", True)
                        parsed["supplier_product_id"] = configured.get("supplier_product_id", "")
                    else:
                        # Auto-assign with 50% markup
                        parsed["our_price"] = round(parsed.get("price", 0) * 1.5, 2)
                        parsed["category"] = "General"
                        parsed["enabled"] = True
                        parsed["supplier_product_id"] = self._generate_product_id(parsed)

                    products.append(parsed)

        return products

    def _parse_button_text(self, text: str) -> Optional[dict]:
        """
        Parse button text like:
        "✨ Gemini Pro • 3 Months • from $0.50 • 📦 91"
        "❌ Gemini Pro • 18 Months • from $0.37 • 📦 0"
        """
        # Skip non-product buttons
        skip_keywords = ["refresh", "back", "next", "prev", "cancel", "close"]
        if any(kw in text.lower() for kw in skip_keywords):
            return None

        # Pattern: emoji Name • Duration • from $Price • 📦 Stock
        pattern = r'^(.+?)\s*•\s*(.+?)\s*•\s*from\s*\$?([\d.]+)\s*•\s*[📦❌🎁]\s*(\d+)'
        match = re.match(pattern, text)

        if match:
            name_raw = match.group(1).strip()
            duration = match.group(2).strip()
            price = float(match.group(3))
            stock = int(match.group(4))

            # Extract emoji from name
            emoji_match = re.match(r'^([\W\s]*?)\s*(.+)$', name_raw)
            if emoji_match:
                emoji = emoji_match.group(1).strip()
                name = emoji_match.group(2).strip()
            else:
                emoji = ""
                name = name_raw

            return {
                "name": name,
                "duration": duration,
                "emoji": emoji,
                "price": price,
                "stock": stock,
            }

        # Fallback: try simpler patterns
        # Pattern: Name • from $Price • 📦 Stock
        pattern2 = r'^(.+?)\s*•\s*from\s*\$?([\d.]+)\s*•\s*[📦❌🎁]\s*(\d+)'
        match2 = re.match(pattern2, text)

        if match2:
            name_raw = match2.group(1).strip()
            price = float(match2.group(2))
            stock = int(match2.group(3))

            emoji_match = re.match(r'^([\W\s]*?)\s*(.+)$', name_raw)
            emoji = emoji_match.group(1).strip() if emoji_match else ""
            name = emoji_match.group(2).strip() if emoji_match else name_raw

            return {
                "name": name,
                "duration": "",
                "emoji": emoji,
                "price": price,
                "stock": stock,
            }

        return None

    def _find_configured_product(self, parsed: dict,
                                  configured_products: list[dict]) -> Optional[dict]:
        """Match parsed product with configured product from suppliers.json."""
        name = parsed.get("name", "").lower()
        duration = parsed.get("duration", "").lower()

        for cp in configured_products:
            cp_name = cp.get("name", "").lower()
            cp_duration = cp.get("duration", "").lower()

            if cp_name in name or name in cp_name:
                if not cp_duration or cp_duration in duration or duration in cp_duration:
                    return cp

        return None

    def _generate_product_id(self, parsed: dict) -> str:
        """Generate a product ID from parsed data."""
        name = parsed.get("name", "unknown").lower().replace(" ", "_")
        duration = parsed.get("duration", "").lower().replace(" ", "_")
        if duration:
            return f"{name}_{duration}"
        return name

    async def _update_product_stock(self, supplier_id: str,
                                     product_data: dict) -> Optional[dict]:
        """Update product stock in database. Returns change dict if changed."""
        product_id = product_data.get("supplier_product_id", "")
        new_stock = product_data.get("stock", 0)
        new_price = product_data.get("price", 0)

        # Check current stock
        from core.models import Product
        product = Product(
            supplier_id=supplier_id,
            supplier_product_id=product_id,
            name=product_data.get("name", ""),
            duration=product_data.get("duration", ""),
            emoji=product_data.get("emoji", ""),
            category=product_data.get("category", "General"),
            supplier_price=new_price,
            our_price=product_data.get("our_price", new_price * 1.5),
            stock=new_stock,
            buy_button_text=product_data.get("buy_button_text", ""),
            enabled=product_data.get("enabled", True),
        )

        # Get old stock and existing properties for comparison and preservation
        existing_products = await self.db.get_products_by_supplier(supplier_id)
        old_stock = None
        for ep in existing_products:
            if ep.supplier_product_id == product_id:
                old_stock = ep.stock
                product.enabled = ep.enabled
                if getattr(ep, "is_custom_name", False) and ep.name:
                    product.name = ep.name
                    product.is_custom_name = True
                if getattr(ep, "is_custom_price", False) and ep.our_price > 0:
                    product.our_price = ep.our_price
                    product.is_custom_price = True
                break

        # Upsert product
        await self.db.upsert_product(product)

        # Record stock update
        await self.db.update_stock(supplier_id, product_id, new_stock, new_price)

        # Return change if stock actually changed
        if old_stock is not None and old_stock != new_stock:
            return {
                "name": product_data.get("name", ""),
                "emoji": product_data.get("emoji", ""),
                "old_stock": old_stock,
                "new_stock": new_stock,
                "supplier_id": supplier_id,
            }
        elif old_stock is None:
            return {
                "name": product_data.get("name", ""),
                "emoji": product_data.get("emoji", ""),
                "old_stock": "new",
                "new_stock": new_stock,
                "supplier_id": supplier_id,
            }

        return None

    async def scan_all_suppliers(self, suppliers_config: list[dict]) -> dict[str, list[dict]]:
        """Scan all configured suppliers. Returns dict of supplier_id → changes."""
        all_changes = {}

        for supplier_cfg in suppliers_config:
            if not supplier_cfg.get("enabled", True):
                continue

            changes = await self.scan_supplier(supplier_cfg)
            if changes:
                all_changes[supplier_cfg["id"]] = changes

            # Small delay between suppliers to avoid rate limiting
            await asyncio.sleep(1)

        return all_changes
