"""
Prime Digital AI Partner REST API Client.
Documentation: https://prime-digital-ai.com/manual/
Official Channel: @PrimeDigitalAI
Support: @Raslen11

High-speed wholesale Partner REST API for automated stock synchronization,
instant key delivery, and balance-backed purchasing.
"""
import logging
import asyncio
import uuid
import re
from typing import Optional
import aiohttp

from core.database import Database
from core.models import Product, Supplier, SupplierStatus

logger = logging.getLogger("dropship.prime_digital")


def categorize_prime_product(name: str) -> tuple[str, str, str]:
    """
    Intelligently deduce brand emoji, category, and duration from product name.
    Separates API & Tokens from general AI products and matches authentic brand icons.
    """
    n = name.lower()
    
    # 1. API Claude & Tokens (Separated at top priority)
    if "api" in n or "token" in n:
        emoji, category = "⚡", "API & Tokens"
    # 2. Authentic Brand AI Accounts & Tools
    elif "chatgpt" in n or "gpt" in n:
        emoji, category = "🤖", "AI Tools"
    elif "claude" in n:
        emoji, category = "🧠", "AI Tools"
    elif "gemini" in n:
        emoji, category = "✨", "AI Tools"
    elif "lovable" in n:
        emoji, category = "💖", "AI Tools"
    elif "perplexity" in n:
        emoji, category = "🔍", "AI Tools"
    elif "elevenlabs" in n or "eleven" in n:
        emoji, category = "🎙️", "AI Tools"
    elif "midjourney" in n:
        emoji, category = "🎨", "AI Tools"
    elif "wispr" in n or "muse" in n:
        emoji, category = "🤖", "AI Tools"
    # 3. Streaming Brands
    elif "youtube" in n:
        emoji, category = "🔴", "Streaming"
    elif "netflix" in n:
        emoji, category = "🍿", "Streaming"
    elif "spotify" in n:
        emoji, category = "🎵", "Streaming"
    elif "disney" in n:
        emoji, category = "🏰", "Streaming"
    elif "prime video" in n or "crunchyroll" in n or "shahid" in n or "deezer" in n or "amazon prime" in n or "apple tv" in n or "hbo" in n:
        emoji, category = "🎬", "Streaming"
    # 4. Education & Languages
    elif "duolingo" in n:
        emoji, category = "🦉", "Education"
    elif "coursera" in n or "edx" in n or "scribd" in n:
        emoji, category = "🎓", "Education"
    # 5. Creative & Design
    elif "canva" in n:
        emoji, category = "🎨", "Design"
    elif "capcut" in n:
        emoji, category = "🎬", "Design"
    elif "adobe" in n or "corel" in n:
        emoji, category = "🎨", "Design"
    elif "figma" in n or "miro" in n or "framer" in n or "autodesk" in n:
        emoji, category = "🎨", "Design"
    # 6. Productivity & Office & Dev Tools
    elif "notion" in n:
        emoji, category = "📓", "Productivity"
    elif "office" in n or "microsoft" in n:
        emoji, category = "💼", "Productivity"
    elif "email" in n or "outlook" in n or "gmail" in n:
        emoji, category = "📧", "Productivity"
    elif "ilovepdf" in n or "jetbrains" in n or "replit" in n or "render" in n or "telegram" in n:
        emoji, category = "💼", "Productivity"
    # 7. VPN & Security & Proxies
    elif "vpn" in n or "nord" in n or "express" in n or "hma" in n or "surfshark" in n or "v2ray" in n or "trojan" in n or "proxy" in n or "avira" in n:
        emoji, category = "🔐", "VPN"
    else:
        emoji, category = "💎", "Premium Digital"

    # Durations
    match_dur = re.search(r'(\d+\s*(?:month|months|m|yr|yrs|year|years|day|days))', name, re.IGNORECASE)
    if match_dur:
        duration = match_dur.group(1).title()
    elif "1 year" in n or "1 yr" in n or "12m" in n or "12 months" in n:
        duration = "1 Year"
    elif "2 yrs" in n or "2 years" in n or "24m" in n:
        duration = "2 Years"
    elif "18 months" in n or "18m" in n:
        duration = "18 Months"
    elif "6 months" in n or "6m" in n:
        duration = "6 Months"
    elif "3 months" in n or "3m" in n:
        duration = "3 Months"
    elif "1 month" in n or "1m" in n:
        duration = "1 Month"
    else:
        duration = "Full Term"

    return emoji, category, duration


