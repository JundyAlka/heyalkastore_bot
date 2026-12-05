"""
Nanolaroma (Hoa Store / Truong Dang Store) Reseller REST API v1 Client.
Documentation: https://nanolaroma.com/api/docs
Base URL: https://nanolaroma.com/api/v1

Automated Reseller REST API for live product/stock synchronization,
VND wallet balance tracking, instant/queued order purchasing, and HMAC webhooks.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import time
from typing import Optional
import aiohttp

from core.currency import get_usd_to_vnd_rate, vnd_to_usd
from core.database import Database, resolve_synced_product_enabled
from core.models import Product, Supplier, SupplierStatus
from bots.common.translator import async_normalize_foreign_product_name, normalize_foreign_product_name

logger = logging.getLogger("dropship.nanolaroma")


def _normalize_vn_duration(name: str) -> str:
    """Extract normalized English duration label from Vietnamese/English product titles."""
    n = (name or "").lower()
    if any(k in n for k in ("vĩnh viễn", "vinh vien", "lifetime", "permanen")):
        return "Lifetime"

    m_yr = re.search(r"(\d+)\s*(?:năm|nam|years?|yrs?|yr|y)\b", n, re.IGNORECASE)
    if m_yr:
        val = int(m_yr.group(1))
        return "1 Year" if val == 1 else f"{val} Years"

    m_mo = re.search(r"(\d+)\s*(?:tháng|thang|months?|mos?|m)\b", n, re.IGNORECASE)
    if m_mo:
        val = int(m_mo.group(1))
        return "1 Month" if val == 1 else f"{val} Months"

    m_da = re.search(r"(\d+)\s*(?:ngày|ngay|days?|d)\b", n, re.IGNORECASE)
    if m_da:
        val = int(m_da.group(1))
        return "1 Day" if val == 1 else f"{val} Days"

    return "Full Term"


def categorize_nanolaroma_product(name: str, category_name: str = "") -> tuple[str, str, str]:
    """
    Deduce brand emoji, store category, and normalized duration from Nanolaroma product name/category.
    """
    n = (name or "").lower()
    c = (category_name or "").lower()

    # 1. API & Tokens
    if "api" in n or "token" in n:
        emoji, cat = "⚡", "API & Tokens"
    # 2. AI Tools
    elif "chatgpt" in n or "gpt" in n or "openai" in n:
        emoji, cat = "🤖", "AI Tools"
    elif "claude" in n:
        emoji, cat = "🧠", "AI Tools"
    elif "gemini" in n:
        emoji, cat = "✨", "AI Tools"
    elif "lovable" in n:
        emoji, cat = "💖", "AI Tools"
    elif "perplexity" in n:
        emoji, cat = "🔍", "AI Tools"
    elif "elevenlabs" in n or "eleven" in n or "elenvenlabs" in n:
        emoji, cat = "🎙️", "AI Tools"
    elif "midjourney" in n:
        emoji, cat = "🎨", "AI Tools"
    elif "cursor" in n or "copilot" in n or "codex" in n:
        emoji, cat = "💻", "AI Tools"
    elif "grok" in n or "sora" in n or "runway" in n or "muse" in n:
        emoji, cat = "🤖", "AI Tools"
    # 3. Streaming & Entertainment
    elif "youtube" in n or "yt " in n:
        emoji, cat = "🔴", "Streaming"
    elif "netflix" in n:
        emoji, cat = "🍿", "Streaming"
    elif "spotify" in n:
        emoji, cat = "🎵", "Streaming"
    elif "disney" in n:
        emoji, cat = "🏰", "Streaming"
    elif any(k in n for k in ("prime video", "crunchyroll", "apple tv", "apple music", "tidal", "hbo")):
        emoji, cat = "🎬", "Streaming"
    # 4. Education & Languages
    elif "duolingo" in n:
        emoji, cat = "🦉", "Education"
    elif "elsa" in n:
        emoji, cat = "🗣️", "Education"
    elif any(k in n for k in ("coursera", "edx", "scribd", "udemy", "quizlet")):
        emoji, cat = "🎓", "Education"
    # 5. Design & Creative
    elif "canva" in n:
        emoji, cat = "🎨", "Design"
    elif "capcut" in n or "meitu" in n:
        emoji, cat = "🎬", "Design"
    elif "figma" in n:
        emoji, cat = "📐", "Design"
    elif "adobe" in n or "photoshop" in n:
        emoji, cat = "🖌️", "Design"
    # 6. Productivity & Office
    elif "notion" in n:
        emoji, cat = "📓", "Productivity"
    elif "grammarly" in n:
        emoji, cat = "✍️", "Productivity"
    elif any(k in n for k in ("office", "microsoft", "microsotf", "ms 365", "ms365", "windows")):
        emoji, cat = "💼", "Productivity"
    elif any(k in n for k in ("mail", "outlook", "gmail")):
        emoji, cat = "📧", "Productivity"
    elif any(k in n for k in ("facebook", "facebbook", "zoom", "linkedin", "telegram", "google drive", "icloud")):
        emoji, cat = "💼", "Productivity"
    # 7. VPN & Security
    elif any(k in n for k in ("vpn", "nord", "express", "surfshark", "hma", "1.1.1.1", "warp")):
        emoji, cat = "🔐", "VPN"
    # Fallback to upstream Vietnamese/English category name
    elif any(k in c for k in ("ai", "trí tuệ")):
        emoji, cat = "🤖", "AI Tools"
    elif any(k in c for k in ("giải trí", "streaming", "nhạc", "phim")):
        emoji, cat = "🍿", "Streaming"
    elif any(k in c for k in ("thiết kế", "design", "đồ họa")):
        emoji, cat = "🎨", "Design"
    elif any(k in c for k in ("học tập", "education", "giáo dục")):
        emoji, cat = "🎓", "Education"
    elif "vpn" in c or "bảo mật" in c:
        emoji, cat = "🔐", "VPN"
    else:
        emoji, cat = "🌸", "Premium Digital"

    duration = _normalize_vn_duration(name)
    return emoji, cat, duration


def _clean_nanolaroma_name(raw_name: str) -> str:
    """Normalize Vietnamese duration words and typos into clean English store titles."""
    return normalize_foreign_product_name(raw_name)


def _clean_nanolaroma_description(raw_desc: str) -> str:
    """Clean upstream description: prefer English section if bilingual and strip shop references."""
    text = (raw_desc or "").strip()
    if not text:
        return ""
    # If bilingual separated by long dashes (---...), take the English section when readable
    parts = re.split(r"\n-{6,}\n", text)
    if len(parts) >= 2 and any(w in parts[-1].lower() for w in ("format", "warranty", "account", "access", "duration", "features", "credit")):
        text = parts[-1].strip()
    # Strip upstream Telegram/shop mentions without altering technical instructions
    text = re.sub(r"(?i)\bvia\s+nanolaroma\b", "", text)
    text = re.sub(r"(?i)\bđể\s+shop\s+có\s+thể\b", "agar garansi tetap berlaku", text)
    lines = [l.rstrip() for l in text.splitlines() if l.strip()]
    return "\n".join(lines[:14]).strip()


class NanolaromaClient:
    """REST API v1 Client for Nanolaroma (https://nanolaroma.com/api/v1)."""

    def __init__(self, api_key: str = "", base_url: str = "https://nanolaroma.com/api/v1"):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or "https://nanolaroma.com/api/v1").rstrip("/")
        self._session: Optional[aiohttp.ClientSession] = None
        self.is_valid_key = False
        self.last_balance_usd = 0.0
        self.last_balance_vnd = 0.0
        self._balance_cache_ts = 0.0
        self._cached_balance_res: Optional[dict] = None
        self._auth_blocked_until = 0.0

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            headers = {
                "X-API-KEY": self.api_key,
                "User-Agent": "HeyAlkStore/1.0 DropshipEngine",
                "Accept": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=20)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    def update_key(self, new_key: str):
        """Update API key, clear auth backoff/cache, and reset active HTTP session."""
        self.api_key = (new_key or "").strip()
        self.is_valid_key = False
        self._balance_cache_ts = 0.0
        self._cached_balance_res = None
        self._auth_blocked_until = 0.0
        if self._session and not self._session.closed:
            try:
                asyncio.create_task(self._session.close())
            except RuntimeError:
                pass
        self._session = None

    def _record_403_backoff(self, err_msg: str):
        """Pause upstream polling briefly after 403 invalid_api_key / IP lockout to avoid extending lockouts."""
        m = re.search(r"(\d+)\s*(?:giây|seconds?|s)\b", err_msg or "", re.IGNORECASE)
        wait_sec = min(900, max(60, int(m.group(1)) + 5)) if m else 300
        self._auth_blocked_until = time.time() + wait_sec

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    @staticmethod
    def verify_webhook_signature(secret: str, timestamp: str, raw_body: bytes, signature_header: str) -> bool:
        """Verify Nanolaroma HMAC-SHA256 webhook signature (Section 08 of API docs)."""
        if not secret or not signature_header:
            return False
        payload = f"{timestamp}.{raw_body.decode('utf-8', errors='ignore')}".encode("utf-8")
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header.strip())

    async def get_system(self) -> dict:
        """Public gateway health check: GET /system."""
        session = await self._get_session()
        url = f"{self.base_url}/system"
        try:
            async with session.get(url) as resp:
                data = await resp.json()
                return data if isinstance(data, dict) else {"status": False}
        except Exception as e:
            logger.warning(f"Nanolaroma get_system error: {e}")
            return {"status": False, "error": str(e)}

    async def get_balance(self, db=None, force: bool = False) -> dict:
        """
        Fetch reseller account profile & wallet balance in VND: GET /profile.
        Caches results for 60s (unless force=True) and respects 403 backoff so dashboard polling
        cannot trigger Nanolaroma's 8-attempt IP auth lockout.
        """
        if not self.api_key:
            return {"success": False, "error": "No API key configured"}

        now = time.time()
        if not force and self._cached_balance_res and (now - self._balance_cache_ts < 60.0):
            return self._cached_balance_res
        if now < self._auth_blocked_until and self._cached_balance_res:
            return self._cached_balance_res

        session = await self._get_session()
        url = f"{self.base_url}/profile"
        try:
            async with session.get(url, headers={"X-API-KEY": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and (data.get("status") or data.get("success")):
                    self.is_valid_key = True
                    self._auth_blocked_until = 0.0
                    info = data.get("data") or {}
                    bal_vnd = float(info.get("balance", 0) or 0)
                    vnd_rate = await get_usd_to_vnd_rate(db)
                    bal_usd = vnd_to_usd(bal_vnd, vnd_rate) if bal_vnd > 0 else 0.0
                    self.last_balance_vnd = bal_vnd
                    self.last_balance_usd = bal_usd
                    res = {
                        "success": True,
                        "balance": bal_usd,
                        "balance_vnd": bal_vnd,
                        "currency": "VND",
                        "username": info.get("username", ""),
                        "first_name": info.get("first_name", ""),
                        "total_spent_vnd": float(info.get("total_spent", 0) or 0),
                        "low_balance_threshold_vnd": float(info.get("low_balance_threshold", 50000) or 50000),
                        "is_low_balance": bool(info.get("is_low_balance", False)),
                    }
                    self._cached_balance_res = res
                    self._balance_cache_ts = now
                    return res
                self.is_valid_key = False
                err_msg = data.get("message") or data.get("error_code") or f"HTTP {resp.status}"
                if resp.status == 403:
                    self._record_403_backoff(err_msg)
                res = {"success": False, "error": err_msg, "error_code": data.get("error_code")}
                self._cached_balance_res = res
                self._balance_cache_ts = now
                return res
        except Exception as e:
            logger.warning(f"Nanolaroma get_balance error: {e}")
            return {"success": False, "error": str(e)}

    async def get_products(self) -> list[dict]:
        """Fetch live reseller catalog & prices: GET /products."""
        if not self.api_key:
            return []
        if time.time() < self._auth_blocked_until:
            return []

        session = await self._get_session()
        url = f"{self.base_url}/products"
        try:
            async with session.get(url, headers={"X-API-KEY": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and (data.get("status") or data.get("success")):
                    self.is_valid_key = True
                    self._auth_blocked_until = 0.0
                    items = data.get("data")
                    return items if isinstance(items, list) else []
                err_msg = data.get("message") or str(data)
                if resp.status == 403:
                    self._record_403_backoff(err_msg)
                logger.warning(f"Nanolaroma get_products returned {resp.status}: {data}")
                return []
        except Exception as e:
            logger.warning(f"Nanolaroma get_products request failed: {e}")
            return []

    async def get_stock(self, product_id: str) -> Optional[dict]:
        """Check live stock & price for a single product: GET /stock?product_id=..."""
        if not self.api_key:
            return None
        session = await self._get_session()
        url = f"{self.base_url}/stock"
        try:
            async with session.get(url, params={"product_id": product_id}, headers={"X-API-KEY": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and (data.get("status") or data.get("success")):
                    return data.get("data")
        except Exception as e:
            logger.warning(f"Nanolaroma get_stock error: {e}")
        return None

    async def get_order(self, order_code: str) -> Optional[dict]:
        """Fetch order status & delivered accounts: GET /order?code=..."""
        if not self.api_key:
            return None
        session = await self._get_session()
        url = f"{self.base_url}/order"
        try:
            async with session.get(url, params={"code": order_code}, headers={"X-API-KEY": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and (data.get("status") or data.get("success")):
                    return data.get("data")
        except Exception as e:
            logger.warning(f"Nanolaroma get_order error: {e}")
        return None

    async def get_orders(self, page: int = 1, limit: int = 20) -> list[dict]:
        """Fetch paginated order history: GET /orders."""
        if not self.api_key:
            return []
        session = await self._get_session()
        url = f"{self.base_url}/orders"
        try:
            async with session.get(url, params={"page": page, "limit": limit}, headers={"X-API-KEY": self.api_key}) as resp:
                data = await resp.json()
                if resp.status == 200 and (data.get("status") or data.get("success")):
                    return (data.get("data") or {}).get("orders", [])
        except Exception as e:
            logger.warning(f"Nanolaroma get_orders error: {e}")
        return []

    async def create_order(
        self,
        product_id: str,
        quantity: int = 1,
        ref_id: str = "",
        customer_email: str = "",
        note: str = "",
        webhook_url: str = "",
    ) -> dict:
        """
        Purchase automatically from VND wallet: POST /buy.
        Supports STANDARD (instant COMPLETED + raw_accounts) and OWNER/FAMILY (PROCESSING + webhook/poll).
        """
        if not self.api_key:
            return {"success": False, "error": "No API key configured for Nanolaroma"}

        session = await self._get_session()
        url = f"{self.base_url}/buy"
        payload: dict = {
            "product_id": str(product_id),
            "qty": max(1, min(50, int(quantity))),
        }
        if ref_id:
            payload["ref_id"] = ref_id
        if customer_email:
            payload["customer_email"] = customer_email
        if note:
            payload["note"] = note
        if webhook_url and webhook_url.startswith("https://"):
            payload["webhook_url"] = webhook_url

        headers = {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }
        if ref_id:
            headers["X-Idempotency-Key"] = ref_id

        try:
            async with session.post(url, json=payload, headers=headers) as resp:
                data = await resp.json()
                if resp.status in (200, 201) and (data.get("status") or data.get("success")):
                    info = data.get("data") or {}
                    order_status = str(info.get("status", "COMPLETED")).upper()
                    raw_accounts = info.get("raw_accounts") or []
                    raw_text = (info.get("raw_text") or "").strip()
                    if not raw_accounts and raw_text:
                        raw_accounts = [line.strip() for line in raw_text.splitlines() if line.strip()]
                    return {
                        "success": True,
                        "order_id": info.get("order_id"),
                        "order_code": info.get("order_code") or info.get("code"),
                        "order_status": order_status,
                        "raw_accounts": raw_accounts,
                        "raw_text": raw_text,
                        "balance_remaining_vnd": info.get("balance_remaining"),
                        "data": info,
                    }
                err_msg = data.get("message") or data.get("error_code") or f"HTTP {resp.status}"
                logger.error(f"Nanolaroma buy failed ({resp.status}): {err_msg}")
                return {"success": False, "error": err_msg, "error_code": data.get("error_code"), **data}
        except Exception as e:
            logger.error(f"Nanolaroma order exception: {e}")
            return {"success": False, "error": str(e)}

    async def sync_to_database(self, db: Database) -> int:
        """
        Synchronize Nanolaroma supplier record, VND->USD balance, and catalog products to SQLite.
        """
        if not self.api_key:
            db_key = await db.get_setting("nanolaroma_api_key", "")
            if db_key:
                self.api_key = db_key.strip()

        existing_sup = await db.get_supplier("nanolaroma")
        existing_bal = existing_sup.deposit_balance if existing_sup else 0.0
        vnd_rate = await get_usd_to_vnd_rate(db)
        min_alert_usd = vnd_to_usd(50000, vnd_rate)

        bal_res = await self.get_balance(db=db, force=True) if self.api_key else {"success": False}
        if bal_res.get("success") and "balance" in bal_res:
            deposit_balance = float(bal_res["balance"])
            min_vnd = float(bal_res.get("low_balance_threshold_vnd", 50000) or 50000)
            min_alert_usd = vnd_to_usd(min_vnd, vnd_rate)
            await db.update_supplier_balance(
                "nanolaroma",
                deposit_balance,
                "api_sync",
                0,
                notes=f"Auto sync update ({int(bal_res.get('balance_vnd', 0)):,} VND)",
            )
            sup_status = SupplierStatus.LOW_BALANCE if deposit_balance < min_alert_usd else SupplierStatus.ACTIVE
        else:
            deposit_balance = existing_bal
            sup_status = SupplierStatus.LOW_BALANCE if deposit_balance < min_alert_usd else SupplierStatus.ACTIVE

        supplier = Supplier(
            id="nanolaroma",
            name="Nanolaroma Store",
            bot_username="@HoaStore_bot",
            chat_id=None,
            enabled=True,
            scan_interval=300,
            deposit_balance=deposit_balance,
            min_balance_alert=min_alert_usd,
            currency="VND",
            menu_command="/start",
            balance_command="/profile",
            status=sup_status,
            notes="Official Reseller REST API v1 (https://nanolaroma.com/api/docs)",
        )
        await db.upsert_supplier(supplier)

        if not self.api_key:
            logger.info("Nanolaroma API key not configured yet. Registered supplier with 0 products.")
            return 0

        products_data = await self.get_products()
        if not products_data:
            logger.warning("Nanolaroma sync returned 0 products (check API key / gateway response).")
            return 0

        synced_count = 0
        valid_ids = []

        for item in products_data:
            prod_id_raw = str(item.get("id") or item.get("sku") or "").strip()
            if not prod_id_raw:
                continue

            sku = str(item.get("sku") or "").strip()
            product_type = str(item.get("product_type") or "STANDARD").upper()
            require_email = bool(item.get("require_email", False))
            warranty_days = int(item.get("warranty_days") or 0)

            # Docs section 05: buff_muse_ai is only supported via Telegram Bot, not /buy API
            if "buff_muse_ai" in prod_id_raw.lower() or "buff_muse_ai" in sku.lower():
                continue

            valid_ids.append(prod_id_raw)
            raw_name = (item.get("name") or "").strip()
            name = await async_normalize_foreign_product_name(raw_name, use_web_fallback=True)

            # Price in VND (prefer ctv_price when available)
            price_vnd = float(item.get("ctv_price") or item.get("price") or item.get("regular_price") or 0)
            supplier_price = vnd_to_usd(price_vnd, vnd_rate)
            stock = int(item.get("stock", 0) or 0)

            cat_obj = item.get("category")
            sup_cat_name = cat_obj.get("name", "") if isinstance(cat_obj, dict) else str(cat_obj or "")
            emoji, category, duration = categorize_nanolaroma_product(raw_name, sup_cat_name)

            raw_desc = _clean_nanolaroma_description(item.get("description") or "")
            if raw_desc:
                supplier_desc = raw_desc
            else:
                delivery_type_note = (
                    "• Aktivasi via email / invite resmi (OWNER/FAMILY)"
                    if (require_email or product_type in ("OWNER", "FAMILY"))
                    else "• Data kredensial / akun dikirim otomatis instan"
                )
                warranty_note = f"\n• Garansi {warranty_days} hari sesuai ketentuan" if warranty_days > 0 else ""
                supplier_desc = f"• Layanan resmi {name} ({duration or 'Original'})\n{delivery_type_note}{warranty_note}"
            description = supplier_desc

            meta_tiers = json.dumps({
                "currency": "VND",
                "price_vnd": int(round(price_vnd)),
                "sku": sku,
                "product_type": product_type,
                "require_email": require_email,
                "warranty_days": warranty_days,
            }, ensure_ascii=False)

            existing = await db.get_product_by_supplier_item("nanolaroma", prod_id_raw)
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

                if existing.emoji and existing.emoji not in ("📦", "🌸"):
                    emoji = existing.emoji

                if existing.category and existing.category not in ("General", "Premium Digital"):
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
                supplier_id="nanolaroma",
                supplier_product_id=prod_id_raw,
                supplier_price=supplier_price,
                our_price=our_price,
                stock=stock,
                price_from=price_from,
                wholesale_tiers=meta_tiers,
                description=description,
                supplier_description=supplier_desc,
                enabled=enabled,
                is_custom_price=is_custom_price,
                is_custom_name=is_custom_name,
            )
            await db.upsert_product(product)
            synced_count += 1

        if valid_ids:
            try:
                cnt = await db.mark_orphaned_products("nanolaroma", valid_ids)
                if cnt > 0:
                    logger.info(f"Marked {cnt} orphaned products for nanolaroma no longer in API")
            except Exception as ne:
                logger.warning(f"Error marking orphaned Nanolaroma products: {ne}")

        logger.info(f"Nanolaroma catalog synced: {synced_count} products (1 USD = {vnd_rate:,.0f} VND).")
        return synced_count
