"""
Blaze OTT Shop REST API Client.
Documentation: https://api.blazecloud.host/docs
Bot: @blazeott_bot -> ⚙️ Reseller API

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

logger = logging.getLogger("dropship.blaze")


def categorize_blaze_product(name: str, category: str = "") -> tuple[str, str, str]:
    """
    Intelligently deduce brand emoji, category, and duration from product name and supplier category.
    """
    n = (name or "").lower()
    c = (category or "").lower()

    # 1. API & Tokens
    if "api" in n or "token" in n:
        emoji, cat = "⚡", "API & Tokens"
    # 2. AI Tools
    elif "chatgpt" in n or "gpt" in n:
        emoji, cat = "🤖", "AI Tools"
    elif "claude" in n:
        emoji, cat = "🧠", "AI Tools"
    elif "gemini" in n:
        emoji, cat = "✨", "AI Tools"
    elif "lovable" in n:
        emoji, cat = "💖", "AI Tools"
    elif "perplexity" in n:
        emoji, cat = "🔍", "AI Tools"
    elif "elevenlabs" in n or "eleven" in n:
        emoji, cat = "🎙️", "AI Tools"
    elif "midjourney" in n:
        emoji, cat = "🎨", "AI Tools"
    elif "muse" in n:
        emoji, cat = "🤖", "AI Tools"
    elif "magic patterns" in n:
        emoji, cat = "🪄", "AI Tools"
    # 3. Streaming
    elif "youtube" in n:
        emoji, cat = "🔴", "Streaming"
    elif "netflix" in n:
        emoji, cat = "🍿", "Streaming"
    elif "spotify" in n:
        emoji, cat = "🎵", "Streaming"
    elif "disney" in n:
        emoji, cat = "🏰", "Streaming"
    # 4. Education
    elif "duolingo" in n:
        emoji, cat = "🦉", "Education"
    elif "coursera" in n or "edx" in n or "scribd" in n:
        emoji, cat = "🎓", "Education"
    elif "edu" in n or "school" in n or "student" in n:
        emoji, cat = "🎓", "Education"
    # 5. Creative & Design
    elif "canva" in n:
        emoji, cat = "🎨", "Design"
    elif "figma" in n:
        emoji, cat = "📐", "Design"
    elif "adobe" in n:
        emoji, cat = "🎨", "Design"
    # 6. Productivity
    elif "notion" in n:
        emoji, cat = "📓", "Productivity"
    elif "linear" in n:
        emoji, cat = "⚡", "Productivity"
    elif "outlook" in n or "mail" in n:
        emoji, cat = "📧", "Productivity"
    elif "linkedin" in n:
        emoji, cat = "💼", "Productivity"
    elif "telegram" in n:
        emoji, cat = "✈️", "Productivity"
    # 7. VPN & Security
    elif "vpn" in n or "surfshark" in n or "nord" in n or "express" in n:
        emoji, cat = "🔐", "VPN"
    else:
        if "ai" in c:
            emoji, cat = "🤖", "AI Tools"
        elif "streaming" in c:
            emoji, cat = "🍿", "Streaming"
        elif "vpn" in c:
            emoji, cat = "🔐", "VPN"
        elif "education" in c:
            emoji, cat = "🎓", "Education"
        elif "design" in c:
            emoji, cat = "🎨", "Design"
        else:
            emoji, cat = "📦", "Premium Digital"

    # Durations
    match_dur = re.search(r'(\d+\s*(?:month|months|m|yr|yrs|year|years|day|days))', name, re.IGNORECASE)
    if match_dur:
        duration = match_dur.group(1).title()
    elif "1 year" in n or "1 yr" in n or "12m" in n or "12 months" in n or "12 month" in n:
        duration = "1 Year"
    elif "2 yrs" in n or "2 years" in n or "24m" in n:
        duration = "2 Years"
    elif "18 months" in n or "18m" in n:
        duration = "18 Months"
    elif "6 months" in n or "6m" in n:
        duration = "6 Months"
    elif "4 months" in n or "4m" in n:
        duration = "4 Months"
    elif "3 months" in n or "3m" in n:
        duration = "3 Months"
    elif "2 months" in n or "2m" in n:
        duration = "2 Months"
    elif "1 month" in n or "1m" in n:
        duration = "1 Month"
    else:
        duration = "Full Term"

    return emoji, cat, duration


class BlazeClient:
    """REST API Client for Blaze OTT Shop Reseller API (api.blazecloud.host)."""

    def __init__(self, api_key: str, base_url: str = "https://api.blazecloud.host"):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self._session: Optional[aiohttp.ClientSession] = None
        self.is_valid_key = False
        self.last_balance = 0.0

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            headers = {
                "x-api-key": self.api_key,
                "Authorization": f"Bearer {self.api_key}",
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
        """Fetch account balance: GET /api/balance."""
        session = await self._get_session()
        url = f"{self.base_url}/api/balance"
        try:
            async with session.get(url, headers={"x-api-key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200:
                    self.is_valid_key = True
                    self.last_balance = float(data.get("balance", 0.0))
                    return {
                        "success": True,
                        "balance": self.last_balance,
                        "currency": data.get("currency", "USD"),
                    }
                else:
                    self.is_valid_key = False
                    return {
                        "success": False,
                        "error": data.get("error", f"HTTP {resp.status}"),
                    }
        except Exception as e:
            logger.warning(f"Blaze get_balance error: {e}")
            return {"success": False, "error": str(e)}

    async def get_profile(self) -> dict:
        """Fetch user profile: GET /api/profile."""
        session = await self._get_session()
        url = f"{self.base_url}/api/profile"
        try:
            async with session.get(url, headers={"x-api-key": self.api_key}) as resp:
                if resp.status == 200:
                    return await resp.json()
        except Exception as e:
            logger.warning(f"Blaze get_profile error: {e}")
        return {}

    async def get_products(self) -> list[dict]:
        """Fetch live catalog: GET /api/products."""
        session = await self._get_session()
        url = f"{self.base_url}/api/products"
        try:
            async with session.get(url, headers={"x-api-key": self.api_key}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if isinstance(data, list):
                        self.is_valid_key = True
                        return data
                else:
                    logger.warning(f"Blaze get_products returned {resp.status}")
                    return []
        except Exception as e:
            logger.warning(f"Blaze get_products request failed: {e}")
            return []

    async def get_product(self, product_id: str | int) -> Optional[dict]:
        """Fetch single product details: GET /api/product/{id}."""
        session = await self._get_session()
        url = f"{self.base_url}/api/product/{product_id}"
        try:
            async with session.get(url, headers={"x-api-key": self.api_key}) as resp:
                if resp.status == 200:
                    return await resp.json()
        except Exception as e:
            logger.warning(f"Blaze get_product error: {e}")
        return None

    async def get_orders(self, limit: int = 20) -> list[dict]:
        """Fetch recent orders: GET /api/orders?limit=..."""
        session = await self._get_session()
        url = f"{self.base_url}/api/orders?limit={limit}"
        try:
            async with session.get(url, headers={"x-api-key": self.api_key}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if isinstance(data, list):
                        return data
        except Exception as e:
            logger.warning(f"Blaze get_orders error: {e}")
        return []

    async def create_order(self, product_id: str | int, quantity: int = 1,
                           request_id: str = "") -> dict:
        """
        Execute instant order purchase: POST /api/order
        Payload: {"product_id": int, "quantity": int, "request_id": str}
        """
        session = await self._get_session()
        url = f"{self.base_url}/api/order"
        req_id = request_id or str(uuid.uuid4())
        try:
            pid = int(product_id)
        except (ValueError, TypeError):
            pid = product_id

        payload = {
            "product_id": pid,
            "quantity": max(1, quantity),
            "request_id": req_id,
        }

        try:
            async with session.post(url, json=payload, headers={"x-api-key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status in (200, 201) and (data.get("status") == "delivered" or "order_id" in data):
                    logger.info(f"Blaze order success: #{data.get('order_id')}, total: ${data.get('total')}")
                    return {"success": True, **data}
                else:
                    err_msg = data.get("error") or data.get("msg") or f"HTTP {resp.status}"
                    logger.error(f"Blaze order failed ({resp.status}): {err_msg}")
                    return {"success": False, "error": err_msg, **data}
        except Exception as e:
            logger.error(f"Blaze order exception: {e}")
            return {"success": False, "error": str(e)}

    async def sync_to_database(self, db: Database) -> int:
        """
        Synchronize products and supplier info with the SQLite database.
        Returns count of synced products.
        """
        # 1. Update/create supplier record
        existing_sup = await db.get_supplier("blaze_ott")
        existing_bal = existing_sup.deposit_balance if existing_sup else 0.0

        bal_res = await self.get_balance()
        if bal_res.get("success") and "balance" in bal_res:
            deposit_balance = float(bal_res["balance"])
            await db.update_supplier_balance("blaze_ott", deposit_balance, "api_sync", 0, notes="Auto sync update")
        else:
            deposit_balance = existing_bal

        supplier = Supplier(
            id="blaze_ott",
            name="Blaze OTT Shop",
            bot_username="@blazeott_bot",
            chat_id=None,
            enabled=True,
            scan_interval=300,
            deposit_balance=deposit_balance,
            min_balance_alert=5.0,
            currency="USD",
            menu_command="/start",
            balance_command="/balance",
            status=SupplierStatus.ACTIVE,
            notes="Official Reseller API (https://api.blazecloud.host/docs)",
        )
        await db.upsert_supplier(supplier)

        # 2. Fetch live products
        if not self.api_key:
            db_key = await db.get_setting("blaze_api_key", "")
            if db_key:
                self.api_key = db_key.strip()

        products_data = await self.get_products()
        synced_count = 0
        valid_slugs = []

        for item in products_data:
            slug = str(item.get("id", ""))
            if not slug:
                continue
            valid_slugs.append(slug)

            name = (item.get("name") or "").strip()
            supplier_price = float(item.get("price", 0.0))
            stock = int(item.get("stock", 0))
            raw_desc = (item.get("description") or "").strip()
            sup_cat = item.get("category", "")
            emoji, category, duration = categorize_blaze_product(name, sup_cat)

            supplier_desc = raw_desc.strip()
            if not supplier_desc or supplier_desc in ("⚡", "⚡️"):
                supplier_desc = f"• Layanan resmi {name} ({duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"

            description = supplier_desc

            # Preserve existing our_price, name, and enabled status if product already exists
            existing = await db.get_product_by_supplier_item("blaze_ott", slug)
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

                enabled = bool(existing.enabled)
            else:
                our_price = max(round(supplier_price * 1.50, 2), round(supplier_price + 0.30, 2))
                price_from = our_price
                is_custom_price = False
                is_custom_name = False
                enabled = True if stock > 0 else False

            product = Product(
                supplier_id="blaze_ott",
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
                buy_command=f"/buy blaze_{slug}",
                enabled=enabled,
                is_custom_price=is_custom_price,
                is_custom_name=is_custom_name,
            )

            await db.upsert_product(product)
            synced_count += 1

        # Mark discontinued / orphaned products from blaze_ott as out of stock & disabled
        if valid_slugs:
            try:
                placeholders = ",".join("?" for _ in valid_slugs)
                cursor = await db.db.execute(
                    f"UPDATE products SET stock=0, enabled=0 WHERE supplier_id='blaze_ott' AND supplier_product_id NOT IN ({placeholders}) AND (stock > 0 OR enabled = 1)",
                    valid_slugs
                )
                if cursor.rowcount > 0:
                    logger.info(f"Discontinued {cursor.rowcount} orphaned products for blaze_ott that are no longer in API")
                await db.db.commit()
            except Exception as be:
                logger.warning(f"Error marking orphaned Blaze OTT products: {be}")

        logger.info(f"Blaze OTT catalog synced: {synced_count} products.")
        return synced_count

