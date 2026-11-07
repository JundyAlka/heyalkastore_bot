"""
Auto-Buyer — Uses Telethon userbot to automatically purchase
products from supplier bots by clicking inline buttons.
"""
import asyncio
import logging
from typing import Optional

from telethon import TelegramClient
from telethon.tl.types import (
    ReplyInlineMarkup, KeyboardButtonCallback, Message as TelethonMessage
)

from core.database import Database

logger = logging.getLogger("dropship.buyer")


class AutoBuyer:
    """Automated purchasing from supplier bots via Telethon."""

    def __init__(self, client: TelegramClient, db: Database):
        self.client = client
        self.db = db
        self._active_purchases: dict[int, dict] = {}  # order_id → info

    async def buy_product(self, supplier_id: str, supplier_product_id: str,
                           buy_button_text: str = None,
                           order_id: int = None,
                           suppliers_config: list = None) -> bool:
        """
        Automatically buy a product from a supplier bot.

        Flow:
        1. Send /start to supplier bot
        2. Find and click the product button
        3. Click 'Buy' or confirmation button
        4. Wait for delivery message

        Returns True if purchase was initiated successfully.
        """
        # Find supplier config
        supplier_cfg = None
        if suppliers_config:
            supplier_cfg = next(
                (s for s in suppliers_config if s["id"] == supplier_id), None
            )

        if not supplier_cfg:
            # Try to get from database
            supplier = await self.db.get_supplier(supplier_id)
            if not supplier:
                logger.error(f"Supplier {supplier_id} not found")
                return False
            bot_username = supplier.bot_username
            menu_command = supplier.menu_command
        else:
            bot_username = supplier_cfg["bot_username"]
            menu_command = supplier_cfg.get("menu_command", "/start")

        # Find buy_button_text from config if not provided
        if not buy_button_text and supplier_cfg:
            for product in supplier_cfg.get("products", []):
                if product.get("supplier_product_id") == supplier_product_id:
                    buy_button_text = product.get("buy_button_text", "")
                    break

        # Also check for buy_command
        buy_command = None
        if supplier_cfg:
            for product in supplier_cfg.get("products", []):
                if product.get("supplier_product_id") == supplier_product_id:
                    buy_command = product.get("buy_command")
                    break

        logger.info(
            f"Auto-buying from {bot_username}: product={supplier_product_id}, "
            f"order={order_id}"
        )

        try:
            entity = await self.client.get_entity(bot_username)

            # Track this purchase
            if order_id:
                self._active_purchases[order_id] = {
                    "supplier_id": supplier_id,
                    "supplier_product_id": supplier_product_id,
                    "bot_username": bot_username,
                    "entity": entity,
                    "status": "initiated",
                }

            # Method 1: Direct buy command
            if buy_command:
                await self.client.send_message(entity, buy_command)
                if order_id:
                    self._active_purchases[order_id]["status"] = "command_sent"
                logger.info(f"Sent buy command: {buy_command}")
                return True

            # Method 2: Navigate menus and click buttons
            # Step 1: Send start command
            await self.client.send_message(entity, menu_command)
            await asyncio.sleep(2)

            # Step 2: Find the product button in the response
            messages = await self.client.get_messages(entity, limit=3)

            for msg in messages:
                if not msg.reply_markup or not isinstance(msg.reply_markup, ReplyInlineMarkup):
                    continue

                # Find matching button
                target_button = self._find_product_button(
                    msg.reply_markup, supplier_product_id, buy_button_text
                )

                if target_button:
                    # Click the product button
                    await msg.click(data=target_button.data)
                    logger.info(f"Clicked product button: {target_button.text}")
                    await asyncio.sleep(2)

                    # Step 3: Look for buy/confirm button in the next response
                    new_messages = await self.client.get_messages(entity, limit=3)
                    for new_msg in new_messages:
                        if new_msg.id == msg.id:
                            continue

                        buy_clicked = await self._click_buy_button(new_msg)
                        if buy_clicked:
                            if order_id:
                                self._active_purchases[order_id]["status"] = "buy_clicked"
                            logger.info("Buy button clicked successfully")
                            return True

                    # If no explicit buy button, the product click might be the buy action
                    if order_id:
                        self._active_purchases[order_id]["status"] = "product_clicked"
                    return True

            logger.warning(f"Could not find product button for {supplier_product_id}")
            return False

        except Exception as e:
            logger.error(f"Error in auto-buy: {e}")
            if order_id and order_id in self._active_purchases:
                self._active_purchases[order_id]["status"] = "error"
            return False

    def _find_product_button(self, markup: ReplyInlineMarkup,
                              product_id: str,
                              button_text: str = None) -> Optional[KeyboardButtonCallback]:
        """Find the product button in an inline keyboard."""
        for row in markup.rows:
            for button in row.buttons:
                if not isinstance(button, KeyboardButtonCallback):
                    continue

                text = button.text.strip()

                # Match by exact button text
                if button_text and button_text.lower() in text.lower():
                    return button

                # Match by product name in button text
                parts = product_id.replace("_", " ").lower()
                if parts in text.lower():
                    return button

        return None

    async def _click_buy_button(self, msg) -> bool:
        """Find and click a buy/confirm button in a message."""
        if not msg.reply_markup or not isinstance(msg.reply_markup, ReplyInlineMarkup):
            return False

        buy_keywords = ["buy", "purchase", "confirm", "order", "beli", "pesan", "checkout"]

        for row in msg.reply_markup.rows:
            for button in row.buttons:
                if not isinstance(button, KeyboardButtonCallback):
                    continue

                text = button.text.strip().lower()
                if any(kw in text for kw in buy_keywords):
                    await msg.click(data=button.data)
                    return True

        return False

    def get_active_purchase(self, order_id: int) -> Optional[dict]:
        """Get info about an active purchase."""
        return self._active_purchases.get(order_id)

    def complete_purchase(self, order_id: int):
        """Mark a purchase as completed."""
        if order_id in self._active_purchases:
            self._active_purchases[order_id]["status"] = "completed"
            del self._active_purchases[order_id]
