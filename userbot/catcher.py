"""
Delivery Catcher — Monitors supplier bot messages for delivery responses
and forwards them to customers via the order bot.
"""
import re
import logging
import asyncio
from typing import Optional, Callable, Awaitable

from telethon import TelegramClient, events
from telethon.tl.types import Message as TelethonMessage

from core.database import Database
from core.engine import OrderEngine
from core.models import OrderStatus

logger = logging.getLogger("dropship.catcher")


class DeliveryCatcher:
    """Catches delivery messages from supplier bots and routes to customers."""

    def __init__(self, client: TelegramClient, db: Database, engine: OrderEngine):
        self.client = client
        self.db = db
        self.engine = engine
        self._watched_bots: dict[str, int] = {}  # bot_username → chat_id
        self._delivery_patterns = [
            # Common delivery patterns in digital product bots
            r'(?:email|login|account|akun)\s*[:：]\s*(.+)',
            r'(?:password|pass|pwd|sandi)\s*[:：]\s*(.+)',
            r'(?:cookie|token|key|license|lisensi)\s*[:：]\s*(.+)',
            r'(?:link|url)\s*[:：]\s*(https?://.+)',
            # Full credential blocks
            r'([^\s]+@[^\s]+\.[^\s]+\s*[:｜|]\s*\S+)',
            # Generic multi-line credentials
            r'(?:here.*?(?:account|product|order)|delivered|success)',
        ]

    async def start_watching(self, supplier_configs: list[dict]):
        """Start watching supplier bots for delivery messages."""
        for cfg in supplier_configs:
            if not cfg.get("enabled", True):
                continue

            bot_username = cfg["bot_username"]
            try:
                entity = await self.client.get_entity(bot_username)
                self._watched_bots[cfg["id"]] = entity.id

                logger.info(f"Watching supplier bot: {bot_username} (id: {entity.id})")
            except Exception as e:
                logger.error(f"Failed to watch {bot_username}: {e}")

        # Register event handler for new messages from watched bots
        @self.client.on(events.NewMessage(
            from_users=list(self._watched_bots.values())
        ))
        async def on_supplier_message(event: events.NewMessage.Event):
            await self._handle_supplier_message(event)

        logger.info(f"Delivery catcher started, watching {len(self._watched_bots)} bots")

    async def _handle_supplier_message(self, event: events.NewMessage.Event):
        """Process incoming message from a supplier bot."""
        message = event.message
        text = message.text or ""
        sender_id = event.sender_id

        # Find which supplier this message is from
        supplier_id = None
        for sid, chat_id in self._watched_bots.items():
            if chat_id == sender_id:
                supplier_id = sid
                break

        if not supplier_id:
            return

        logger.debug(f"Message from supplier {supplier_id}: {text[:100]}")

        # Check if this looks like a delivery message
        if self._is_delivery_message(text):
            delivery_data = self._extract_delivery_data(text)

            if delivery_data:
                logger.info(
                    f"Delivery detected from {supplier_id}: {delivery_data[:50]}..."
                )

                # Route to the engine for order fulfillment
                success = await self.engine.handle_supplier_delivery(
                    supplier_id=supplier_id,
                    delivery_data=delivery_data,
                )

                if success:
                    logger.info("Delivery successfully routed to customer")
                else:
                    logger.warning("No matching order found for delivery")

    def _is_delivery_message(self, text: str) -> bool:
        """Check if a message appears to be a product delivery."""
        if not text or len(text) < 10:
            return False

        # Positive indicators
        delivery_keywords = [
            "delivered", "delivery", "here is", "your order",
            "your account", "your product", "successfully",
            "credentials", "login info", "account info",
            "email:", "password:", "cookie:", "token:",
            "berhasil", "pesanan", "akun", "berikut",
        ]

        text_lower = text.lower()

        # Check for delivery keywords
        has_keyword = any(kw in text_lower for kw in delivery_keywords)

        # Check for credential-like patterns
        has_credentials = bool(re.search(
            r'[^\s]+@[^\s]+|[^\s]+[:｜|][^\s]+|cookie|token|license',
            text_lower
        ))

        # Check for code blocks (many bots deliver in code blocks)
        has_code_block = '`' in text or text.count('\n') >= 2

        return has_keyword or (has_credentials and has_code_block)

    def _extract_delivery_data(self, text: str) -> Optional[str]:
        """Extract the actual product data from a delivery message."""
        # Try to find code blocks first
        code_block = re.findall(r'`([^`]+)`', text)
        if code_block:
            return "\n".join(code_block)

        # Try to find credential patterns
        credentials = []
        lines = text.split('\n')

        for line in lines:
            line = line.strip()
            # Email:password pattern
            if re.match(r'^[^\s]+@[^\s]+\.[^\s]+\s*[:｜|]\s*\S+', line):
                credentials.append(line)
            # Key:value patterns
            elif re.match(r'^(?:email|password|cookie|token|key|login|account)\s*[:：]\s*.+', line, re.I):
                credentials.append(line)
            # URL patterns
            elif re.match(r'^https?://', line):
                credentials.append(line)

        if credentials:
            return "\n".join(credentials)

        # Fallback: return the full message (cleaned)
        # Remove common header/footer text
        cleaned = text.strip()
        remove_patterns = [
            r'(?:your|here|this)\s+(?:is|are)\s+(?:your|the)\s+(?:order|product|account)[\s:]*',
            r'(?:delivered|success|berhasil)[\s!]*',
            r'(?:thank|thanks|terima kasih).*',
        ]
        for pattern in remove_patterns:
            cleaned = re.sub(pattern, '', cleaned, flags=re.I).strip()

        return cleaned if len(cleaned) > 5 else None

    def stop_watching(self):
        """Stop the delivery catcher."""
        self._watched_bots.clear()
        logger.info("Delivery catcher stopped")
