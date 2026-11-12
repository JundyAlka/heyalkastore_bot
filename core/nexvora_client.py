"""
Nexvora Digital Shop REST API Client.
Documentation: http://14.128.14.249:8080/shop-api/docs
Portal: http://14.128.14.249:8080/shop-api/v1
Telegram Bot: Nexvora shope -> My Account -> Developer API Key

Automated Partner REST API for live stock synchronization,
instant key delivery, and balance-backed purchasing.
"""
import logging
import asyncio
import uuid
import re
from typing import Optional
import aiohttp

from core.database import Database, resolve_synced_product_enabled
from core.models import Product, Supplier, SupplierStatus

logger = logging.getLogger("dropship.nexvora")


def categorize_nexvora_product(name: str, category: str = "") -> tuple[str, str, str]:
    """
    Intelligently deduce brand emoji, category, and duration from product name and supplier category.
    """
    n = (name or "").lower()
    c = (category or "").lower()

    # 1. API & Tokens
    if "api" in n or "token" in n:
        emoji, cat = "⚡", "API & Tokens"
    # 2. AI Tools
    elif "chatgpt" in n or "gpt" in n or "openai" in n:
        emoji, cat = "🤖", "AI Tools"
    elif "claude" in n or "anthropic" in n:
        emoji, cat = "🧠", "AI Tools"
    elif "gemini" in n or "google workspace" in n:
        emoji, cat = "✨", "AI Tools"
    elif "lovable" in n:
        emoji, cat = "💖", "AI Tools"
    elif "perplexity" in n:
        emoji, cat = "🔍", "AI Tools"
    elif "elevenlabs" in n or "eleven" in n:
        emoji, cat = "🎙️", "AI Tools"
    elif "midjourney" in n:
        emoji, cat = "🎨", "AI Tools"
    elif "cursor" in n or "github copilot" in n or "copilot" in n:
        emoji, cat = "💻", "AI Tools"
    elif "runway" in n or "pika" in n or "suno" in n or "udio" in n:
        emoji, cat = "🎵", "AI Tools"
    # 3. Streaming & Entertainment
    elif "youtube" in n:
        emoji, cat = "🔴", "Streaming"
    elif "netflix" in n:
        emoji, cat = "🍿", "Streaming"
    elif "spotify" in n:
        emoji, cat = "🎵", "Streaming"
    elif "disney" in n:
        emoji, cat = "🏰", "Streaming"
    elif "prime video" in n or "amazon prime" in n:
        emoji, cat = "📦", "Streaming"
    elif "apple" in n or "itunes" in n:
        emoji, cat = "🍎", "Streaming"
    # 4. Education & Learning
    elif "duolingo" in n:
        emoji, cat = "🦉", "Education"
    elif "coursera" in n or "edx" in n or "udemy" in n or "skillshare" in n:
        emoji, cat = "🎓", "Education"
    elif "edu" in n or "school" in n or "student" in n:
        emoji, cat = "🎓", "Education"
    # 5. Creative & Design
    elif "canva" in n:
        emoji, cat = "🎨", "Design"
    elif "figma" in n:
        emoji, cat = "📐", "Design"
    elif "adobe" in n or "photoshop" in n or "illustrator" in n:
        emoji, cat = "🖌️", "Design"
    elif "freepik" in n or "envato" in n:
        emoji, cat = "💎", "Design"
    # 6. VPN & Security
    elif "nord" in n:
        emoji, cat = "🛡️", "VPN & Security"
    elif "surfshark" in n:
        emoji, cat = "🦈", "VPN & Security"
    elif "express" in n:
        emoji, cat = "🚀", "VPN & Security"
    elif "vpn" in n or "v2ray" in n or "wireguard" in n:
        emoji, cat = "🔒", "VPN & Security"
    # 7. Office, Email & Cloud
    elif "outlook" in n or "hotmail" in n or "mail" in n:
        emoji, cat = "📧", "Email & Office"
    elif "office" in n or "windows" in n or "microsoft" in n:
        emoji, cat = "🪟", "Email & Office"
    elif "notion" in n:
        emoji, cat = "📝", "Productivity"
    elif "google drive" in n or "cloud" in n or "storage" in n:
        emoji, cat = "☁️", "Productivity"
    # Fallback to category string if available
    elif "streaming" in c:
        emoji, cat = "🍿", "Streaming"
    elif "ai" in c:
        emoji, cat = "🤖", "AI Tools"
    elif "design" in c:
        emoji, cat = "🎨", "Design"
    elif "vpn" in c:
        emoji, cat = "🔒", "VPN & Security"
    elif "edu" in c:
        emoji, cat = "🎓", "Education"
    else:
        emoji, cat = "📦", "General"

    # Deduce duration
    if "lifetime" in n or "permanen" in n or "lt" in n:
        duration = "Lifetime"
    elif "18 month" in n or "18m" in n:
        duration = "18 Months"
    elif "12 month" in n or "12m" in n or "1 year" in n or "1y" in n:
        duration = "12 Months"
    elif "6 month" in n or "6m" in n:
        duration = "6 Months"
    elif "3 month" in n or "3m" in n:
        duration = "3 Months"
    elif "2 month" in n or "2m" in n:
        duration = "2 Months"
    elif "1 month" in n or "1m" in n:
        duration = "1 Month"
    elif "14 day" in n or "14d" in n:
        duration = "14 Days"
    elif "7 day" in n or "7d" in n:
        duration = "7 Days"
    else:
        duration = "Full Term"

    return emoji, cat, duration