class PrimeDigitalClient:
    """REST API Client for Prime Digital AI Partner API."""

    def __init__(self, api_key: str, base_url: str = "https://prime-digital-ai.com/api/v1"):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self._session: Optional[aiohttp.ClientSession] = None
        self.is_valid_key = False
        self.last_balance = 0.0

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            headers = {
                "X-API-Key": self.api_key,
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=20)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    def update_key(self, new_key: str):
        """Update API key and reset session."""
        self.api_key = new_key.strip()
        if self._session and not self._session.closed:
            asyncio.create_task(self._session.close())
        self._session = None

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def get_balance(self) -> dict:
        """Fetch account balance: GET /api/v1/balance."""
        session = await self._get_session()
        url = f"{self.base_url}/balance"
        try:
            async with session.get(url, headers={"X-API-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("success"):
                    self.is_valid_key = True
                    info = data.get("data", {})
                    self.last_balance = float(info.get("balance", 0.0))
                    return {
                        "success": True,
                        "balance": self.last_balance,
                        "telegramUserId": info.get("telegramUserId"),
                    }
                else:
                    self.is_valid_key = False
                    return {
                        "success": False,
                        "error": data.get("error", {}).get("message", f"HTTP {resp.status}"),
                    }
        except Exception as e:
            logger.warning(f"Prime Digital get_balance error: {e}")
            return {"success": False, "error": str(e)}

    async def get_products(self) -> list[dict]:
        """Fetch live catalog: GET /api/v1/products."""
        session = await self._get_session()
        url = f"{self.base_url}/products"
        try:
            async with session.get(url, headers={"X-API-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("success"):
                    self.is_valid_key = True
                    return data.get("data", [])
                else:
                    logger.warning(f"Prime Digital get_products returned {resp.status}: {data}")
                    return []
        except Exception as e:
            logger.warning(f"Prime Digital get_products request failed: {e}")
            return []

    async def get_product(self, product_id: str) -> Optional[dict]:
        """Fetch single product details: GET /api/v1/products/{id}."""
        session = await self._get_session()
        url = f"{self.base_url}/products/{product_id}"
        try:
            async with session.get(url, headers={"X-API-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("success"):
                    return data.get("data")
        except Exception as e:
            logger.warning(f"Prime Digital get_product error: {e}")
        return None

    async def get_order(self, order_id: int | str) -> Optional[dict]:
        """Fetch single order by id: GET /api/v1/orders/{id}."""
        session = await self._get_session()
        url = f"{self.base_url}/orders/{order_id}"
        try:
            async with session.get(url, headers={"X-API-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("success"):
                    return data.get("data")
        except Exception as e:
            logger.warning(f"Prime Digital get_order error for #{order_id}: {e}")
        return None

    async def get_latest_order(self) -> Optional[dict]:
        """Fetch newest order: GET /api/v1/orders?limit=1."""
        session = await self._get_session()
        url = f"{self.base_url}/orders?limit=1"
        try:
            async with session.get(url, headers={"X-API-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("success"):
                    orders = data.get("data", {}).get("orders", [])
                    if orders:
                        return orders[0]
        except Exception as e:
            logger.warning(f"Prime Digital get_latest_order error: {e}")
        return None

    async def create_order(self, product_id: str, quantity: int = 1,
                           customer_reference: str = "") -> dict:
        """
        Execute instant order purchase: POST /api/v1/orders
        Payload: {"productId": product_id, "quantity": quantity, "customerReference": customer_reference}
        """
        session = await self._get_session()
        url = f"{self.base_url}/orders"
        idempotency_key = str(uuid.uuid4())
        headers = {
            "X-API-Key": self.api_key,
            "Idempotency-Key": idempotency_key,
            "Content-Type": "application/json",
        }
        payload = {
            "productId": product_id,
            "quantity": quantity,
        }
        if customer_reference:
            payload["customerReference"] = customer_reference

        try:
            async with session.post(url, json=payload, headers=headers) as resp:
                data = await resp.json()
                order_id_log = (
                    (data.get("data") or {}).get("id") or
                    (data.get("data") or {}).get("orderId") or
                    (data.get("data") or {}).get("order_id") or
                    data.get("id")
                )
                if resp.status in (200, 201) and data.get("success"):
                    logger.info(f"Prime Digital order success: order #{order_id_log}, raw data: {data}")
                    return data
                else:
                    logger.error(f"Prime Digital order failed ({resp.status}): {data}")
                    return data
        except Exception as e:
            logger.error(f"Prime Digital order exception: {e}")
            return {"success": False, "error": {"message": str(e)}}

    async def sync_to_database(self, db: Database) -> int:
        """
        Synchronize products and supplier info with the SQLite database.
        Returns count of synced products.
        """
        # 1. Update/create supplier record
        existing_sup = await db.get_supplier("prime_digital")
        existing_bal = existing_sup.deposit_balance if existing_sup else 0.0

        bal_res = await self.get_balance()
        if bal_res.get("success") and "balance" in bal_res:
            deposit_balance = float(bal_res["balance"])
            await db.update_supplier_balance("prime_digital", deposit_balance, "api_sync", 0, notes="Auto sync update")
        else:
            deposit_balance = existing_bal

        supplier = Supplier(
            id="prime_digital",
            name="Prime Digital AI",
            bot_username="@PrimeDigitalAI",
            chat_id=None,
            enabled=True,
            scan_interval=300,
            deposit_balance=deposit_balance,
            min_balance_alert=10.0,
            currency="USD",
            menu_command="/start",
            balance_command="/balance",
            status=SupplierStatus.ACTIVE,
            notes="Official Wholesale Partner API (https://prime-digital-ai.com/manual/)",
        )
        await db.upsert_supplier(supplier)

        # 2. Fetch live products
        products_data = await self.get_products()
        synced_count = 0
        valid_slugs = []

        for item in products_data:
            slug = item.get("id", "")
            if not slug:
                continue
            valid_slugs.append(slug)

            name = item.get("name", "").strip()
            supplier_price = float(item.get("price", 0.0))
            stock = int(item.get("stock", 0))
            raw_desc = (item.get("description") or "").strip()
            emoji, category, duration = categorize_prime_product(name)

            supplier_desc = raw_desc.strip()
            if not supplier_desc or supplier_desc in ("⚡", "⚡️"):
                supplier_desc = f"• Layanan resmi {name} ({duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"

            description = supplier_desc

            # Preserve existing our_price, name, and enabled status if product already exists in database
            existing = await db.get_product_by_supplier_item("prime_digital", slug)
            if existing:
                if existing.our_price and existing.our_price > 0:
                    our_price = existing.our_price
                    price_from = existing.price_from or existing.our_price
                    is_custom_price = getattr(existing, "is_custom_price", False)
                else:
                    our_price = max(round(supplier_price * 1.50, 2), round(supplier_price + 0.30, 2))
                    price_from = our_price
                    is_custom_price = False

                is_custom_name = getattr(existing, "is_custom_name", False)
                if is_custom_name and existing.name:
                    name = existing.name

                if existing.emoji and existing.emoji != '📦':
                    emoji = existing.emoji

                if existing.category and existing.category != 'General':
                    category = existing.category

                # CRITICAL: Preserve admin's enabled status! Never re-enable a product the admin disabled!
                enabled = bool(existing.enabled)
            else:
                our_price = max(round(supplier_price * 1.50, 2), round(supplier_price + 0.30, 2))
                price_from = our_price
                is_custom_price = False
                is_custom_name = False
                enabled = True if stock > 0 else bool(item.get("inStock", True))

            product = Product(
                supplier_id="prime_digital",
                supplier_product_id=slug,
                name=name,
                duration=duration,
                emoji=emoji,
                category=category,
                supplier_price=supplier_price,
                our_price=our_price,
                stock=stock,
                price_from=price_from,
                description=description,
                supplier_description=supplier_desc,
                features=["🔹 Activation Link / Account", "⚡ Instant Delivery", "🌐 Global"],
                terms=[],
                buy_button_text=f"Beli {name}",
                buy_command=f"/buy prime_{slug}",
                enabled=enabled,
                is_custom_price=is_custom_price,
                is_custom_name=is_custom_name,
            )

            await db.upsert_product(product)
            synced_count += 1

        # Mark discontinued / orphaned products from prime_digital (no longer in live API) as out of stock & disabled
        if valid_slugs:
            try:
                placeholders = ",".join("?" for _ in valid_slugs)
                cursor = await db.db.execute(
                    f"UPDATE products SET stock=0, enabled=0 WHERE supplier_id='prime_digital' AND supplier_product_id NOT IN ({placeholders}) AND (stock > 0 OR enabled = 1)",
                    valid_slugs
                )
                if cursor.rowcount > 0:
                    logger.info(f"Discontinued {cursor.rowcount} orphaned products for prime_digital that are no longer in API")
                await db.db.commit()
            except Exception as pe:
                logger.warning(f"Error marking orphaned Prime Digital products: {pe}")

        logger.info(f"Prime Digital catalog synced: {synced_count} products.")
        return synced_count
