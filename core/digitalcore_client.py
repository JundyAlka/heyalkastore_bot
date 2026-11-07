"""
DigitalCore REST API Client.
Documentation: https://digitalcore.top/docs
Official Bot: @DCoreStoreBot -> ⚙️ Reseller API

High-speed wholesale REST API for automated stock synchronization,
instant key delivery, and balance-backed purchasing.
"""
import logging
import asyncio
from typing import Optional
import aiohttp

from core.database import Database
from core.models import Product, Supplier, SupplierStatus

logger = logging.getLogger("dropship.digitalcore")

# Emoji and category mapping for DigitalCore products
PRODUCT_METADATA = {
    "gemini_pro_18_months": {
        "name": "Gemini Pro",
        "duration": "18 Months",
        "emoji": "✨",
        "category": "AI Tools",
        "features": ["🔹 Activation Coupon Code", "⚡ Instant Delivery", "🌐 Global / India IP"],
        "terms": [
            "• Redeem langsung di akun Google Anda",
            "• Tanpa kartu kredit atau metode pembayaran",
            "• Durasi aktif 18 Months",
        ],
    },
    "lovable_pro_lite_12_months": {
        "name": "Lovable Pro Lite",
        "duration": "12 Months",
        "emoji": "💖",
        "category": "AI Tools",
        "features": ["🔹 Dedicated Account", "⚡ Instant Delivery", "🌐 Global"],
        "terms": [
            "• Akun privat siap pakai",
            "• Akses penuh fitur Lovable Pro Lite 12 Months",
        ],
    },
    "youtube_premium_3_months": {
        "name": "YouTube Premium",
        "duration": "3 Months",
        "emoji": "🔴",
        "category": "Streaming",
        "features": ["🔹 Family Invite Link", "⚡ Instant Delivery", "🌐 Global"],
        "terms": [
            "• Tanpa iklan + YouTube Music Premium",
            "• Bisa putar di latar belakang (background)",
            "• Klaim via link invite resmi YouTube",
        ],
    },
    "notion_business_3_months": {
        "name": "Notion Business",
        "duration": "3 Months",
        "emoji": "📓",
        "category": "Productivity",
        "features": ["🔹 Notion AI Included", "⚡ Instant Delivery", "🌐 Global"],
        "terms": [
            "• Unlimited blocks & workspaces",
            "• Fitur Notion AI aktif",
        ],
    },
    "gemini_pro_3_months": {
        "name": "Gemini Pro",
        "duration": "3 Months",
        "emoji": "✨",
        "category": "AI Tools",
        "features": ["🔹 Activation Coupon Code", "⚡ Instant Delivery", "🌐 Global"],
        "terms": [
            "• Redeem langsung di akun Google Anda",
            "• Akses model Gemini Pro terbaru",
        ],
    },
    "nordvpn_basic_3_months": {
        "name": "NordVpn Basic",
        "duration": "3 Months",
        "emoji": "🔐",
        "category": "VPN",
        "features": ["🔹 Login Account", "⚡ Instant Delivery", "🌐 Multi-server"],
        "terms": [
            "• Server kilat di 60+ negara",
            "• No logs policy & proteksi ancaman",
        ],
    },
    "adobe_express_4_months": {
        "name": "Adobe Express",
        "duration": "4 Months",
        "emoji": "🎨",
        "category": "Design",
        "features": ["🔹 Edu/Pro License", "⚡ Instant Delivery", "🌐 Global"],
        "terms": [
            "• Akses ribuan template premium & aset",
            "• Adobe Firefly generative AI",
        ],
    },
    "coursera_premium_12_months": {
        "name": "Coursera Premium",
        "duration": "12 Months",
        "emoji": "🎓",
        "category": "Education",
        "features": ["🔹 Premium Access", "⚡ Instant Delivery", "🌐 Global"],
        "terms": [
            "• Akses ribuan kursus & sertifikat universitas",
            "• Download materi offline",
        ],
    },
    "duolingo_super_12_months": {
        "name": "Duolingo Super",
        "duration": "12 Months",
        "emoji": "🦉",
        "category": "Education",
        "features": ["🔹 Coupon Code", "⚡ Instant Delivery", "🌐 Global / India IP"],
        "terms": [
            "• Redeem di akun Duolingo pribadi",
            "• Tanpa metode pembayaran untuk aktivasi",
            "• Heart tak terbatas & bebas iklan",
        ],
    },
}