class NexvoraClient:
    """REST API Client for Nexvora Digital Shop API (http://14.128.14.249:8080/shop-api/v1)."""

    def __init__(self, api_key: str = "", base_url: str = "http://14.128.14.249:8080/shop-api/v1"):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self._session: Optional[aiohttp.ClientSession] = None
        self.is_valid_key = False
        self.last_balance = 0.0

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            headers = {
                "X-Shop-API-Key": self.api_key,
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "HeyAlkStore/1.0 DropshipEngine",
                "Accept": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=20)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    def update_key(self, new_key: str):
        """Update API key and reset active session."""
        self.api_key = new_key.strip()
        if self._session and not self._session.closed:
            asyncio.create_task(self._session.close())
        self._session = None

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def get_health(self) -> dict:
        """Check API server health: GET /health."""
        session = await self._get_session()
        url = f"{self.base_url}/health"
        try:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.json()
                return {"ok": False, "status": f"HTTP {resp.status}"}
        except Exception as e:
            logger.warning(f"Nexvora get_health error: {e}")
            return {"ok": False, "error": str(e)}

    async def get_balance(self) -> dict:
        """Fetch account profile and live wallet balance: GET /me."""
        if not self.api_key:
            return {"success": False, "error": "No API key configured"}

        session = await self._get_session()
        url = f"{self.base_url}/me"
        headers = {
            "X-Shop-API-Key": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            async with session.get(url, headers=headers) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("ok"):
                    self.is_valid_key = True
                    self.last_balance = float(data.get("balance", 0.0))
                    return {
                        "success": True,
                        "balance": self.last_balance,
                        "currency": "USD",
                        "username": data.get("username", ""),
                        "first_name": data.get("first_name", ""),
                        "telegram_id": data.get("telegram_id", ""),
                        "total_spent": data.get("total_spent", 0.0),
                    }
                else:
                    self.is_valid_key = False
                    err = data.get("error") or f"HTTP {resp.status}"
                    return {"success": False, "error": err}
        except Exception as e:
            logger.warning(f"Nexvora get_balance error: {e}")
            return {"success": False, "error": str(e)}

    async def get_categories(self) -> list[dict]:
        """Fetch categories: GET /categories."""
        session = await self._get_session()
        url = f"{self.base_url}/categories"
        headers = {
            "X-Shop-API-Key": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("ok"):
                        return data.get("categories", [])
        except Exception as e:
            logger.warning(f"Nexvora get_categories error: {e}")
        return []

    async def get_products(self, category_id: Optional[int] = None) -> list[dict]:
        """Fetch live catalog and stock: GET /products."""
        if not self.api_key:
            return []

        session = await self._get_session()
        url = f"{self.base_url}/products"
        params = {}
        if category_id:
            params["category_id"] = str(category_id)

        headers = {
            "X-Shop-API-Key": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            async with session.get(url, headers=headers, params=params) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("ok"):
                        self.is_valid_key = True
                        return data.get("products", [])
                else:
                    logger.warning(f"Nexvora get_products returned HTTP {resp.status}")
        except Exception as e:
            logger.warning(f"Nexvora get_products request failed: {e}")
        return []

    async def get_product(self, product_id: int | str) -> Optional[dict]:
        """Fetch single product details: GET /products/{id}."""
        session = await self._get_session()
        url = f"{self.base_url}/products/{product_id}"
        headers = {
            "X-Shop-API-Key": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("ok"):
                        return data.get("product")
        except Exception as e:
            logger.warning(f"Nexvora get_product error: {e}")
        return None

    async def create_order(self, product_id: int | str, quantity: int = 1) -> dict:
        """
        Execute instant automated purchase: POST /orders
        Payload: {"product_id": int, "quantity": int}
        Response: {"ok": true, "order_code": "...", "delivered_keys": [...], "balance_after": ...}
        """
        if not self.api_key:
            return {"success": False, "error": "No API key configured for Nexvora"}

        session = await self._get_session()
        url = f"{self.base_url}/orders"
        try:
            pid = int(product_id)
        except (ValueError, TypeError):
            pid = product_id

        payload = {
            "product_id": pid,
            "quantity": max(1, quantity),
        }
        headers = {
            "X-Shop-API-Key": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with session.post(url, json=payload, headers=headers) as resp:
                data = await resp.json()
                if resp.status in (200, 201) and data.get("ok"):
                    logger.info(f"Nexvora order success: code={data.get('order_code')}, total=${data.get('total')}")
                    return {
                        "success": True,
                        "order_id": data.get("order_code"),
                        "delivered_keys": data.get("delivered_keys", []),
                        "balance_after": data.get("balance_after"),
                        "quantity": data.get("quantity", quantity),
                        "total": data.get("total"),
                    }
                else:
                    err_msg = data.get("error") or data.get("msg") or f"HTTP {resp.status}"
                    logger.error(f"Nexvora order failed ({resp.status}): {err_msg}")
                    return {"success": False, "error": err_msg, **data}
        except Exception as e:
            logger.error(f"Nexvora order exception: {e}")
            return {"success": False, "error": str(e)}

    async def sync_to_database(self, db: Database) -> int:
        """
        Synchronize products and supplier info with the SQLite database.
        Returns count of synced products.
        """
        # 1. Update/create supplier record in DB
        existing_sup = await db.get_supplier("nexvora")
        existing_bal = existing_sup.deposit_balance if existing_sup else 0.0

        bal_res = await self.get_balance()
        if bal_res.get("success") and "balance" in bal_res:
            deposit_balance = float(bal_res["balance"])
            await db.update_supplier_balance("nexvora", deposit_balance, "api_sync", 0, notes="Auto sync update")
        else:
            deposit_balance = existing_bal

        supplier = Supplier(
            id="nexvora",
            name="Nexvora Digital Shop",
            bot_username="@NexvoraShop_bot",
            chat_id=None,
            enabled=True,
            scan_interval=300,
            deposit_balance=deposit_balance,
            min_balance_alert=5.0,
            currency="USD",
            menu_command="/start",
            balance_command="/me",
            status=SupplierStatus.ACTIVE,
            notes="Official Reseller REST API (http://14.128.14.249:8080/shop-api/docs)",
        )
        await db.upsert_supplier(supplier)

        # 2. Fetch live products
        if not self.api_key:
            db_key = await db.get_setting("nexvora_api_key", "")
            if db_key:
                self.api_key = db_key.strip()

        if not self.api_key:
            logger.info("Nexvora API key not configured yet. Registered supplier with 0 products.")
            return 0

        products_data = await self.get_products()
        synced_count = 0
        valid_slugs = []

        for item in products_data:
            slug = str(item.get("id", "")).strip()
            if not slug:
                continue
            valid_slugs.append(slug)

            name = (item.get("name") or "").strip()
            supplier_price = float(item.get("unit_price") or item.get("list_price") or 0.0)
            stock = int(item.get("stock_count", 0))
            raw_desc = (item.get("description") or "").strip()
            sup_cat = str(item.get("category_id", ""))
            emoji, category, duration = categorize_nexvora_product(name, sup_cat)

            if not raw_desc or "nexvora" in raw_desc.lower():
                try:
                    detail = await self.get_product(slug)
                    if detail and detail.get("description"):
                        det_desc = detail["description"].strip()
                        if det_desc and "nexvora" not in det_desc.lower():
                            raw_desc = det_desc
                except Exception:
                    pass

            # Remove leaked supplier API branding (e.g. 'Instant automated digital delivery via Nexvora API.')
            import re as _re
            raw_desc = _re.sub(
                r"\s*\bvia\s+nexvora(?:\s+digital)?(?:\s+shop)?(?:\s+api)?\b",
                "",
                raw_desc,
                flags=_re.IGNORECASE,
            ).strip()
            raw_desc = _re.sub(r"\s{2,}", " ", raw_desc).replace(" .", ".")

            supplier_desc = raw_desc.strip()
            if not supplier_desc or supplier_desc in ("⚡", "⚡️"):
                supplier_desc = f"• Layanan resmi {name} ({duration or 'Original'})\n• Data kredensial / akun dikirim otomatis instan"

            description = supplier_desc

            # Preserve existing our_price, name, and enabled status if product already exists
            existing = await db.get_product_by_supplier_item("nexvora", slug)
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

                enabled = resolve_synced_product_enabled(existing, name, stock)
            else:
                our_price = max(round(supplier_price * 1.50, 2), round(supplier_price + 0.30, 2))
                price_from = our_price
                is_custom_price = False
                is_custom_name = False
                enabled = resolve_synced_product_enabled(None, name, stock)

            product = Product(
                name=name,
                emoji=emoji,
                duration=duration,
                category=category,
                supplier_id="nexvora",
                supplier_product_id=slug,
                supplier_price=supplier_price,
                our_price=our_price,
                stock=stock,
                price_from=price_from,
                description=description,
                supplier_description=supplier_desc,
                enabled=enabled,
                is_custom_price=is_custom_price,
                is_custom_name=is_custom_name,
            )
            await db.upsert_product(product)
            synced_count += 1

        # Mark discontinued / orphaned products from nexvora as out of stock & orphaned
        if valid_slugs:
            try:
                cnt = await db.mark_orphaned_products("nexvora", valid_slugs)
                if cnt > 0:
                    logger.info(f"Marked {cnt} orphaned products for nexvora that are no longer in API")
            except Exception as ne:
                logger.warning(f"Error marking orphaned Nexvora products: {ne}")

        logger.info(f"Nexvora catalog synced: {synced_count} products.")
        return synced_count