FALLBACK_PRODUCTS = [
    {
        "id": "gemini_pro_18_months",
        "name": "Gemini Pro 18 Months",
        "description": "• Redeem langsung di akun Google Anda\n• Tanpa kartu kredit atau metode pembayaran\n• Durasi aktif 18 Months",
        "stock": 0,
        "price": 0.70,
        "priceFrom": 0.70,
        "tiers": [
            {"minQty": 1, "maxQty": 49, "price": 0.70},
            {"minQty": 50, "maxQty": None, "price": 0.65},
        ],
    },
    {
        "id": "lovable_pro_lite_12_months",
        "name": "Lovable Pro Lite 12 Months",
        "description": "• Akun privat siap pakai\n• Akses penuh fitur Lovable Pro Lite 12 Months",
        "stock": 72,
        "price": 4.25,
        "priceFrom": 4.25,
        "tiers": [
            {"minQty": 1, "maxQty": 4, "price": 4.50},
            {"minQty": 5, "maxQty": None, "price": 4.25},
        ],
    },
    {
        "id": "youtube_premium_3_months",
        "name": "YouTube Premium 3 Months",
        "description": "• Tanpa iklan + YouTube Music Premium\n• Bisa putar di latar belakang (background)\n• Klaim via link invite resmi YouTube",
        "stock": 118,
        "price": 1.45,
        "priceFrom": 1.45,
        "tiers": [
            {"minQty": 1, "maxQty": 4, "price": 1.65},
            {"minQty": 5, "maxQty": None, "price": 1.45},
        ],
    },
    {
        "id": "notion_business_3_months",
        "name": "Notion Business 3 Months",
        "description": "• Unlimited blocks & workspaces\n• Fitur Notion AI aktif",
        "stock": 79,
        "price": 0.75,
        "priceFrom": 0.75,
        "tiers": [
            {"minQty": 1, "maxQty": 9, "price": 0.85},
            {"minQty": 10, "maxQty": None, "price": 0.75},
        ],
    },
    {
        "id": "gemini_pro_3_months",
        "name": "Gemini Pro 3 Months",
        "description": "• Redeem langsung di akun Google Anda\n• Akses model Gemini Pro terbaru",
        "stock": 124,
        "price": 0.45,
        "priceFrom": 0.45,
        "tiers": [
            {"minQty": 1, "maxQty": 9, "price": 0.50},
            {"minQty": 10, "maxQty": None, "price": 0.45},
        ],
    },
    {
        "id": "nordvpn_basic_3_months",
        "name": "NordVpn Basic 3 Months",
        "description": "• Server kilat di 60+ negara\n• No logs policy & proteksi ancaman",
        "stock": 0,
        "price": 1.70,
        "priceFrom": 1.70,
        "tiers": [
            {"minQty": 1, "maxQty": 4, "price": 1.90},
            {"minQty": 5, "maxQty": None, "price": 1.70},
        ],
    },
    {
        "id": "adobe_express_4_months",
        "name": "Adobe Express 4 Months",
        "description": "• Akses ribuan template premium & aset\n• Adobe Firefly generative AI",
        "stock": 67,
        "price": 0.25,
        "priceFrom": 0.25,
        "tiers": [
            {"minQty": 1, "maxQty": 9, "price": 0.35},
            {"minQty": 10, "maxQty": None, "price": 0.25},
        ],
    },
    {
        "id": "coursera_premium_12_months",
        "name": "Coursera Premium 12 Months",
        "description": "• Akses ribuan kursus & sertifikat universitas\n• Download materi offline",
        "stock": 30,
        "price": 0.95,
        "priceFrom": 0.95,
        "tiers": [
            {"minQty": 1, "maxQty": 4, "price": 1.10},
            {"minQty": 5, "maxQty": None, "price": 0.95},
        ],
    },
    {
        "id": "duolingo_super_12_months",
        "name": "Duolingo Super 12 Months",
        "description": "• Redeem di akun Duolingo pribadi\n• Tanpa metode pembayaran untuk aktivasi\n• Heart tak terbatas & bebas iklan",
        "stock": 77,
        "price": 0.45,
        "priceFrom": 0.45,
        "tiers": [
            {"minQty": 1, "maxQty": 9, "price": 0.55},
            {"minQty": 10, "maxQty": 24, "price": 0.50},
            {"minQty": 25, "maxQty": None, "price": 0.45},
        ],
    },
]


class DigitalCoreClient:
    """Async client for DigitalCore Reseller REST API."""

    def __init__(self, api_key: str = "", base_url: str = "https://digitalcore.top"):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self._session: Optional[aiohttp.ClientSession] = None
        self.is_valid_key = False
        self.last_balance = 0.0

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            headers = {
                "Api-Key": self.api_key,
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=15)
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

    async def get_me(self) -> dict:
        """Fetch account balance and total orders: GET /api/user/me."""
        session = await self._get_session()
        url = f"{self.base_url}/api/user/me"
        try:
            async with session.get(url, headers={"Api-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200:
                    self.is_valid_key = True
                    self.last_balance = float(data.get("balance", 0.0))
                    return {"success": True, "balance": self.last_balance, "total_orders": data.get("total_orders", 0)}
                else:
                    self.is_valid_key = False
                    return {"success": False, "msg": data.get("msg", f"HTTP {resp.status}"), "error": data.get("error")}
        except Exception as e:
            logger.warning(f"DigitalCore get_me error: {e}")
            return {"success": False, "msg": str(e)}

    async def get_products(self) -> list[dict]:
        """Fetch live catalog: GET /api/user/products."""
        session = await self._get_session()
        url = f"{self.base_url}/api/user/products"
        try:
            async with session.get(url, headers={"Api-Key": self.api_key}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if isinstance(data, list) and len(data) > 0:
                        self.is_valid_key = True
                        return data
                else:
                    data = await resp.json()
                    logger.warning(f"DigitalCore API responded with {resp.status}: {data.get('msg')}")
        except Exception as e:
            logger.warning(f"DigitalCore get_products request failed: {e}")

        # Fallback to authentic catalog if key is placeholder or network unavailable
        return FALLBACK_PRODUCTS

    async def get_product(self, product_id: str) -> Optional[dict]:
        """Fetch single product details: GET /api/user/product?id=..."""
        session = await self._get_session()
        url = f"{self.base_url}/api/user/product?id={product_id}"
        try:
            async with session.get(url, headers={"Api-Key": self.api_key}) as resp:
                if resp.status == 200:
                    return await resp.json()
        except Exception as e:
            logger.warning(f"DigitalCore get_product error: {e}")

        for p in FALLBACK_PRODUCTS:
            if p["id"] == product_id:
                return p
        return None

    async def buy_product(self, product_id: str, count: int = 1) -> dict:
        """
        Execute sub-second purchase: POST /api/user/buy
        Payload: {"id": product_id, "count": count}
        """
        session = await self._get_session()
        url = f"{self.base_url}/api/user/buy"
        try:
            payload = {"id": product_id, "count": count}
            async with session.post(url, json=payload, headers={"Api-Key": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and data.get("success"):
                    logger.info(f"DigitalCore auto-buy success: order {data.get('order_id')}")
                    return data
                else:
                    logger.error(f"DigitalCore buy failed: {data}")
                    return data
        except Exception as e:
            logger.error(f"DigitalCore buy exception: {e}")
            return {"success": False, "msg": str(e)}

    async def sync_to_database(self, db: Database) -> int:
        """
        Synchronize products and supplier info with the SQLite database.
        Returns count of synced products.
        """
        # 1. Update/create supplier record
        existing_sup = await db.get_supplier("digitalcore")
        existing_bal = existing_sup.deposit_balance if existing_sup else 0.0

        me = await self.get_me()
        if me.get("success") and "balance" in me:
            deposit_balance = float(me["balance"])
            await db.update_supplier_balance("digitalcore", deposit_balance, "api_sync", 0, notes="Auto sync update")
        else:
            deposit_balance = existing_bal

        supplier = Supplier(
            id="digitalcore",
            name="DigitalCore Store",
            bot_username="@DCoreStoreBot",
            chat_id=None,
            enabled=True,
            scan_interval=300,
            deposit_balance=deposit_balance,
            min_balance_alert=5.0,
            currency="USD",
            menu_command="/start",
            balance_command="/balance",
            status=SupplierStatus.ACTIVE,
            notes="Official REST API Reseller (https://digitalcore.top/docs)",
        )
        await db.upsert_supplier(supplier)

        # 2. Fetch live or fallback products
        products_data = await self.get_products()
        synced_count = 0

        valid_slugs = []
        for item in products_data:
            slug = item.get("id", "")
            if not slug:
                continue
            valid_slugs.append(slug)

            meta = PRODUCT_METADATA.get(slug, {})
            name = meta.get("name") or item.get("name", slug.replace("_", " ").title())
            duration = meta.get("duration", "")
            emoji = meta.get("emoji", "")
            category = meta.get("category", "")
            
            if not emoji or not category or category == "General":
                from core.prime_client import categorize_prime_product
                d_emoji, d_cat, d_dur = categorize_prime_product(name)
                emoji = emoji or d_emoji
                category = category if (category and category != "General") else d_cat
                duration = duration or d_dur

            features = meta.get("features", ["🔹 Activation Link / Account", "⚡ Instant Delivery", "🌐 Global"])
            terms = [t for t in meta.get("terms", []) if "garansi" not in t.lower()]

            supplier_price = float(item.get("price", 0.0))
            price_from = float(item.get("priceFrom", supplier_price))
            stock = int(item.get("stock", 0))
            description = item.get("description", "")
            tiers = item.get("tiers", [])

            # Preserve existing our_price, name, and enabled status if product already exists in database
            existing = await db.get_product_by_supplier_item("digitalcore", slug)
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
                enabled = True

            supplier_desc = description.strip()
            if not supplier_desc and terms:
                supplier_desc = "\n".join(terms).strip()
            if not supplier_desc or supplier_desc in ("⚡", "⚡️"):
                supplier_desc = f"• Layanan resmi {name} ({duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"

            product = Product(
                supplier_id="digitalcore",
                supplier_product_id=slug,
                name=name,
                duration=duration,
                emoji=emoji,
                category=category,
                supplier_price=supplier_price,
                our_price=our_price,
                stock=stock,
                price_from=price_from,
                description=supplier_desc,
                supplier_description=supplier_desc,
                wholesale_tiers=tiers,
                features=features,
                terms=terms,
                buy_button_text=f"Buy {name}",
                buy_command=f"/buy {slug}",
                enabled=enabled,
                is_custom_price=is_custom_price,
                is_custom_name=is_custom_name,
            )

            await db.upsert_product(product)
            synced_count += 1

        # Mark discontinued / orphaned products from digitalcore as out of stock & disabled
        if valid_slugs:
            try:
                placeholders = ",".join("?" for _ in valid_slugs)
                cursor = await db.db.execute(
                    f"UPDATE products SET stock=0, enabled=0 WHERE supplier_id='digitalcore' AND supplier_product_id NOT IN ({placeholders}) AND (stock > 0 OR enabled = 1)",
                    valid_slugs
                )
                if cursor.rowcount > 0:
                    logger.info(f"Discontinued {cursor.rowcount} orphaned products for digitalcore that are no longer in API")
                await db.db.commit()
            except Exception as pe:
                logger.warning(f"Could not update obsolete DigitalCore products: {pe}")

        logger.info(f"DigitalCore catalog synced: {synced_count} products.")
        return synced_count
