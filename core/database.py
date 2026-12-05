"""
Database layer — SQLite with aiosqlite for async operations.
Handles all CRUD operations for products, orders, customers, etc.
"""
import aiosqlite
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

from core.models import (
    Product, Order, OrderStatus, Customer, Supplier,
    BalanceLog, StockSnapshot, SupplierStatus
)



def sort_catalog_products(prods: list[Product], preset: str = "stock_popular", custom_pins: list[int] = None, in_stock_first: bool = True) -> list[Product]:
    """
    Intelligent catalog sorting:
    1. Custom pinned items by admin ALWAYS maintain their exact pinned position, 
       REGARDLESS of whether stock is available or empty (stock == 0).
    2. Respects user presets:
       - 'stock_popular': Default beloved arrangement (Gemini, Spotify, Lovable, Claude API, Notion, Duolingo, ElevenLabs, DeepSeek)
       - 'page_segregated': Segregated categories:
           * Page 1 (Slot 1-10): AI Tools & Streaming Accounts (Gemini, Spotify, Lovable, Canva, Claude, Netflix, YouTube...)
           * Page 2 (Slot 11-20): API & Tokens (Claude API, ElevenLabs, DeepSeek/Kimi...)
           * Page 3+ (Slot 21+): Productivity, Education, Design, VPN, etc.
       - 'ai_hero': AI tools first (ChatGPT, Claude, Gemini, Canva, Lovable...)
       - 'streaming': Entertainment first (Spotify, Netflix, YouTube...)
       - 'custom': Preserves custom ordering
    3. For UNPINNED products, respects live in-stock availability (stock > 0 items appear first if in_stock_first=True).
    """
    custom_pins = custom_pins or []
    pin_map = {int(pid): i for i, pid in enumerate(custom_pins)}

    if preset == "page_segregated":
        # Segregated layout: Hal 1 (Top 10 AI & Streaming) | Hal 2 (Top 10 API & Tokens) | Hal 3+ (Lainnya)
        pinned = [p for p in prods if p.id in pin_map]
        pinned.sort(key=lambda p: pin_map[p.id])

        unpinned = [p for p in prods if p.id not in pin_map]

        def is_ai_stream(p: Product):
            n = (p.name or "").lower()
            c = (p.category or "").lower()
            if "api" in c or "token" in c or "api" in n or "token" in n or "elevenlabs" in n:
                return False
            return c in ("ai tools", "streaming") or "spotify" in n or "gemini" in n or "lovable" in n or "canva" in n or "netflix" in n or "youtube" in n

        def is_api_token(p: Product):
            n = (p.name or "").lower()
            c = (p.category or "").lower()
            return "api" in c or "token" in c or "api" in n or "token" in n or "elevenlabs" in n

        def rank_ai_stream(p: Product):
            n = (p.name or "").lower()
            has_stock = 0 if p.stock > 0 else 1
            sr = has_stock if in_stock_first else 0
            if "gemini pro" in n and "18" not in n: br = 1
            elif "spotify 3 month" in n or ("spotify" in n and ("link" in n or "redeem" in n)): br = 2
            elif "lovable" in n: br = 3
            elif "canva pro" in n: br = 4
            elif "claude pro" in n: br = 5
            elif "netflix" in n: br = 6
            elif "youtube" in n: br = 7
            elif "spotify" in n: br = 8
            elif "gemini" in n: br = 9
            elif "chatgpt" in n: br = 10
            else: br = 20
            return (sr, br, p.our_price)

        def rank_api_token(p: Product):
            n = (p.name or "").lower()
            has_stock = 0 if p.stock > 0 else 1
            sr = has_stock if in_stock_first else 0
            if "100$ api claude" in n or ("claude" in n and "api" in n and "test" not in n): br = 1
            elif "elevenlabs" in n: br = 2
            elif "deepseek" in n or "kimi" in n: br = 3
            elif "500$" in n: br = 4
            elif "10m" in n and "test" not in n: br = 5
            elif "50m" in n: br = 6
            elif "100m" in n: br = 7
            elif "test" in n: br = 50
            else: br = 15
            return (sr, br, p.our_price)

        def rank_others(p: Product):
            n = (p.name or "").lower()
            c = (p.category or "").lower()
            has_stock = 0 if p.stock > 0 else 1
            sr = has_stock if in_stock_first else 0
            if "notion" in n: br = 1
            elif "duolingo" in n: br = 2
            elif "adobe" in n: br = 3
            elif "capcut" in n: br = 4
            elif "autodesk" in n: br = 5
            elif c == "productivity": br = 10
            elif c == "education": br = 12
            elif c == "design": br = 14
            elif "vpn" in c: br = 18
            else: br = 25
            return (sr, br, p.our_price)

        ai_stream_prods = sorted([p for p in unpinned if is_ai_stream(p)], key=rank_ai_stream)
        api_token_prods = sorted([p for p in unpinned if is_api_token(p)], key=rank_api_token)
        other_prods = sorted([p for p in unpinned if not is_ai_stream(p) and not is_api_token(p)], key=rank_others)

        page1_count = max(0, 10 - len([p for p in pinned if pin_map[p.id] < 10]))
        page2_count = max(0, 10 - len([p for p in pinned if 10 <= pin_map[p.id] < 20]))

        page1_unpinned = ai_stream_prods[:page1_count]
        page2_unpinned = api_token_prods[:page2_count]
        rest_unpinned = ai_stream_prods[page1_count:] + api_token_prods[page2_count:] + other_prods

        ordered_unpinned = page1_unpinned + page2_unpinned + rest_unpinned

        # Merge pinned items back at their exact target indices
        res = []
        unpinned_iter = iter(ordered_unpinned)
        total_len = len(prods)
        for i in range(total_len):
            pin_match = [p for p in pinned if pin_map[p.id] == i]
            if pin_match:
                res.append(pin_match[0])
            else:
                try:
                    res.append(next(unpinned_iter))
                except StopIteration:
                    break
        # Append any overflow pinned items
        for p in pinned:
            if p not in res:
                res.append(p)
        return res

    def key_fn(p: Product):
        n = (p.name or "").lower()
        c = (p.category or "").lower()
        has_stock = 0 if p.stock > 0 else 1
        stock_rank = has_stock if in_stock_first else 0

        # Custom pinned items by admin: KEEP EXACT PINNED POSITION REGARDLESS OF STOCK!
        # Pinned products never move to the end when out of stock.
        if p.id in pin_map:
            return (0, pin_map[p.id], p.our_price)

        if preset == "ai_hero":
            if "chatgpt" in n or "chat gpt" in n: brand_rank = 1
            elif "100$ api claude" in n or "claude pro" in n: brand_rank = 2
            elif "gemini pro" in n and "18" not in n: brand_rank = 3
            elif "canva pro" in n: brand_rank = 4
            elif "lovable" in n: brand_rank = 5
            elif "elevenlabs" in n: brand_rank = 6
            elif "deepseek" in n or "kimi" in n: brand_rank = 7
            elif "spotify" in n: brand_rank = 8
            elif "youtube" in n or "netflix" in n: brand_rank = 9
            elif "notion" in n: brand_rank = 10
            elif "duolingo" in n: brand_rank = 11
            elif c == "ai tools": brand_rank = 17
            elif c == "streaming": brand_rank = 20
            else: brand_rank = 50
            return (1, stock_rank, brand_rank, p.our_price)

        elif preset == "streaming":
            if "spotify" in n: brand_rank = 1
            elif "netflix" in n: brand_rank = 2
            elif "youtube" in n: brand_rank = 3
            elif c == "streaming": brand_rank = 4
            elif "gemini pro" in n: brand_rank = 8
            else: brand_rank = 30
            return (1, stock_rank, brand_rank, p.our_price)

        else:
            # Default "stock_popular" (Gemini, Spotify, Lovable, Claude, Notion, Duolingo, ElevenLabs, DeepSeek)
            if "gemini pro" in n and "18" not in n: brand_rank = 1
            elif "spotify 3 month" in n or ("spotify" in n and ("link" in n or "redeem" in n)): brand_rank = 2
            elif "lovable" in n: brand_rank = 3
            elif "100$ api claude" in n or "claude pro" in n: brand_rank = 4
            elif "notion plus" in n or ("notion" in n and "12m" in n): brand_rank = 5
            elif "duolingo super" in n or ("duolingo" in n and "12m" in n): brand_rank = 6
            elif "elevenlabs" in n: brand_rank = 7
            elif "deepseek" in n or "kimi" in n: brand_rank = 8
            elif "spotify" in n: brand_rank = 9
            elif "gemini" in n: brand_rank = 10
            elif "chatgpt" in n or "chat gpt" in n: brand_rank = 11
            elif "canva" in n: brand_rank = 12
            elif "youtube" in n: brand_rank = 13
            elif "netflix" in n: brand_rank = 14
            elif c == "ai tools": brand_rank = 20
            elif c == "streaming": brand_rank = 25
            elif c == "design" or "adobe" in n: brand_rank = 30
            elif c == "productivity": brand_rank = 35
            elif c == "education": brand_rank = 40
            elif "vpn" in c: brand_rank = 45
            elif "api" in c: brand_rank = 50
            else: brand_rank = 60
            return (1, stock_rank, brand_rank, p.our_price)

    return sorted(prods, key=key_fn)


_VPN_KEYWORDS = ("vpn", "proxy", "v2ray", "trojan", "nord", "surfshark", "expressvpn", "avira", "hma", "proton")


def is_vpn_product(p: Product) -> bool:
    """Return True if product belongs in the VPN & Proxy tail section."""
    c = (getattr(p, "category", "") or "").lower()
    n = (getattr(p, "name", "") or "").lower()
    return ("vpn" in c) or any(kw in n for kw in _VPN_KEYWORDS)


def is_api_token_product(p: Product) -> bool:
    """Return True if product is an API key or Token pack (excluding creator voice plans)."""
    c = (getattr(p, "category", "") or "").lower()
    n = (getattr(p, "name", "") or "").lower()
    if "api" in c or "token" in c:
        return True
    words = set(re.findall(r"[a-z]+", n))
    return ("api" in words) or ("token" in words) or ("tokens" in words)


def resolve_synced_product_enabled(existing: Optional[Product], name: str, stock: int) -> bool:
    """Determine whether a product present in live supplier API should be enabled in store catalog."""
    n_low = (name or "").lower()
    if "test api" in n_low or "api test" in n_low:
        return False
    if not existing:
        return True
    reason = (getattr(existing, "auto_disabled_reason", "") or "").strip()
    if existing.enabled:
        return True
    # Only explicit manual hides and SmartRouter duplicates stay disabled
    if reason in ("manual", "smart_router"):
        return False
    # Recover previously orphaned or blank-reason items present in live supplier API
    return True


def _extract_brand_group(p: Product) -> tuple[int, int, str]:
    """Return (section_group, sub_order, brand_key) classifying product by use-case and brand.

    section_group:
      0 -> Consumer products starting on Page 2+:
           10..29 AI Accounts & Plans (ChatGPT, Gemini, Claude, Muse, Lovable, Grok, Copilot, ElevenLabs, etc.)
           30..39 Design & Video (Canva, CapCut, Adobe, Meitu, Alight Motion, Figma, Autodesk)
           40..49 Streaming & Entertainment (YouTube, Spotify, Netflix, Prime Video, Apple, Shahid)
           50..69 Office, Education, Mail & Social (MS365, Notion, iLovePDF, Zoom, Duolingo, Gmail, Telegram, Facebook)
      1 -> API & Tokens (trailing penultimate pages)
      2 -> VPN & Proxy (final trailing pages)
    """
    c = (p.category or "").lower()
    n = re.sub(r"<[^>]+>", " ", (p.name or "")).lower().strip()

    if is_vpn_product(p):
        if "nord" in n: sub = (1, "vpn_nordvpn")
        elif "surfshark" in n: sub = (2, "vpn_surfshark")
        elif "express" in n: sub = (3, "vpn_expressvpn")
        elif "proton" in n: sub = (4, "vpn_proton")
        elif "hma" in n: sub = (5, "vpn_hma")
        elif "avira" in n: sub = (6, "vpn_avira")
        elif "v2ray" in n or "trojan" in n: sub = (7, "vpn_v2ray")
        elif "proxy" in n: sub = (8, "vpn_proxy")
        else: sub = (9, f"vpn_{n[:16]}")
        return (2, sub[0], sub[1])

    if is_api_token_product(p):
        if "claude" in n: sub = (1, "api_claude")
        elif "codex" in n: sub = (2, "api_codex")
        elif "kimi" in n or "deepseek" in n: sub = (3, "api_kimi_deepseek")
        elif "eleven" in n: sub = (4, "api_elevenlabs")
        elif "muse" in n: sub = (5, "api_muse")
        else: sub = (6, f"api_{n[:16]}")
        return (1, sub[0], sub[1])

    # 1) AI Accounts & Plans FIRST on Page 2+ (grouped cleanly by brand)
    if c == "ai tools" or any(k in n for k in (
        "chatgpt", "gpt", "gemini", "google ai pro", "claude", "muse", "lovable",
        "perplexity", "preplexity", "grok", "cursor", "copilot", "eleven", "magic patterns", "elsa", "codex",
    )):
        if "chatgpt" in n or "gpt" in n: return (0, 10, "chatgpt")
        if "gemini" in n or "google ai pro" in n: return (0, 11, "gemini")
        if "muse" in n: return (0, 12, "muse_ai")
        if "claude" in n: return (0, 13, "claude")
        if "lovable" in n: return (0, 14, "lovable")
        if "perplexity" in n or "preplexity" in n: return (0, 15, "perplexity")
        if "grok" in n or "cursor" in n: return (0, 16, "grok_cursor")
        if "copilot" in n: return (0, 17, "copilot")
        if "eleven" in n: return (0, 18, "elevenlabs")
        if "magic patterns" in n: return (0, 19, "magic_patterns")
        if "elsa" in n: return (0, 20, "elsa")
        if "codex" in n: return (0, 21, "codex")
        return (0, 29, f"ai_{n[:16]}")

    # 2) Design, Video Editing, UI/UX & Engineering
    if c == "design" or any(k in n for k in ("canva", "capcut", "adobe", "meitu", "alight motion", "picsart", "figma", "miro", "framer", "autodesk")):
        if "canva" in n: return (0, 31, "canva")
        if "capcut" in n: return (0, 32, "capcut")
        if "adobe" in n: return (0, 33, "adobe")
        if "meitu" in n: return (0, 34, "meitu")
        if "alight motion" in n: return (0, 35, "alight_motion")
        if "picsart" in n: return (0, 36, "picsart")
        if "figma" in n: return (0, 37, "figma")
        if "miro" in n: return (0, 38, "miro")
        if "framer" in n: return (0, 39, "framer")
        if "autodesk" in n: return (0, 40, "autodesk")
        return (0, 41, f"design_{n[:16]}")

    # 3) Streaming, Music & Entertainment
    if c == "streaming" or any(k in n for k in ("youtube", "spotify", "netflix", "prime video", "amazon", "apple tv", "crunchyroll", "tidal", "shahid", "disney", "pocket fm")):
        if "youtube" in n: return (0, 42, "youtube")
        if "spotify" in n: return (0, 43, "spotify")
        if "netflix" in n: return (0, 44, "netflix")
        if "prime video" in n or "amazon" in n: return (0, 45, "amazon")
        if "apple" in n: return (0, 46, "apple")
        if "crunchyroll" in n: return (0, 47, "crunchyroll")
        if "tidal" in n: return (0, 48, "tidal")
        if "shahid" in n: return (0, 49, "shahid")
        if "pocket fm" in n: return (0, 50, "pocket_fm")
        return (0, 51, f"stream_{n[:16]}")

    # 4) Office, Productivity, Education & Dev
    if any(k in n for k in (
        "office", "ms365", "microsoft", "ilovepdf", "pdf2go", "notion", "zoom", "linear",
        "jetbrains", "replit", "render", "grammarly", "quillbot", "turnitin", "camscanner",
        "duolingo", "coursera", "edx", "scribd", "udemy", "edu email",
    )):
        if "office" in n or "ms365" in n or "microsoft" in n: return (0, 52, "ms365")
        if "notion" in n: return (0, 53, "notion")
        if "ilovepdf" in n or "pdf2go" in n: return (0, 54, "pdf_tools")
        if "zoom" in n: return (0, 55, "zoom")
        if "grammarly" in n or "quillbot" in n or "turnitin" in n: return (0, 56, "writing_study")
        if "linear" in n or "jetbrains" in n or "replit" in n or "render" in n: return (0, 57, "dev_student")
        if "duolingo" in n: return (0, 58, "duolingo")
        if "coursera" in n: return (0, 59, "coursera")
        if "edx" in n: return (0, 60, "edx")
        if "scribd" in n: return (0, 61, "scribd")
        if "udemy" in n: return (0, 62, "udemy")
        if "edu email" in n: return (0, 63, "edu_email")
        return (0, 64, f"prod_{n[:16]}")

    # 5) Career, Mail, Social & Community Accounts
    if "linkedin" in n: return (0, 65, "linkedin")
    if "outlook" in n or "hotmail" in n: return (0, 66, "outlook")
    if "gmail" in n: return (0, 67, "gmail")
    if "telegram" in n: return (0, 68, "telegram")
    if "facebook" in n: return (0, 69, "facebook")
    return (0, 70, f"misc_{n[:16]}")


def _extract_similar_brand(p: Product, brand_in_stock: Optional[set[str]] = None) -> tuple:
    """Return grouping key prioritizing in-stock student/assignment tools on Page 3+, then streaming/mail, then API & VPN."""
    section_group, sub_order, brand_key = _extract_brand_group(p)
    stock_item_rank = 0 if p.stock > 0 else 1
    if section_group == 0:
        has_brand_stock = 0 if (brand_in_stock is None or brand_key in brand_in_stock) else 1
        return (0, has_brand_stock, sub_order, brand_key, stock_item_rank, p.our_price)
    return (section_group, sub_order, brand_key, stock_item_rank, p.our_price)


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db: Optional[aiosqlite.Connection] = None
        self._products_cache: dict[str, tuple[float, list[Product]]] = {}

    async def connect(self):
        self.db = await aiosqlite.connect(str(self.db_path))
        self.db.row_factory = aiosqlite.Row
        await self.db.execute("PRAGMA journal_mode=WAL")
        await self.db.execute("PRAGMA busy_timeout=5000")
        await self.db.execute("PRAGMA foreign_keys=ON")
        await self._create_tables()

    async def close(self):
        if self.db:
            await self.db.close()

    async def _create_tables(self):
        await self.db.executescript("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier_id TEXT NOT NULL,
                supplier_product_id TEXT NOT NULL,
                name TEXT NOT NULL,
                duration TEXT DEFAULT '',
                emoji TEXT DEFAULT '',
                category TEXT DEFAULT '',
                supplier_price REAL DEFAULT 0,
                our_price REAL DEFAULT 0,
                stock INTEGER DEFAULT 0,
                price_from REAL DEFAULT 0,
                description TEXT DEFAULT '',
                supplier_description TEXT DEFAULT '',
                wholesale_tiers TEXT DEFAULT '[]',
                features TEXT DEFAULT '[]',
                terms TEXT DEFAULT '[]',
                buy_button_text TEXT DEFAULT '',
                buy_command TEXT,
                enabled INTEGER DEFAULT 1,
                last_stock_update TEXT,
                is_custom_price INTEGER DEFAULT 0,
                is_custom_name INTEGER DEFAULT 0,
                UNIQUE(supplier_id, supplier_product_id)
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                customer_username TEXT DEFAULT '',
                product_id INTEGER NOT NULL,
                supplier_id TEXT NOT NULL,
                supplier_product_id TEXT NOT NULL,
                quantity INTEGER DEFAULT 1,
                our_price REAL DEFAULT 0,
                supplier_price REAL DEFAULT 0,
                profit REAL DEFAULT 0,
                status TEXT DEFAULT 'pending',
                delivery_data TEXT DEFAULT '',
                payment_method TEXT DEFAULT '',
                payment_proof TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now')),
                delivered_at TEXT,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                total_orders INTEGER DEFAULT 0,
                total_spent REAL DEFAULT 0,
                joined_at TEXT DEFAULT (datetime('now')),
                last_order TEXT,
                is_banned INTEGER DEFAULT 0,
                lang TEXT DEFAULT 'en',
                balance REAL DEFAULT 0.0,
                api_key TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS suppliers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                bot_username TEXT NOT NULL,
                chat_id INTEGER,
                enabled INTEGER DEFAULT 1,
                scan_interval INTEGER DEFAULT 300,
                deposit_balance REAL DEFAULT 0,
                min_balance_alert REAL DEFAULT 5,
                currency TEXT DEFAULT 'USD',
                menu_command TEXT DEFAULT '/start',
                balance_command TEXT DEFAULT '/balance',
                status TEXT DEFAULT 'active',
                last_scan TEXT,
                total_orders INTEGER DEFAULT 0,
                total_spent REAL DEFAULT 0,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS balance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier_id TEXT NOT NULL,
                action TEXT NOT NULL,
                amount REAL NOT NULL,
                balance_before REAL DEFAULT 0,
                balance_after REAL DEFAULT 0,
                related_order_id INTEGER,
                timestamp TEXT DEFAULT (datetime('now')),
                notes TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS stock_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier_id TEXT NOT NULL,
                supplier_product_id TEXT NOT NULL,
                stock_count INTEGER DEFAULT 0,
                price REAL DEFAULT 0,
                scanned_at TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
            CREATE INDEX IF NOT EXISTS idx_products_supplier ON products(supplier_id);
            CREATE INDEX IF NOT EXISTS idx_products_enabled ON products(enabled);
            CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
            CREATE INDEX IF NOT EXISTS idx_stock_snapshots_time ON stock_snapshots(scanned_at);

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                promo_code TEXT NOT NULL,
                claimed_at TEXT DEFAULT (datetime('now')),
                extra_info TEXT DEFAULT '',
                UNIQUE(user_id, promo_code)
            );
            CREATE INDEX IF NOT EXISTS idx_promo_claims_user ON promo_claims(user_id, promo_code);
        """)
        await self.db.commit()

        # Schema migrations for existing databases
        for col, dtype in [
            ("price_from", "REAL DEFAULT 0"),
            ("description", "TEXT DEFAULT ''"),
            ("supplier_description", "TEXT DEFAULT ''"),
            ("wholesale_tiers", "TEXT DEFAULT '[]'"),
            ("features", "TEXT DEFAULT '[]'"),
            ("terms", "TEXT DEFAULT '[]'"),
            ("is_custom_price", "INTEGER DEFAULT 0"),
            ("is_custom_name", "INTEGER DEFAULT 0"),
            ("auto_disabled_reason", "TEXT DEFAULT ''"),
        ]:
            try:
                await self.db.execute(f"ALTER TABLE products ADD COLUMN {col} {dtype}")
                await self.db.commit()
            except Exception:
                pass

        # Ensure internal test items stay marked manually disabled
        try:
            await self.db.execute("""
                UPDATE products SET auto_disabled_reason='manual'
                WHERE enabled=0 AND (auto_disabled_reason IS NULL OR auto_disabled_reason='')
                  AND (LOWER(name) LIKE '%test api%' OR LOWER(name) LIKE '%api test%')
            """)
            await self.db.commit()
        except Exception:
            pass

        for col, dtype in [
            ("lang", "TEXT DEFAULT 'en'"),
            ("balance", "REAL DEFAULT 0.0"),
            ("api_key", "TEXT DEFAULT ''"),
        ]:
            try:
                await self.db.execute(f"ALTER TABLE customers ADD COLUMN {col} {dtype}")
                await self.db.commit()
            except Exception:
                pass

    # ── Product Operations ──────────────────────────────────

    async def upsert_product(self, product: Product) -> int:
        """Insert or update a product. Preserves custom price & description if already set."""
        tiers_json = json.dumps(product.wholesale_tiers) if isinstance(product.wholesale_tiers, list) else str(product.wholesale_tiers or "[]")
        feat_json = json.dumps(product.features) if isinstance(product.features, list) else str(product.features or "[]")
        terms_json = json.dumps(product.terms) if isinstance(product.terms, list) else str(product.terms or "[]")

        # Check if product is brand new
        cursor_check = await self.db.execute(
            "SELECT id FROM products WHERE supplier_id=? AND supplier_product_id=?",
            (product.supplier_id, product.supplier_product_id)
        )
        existing_row = await cursor_check.fetchone()
        is_brand_new = existing_row is None

        await self.db.execute("""
            INSERT INTO products (
                supplier_id, supplier_product_id, name, duration, emoji,
                category, supplier_price, our_price, stock, price_from,
                description, supplier_description, wholesale_tiers, features, terms,
                buy_button_text, buy_command, enabled, last_stock_update, is_custom_price,
                is_custom_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(supplier_id, supplier_product_id) DO UPDATE SET
                name=CASE
                    WHEN products.is_custom_name = 1 THEN products.name
                    ELSE excluded.name
                END,
                is_custom_name=CASE
                    WHEN products.is_custom_name = 1 THEN 1
                    ELSE excluded.is_custom_name
                END,
                duration=excluded.duration,
                emoji=CASE
                    WHEN products.emoji IS NOT NULL AND products.emoji != '' AND products.emoji != '📦'
                    THEN products.emoji
                    ELSE excluded.emoji
                END,
                category=excluded.category, supplier_price=excluded.supplier_price,
                stock=excluded.stock,
                our_price=CASE 
                    WHEN products.is_custom_price = 1 THEN products.our_price
                    WHEN products.our_price > 0 THEN products.our_price 
                    ELSE excluded.our_price 
                END,
                price_from=CASE
                    WHEN products.is_custom_price = 1 THEN products.price_from
                    WHEN products.our_price > 0 THEN products.price_from
                    ELSE excluded.price_from
                END,
                is_custom_price=CASE
                    WHEN products.is_custom_price = 1 THEN 1
                    ELSE excluded.is_custom_price
                END,
                supplier_description=CASE 
                    WHEN excluded.supplier_description IS NOT NULL AND excluded.supplier_description != '' 
                    THEN excluded.supplier_description 
                    ELSE products.supplier_description 
                END,
                description=CASE 
                    WHEN products.supplier_id != 'manual'
                         AND excluded.supplier_description IS NOT NULL
                         AND excluded.supplier_description != ''
                         AND (
                             products.description IS NULL
                             OR products.description = ''
                             OR products.description IN ('⚡', '⚡️')
                             OR products.description LIKE '• Layanan resmi %'
                             OR lower(products.description) LIKE '%via nexvora%'
                             OR lower(products.description) LIKE '%via nanolaroma%'
                             OR lower(products.description) LIKE '%via blaze%'
                             OR lower(products.description) LIKE '%via prime%'
                             OR lower(products.description) LIKE '%via digitalcore%'
                             OR COALESCE(products.description, '') = COALESCE(products.supplier_description, '')
                         )
                    THEN excluded.supplier_description
                    WHEN products.description IS NOT NULL 
                         AND products.description != '' 
                         AND products.description != '⚡' 
                         AND products.description != '⚡️'
                         AND products.description NOT LIKE '• Layanan resmi %'
                    THEN products.description 
                    WHEN excluded.supplier_description IS NOT NULL AND excluded.supplier_description != ''
                    THEN excluded.supplier_description
                    ELSE excluded.description 
                END,
                features=CASE
                    WHEN products.features IS NOT NULL AND products.features != '' AND products.features != '[]'
                    THEN products.features
                    ELSE excluded.features
                END,
                wholesale_tiers=excluded.wholesale_tiers,
                enabled=CASE
                    WHEN products.enabled = 0 AND products.auto_disabled_reason IN ('manual', 'smart_router') THEN 0
                    ELSE excluded.enabled
                END,
                auto_disabled_reason=CASE
                    WHEN products.enabled = 0 AND products.auto_disabled_reason IN ('manual', 'smart_router') THEN products.auto_disabled_reason
                    WHEN excluded.enabled = 1 THEN ''
                    ELSE COALESCE(products.auto_disabled_reason, '')
                END,
                terms=excluded.terms, buy_button_text=excluded.buy_button_text,
                buy_command=excluded.buy_command, last_stock_update=excluded.last_stock_update
        """, (
            product.supplier_id, product.supplier_product_id, product.name,
            product.duration, product.emoji, product.category,
            product.supplier_price, product.our_price, product.stock,
            product.price_from or product.our_price, product.description,
            product.supplier_description or "",
            tiers_json, feat_json, terms_json,
            product.buy_button_text, product.buy_command, int(product.enabled),
            datetime.now().isoformat(),
            1 if getattr(product, "is_custom_price", False) else 0,
            1 if getattr(product, "is_custom_name", False) else 0
        ))
        await self.db.commit()
        self._products_cache.clear()
        cursor = await self.db.execute(
            "SELECT id FROM products WHERE supplier_id=? AND supplier_product_id=?",
            (product.supplier_id, product.supplier_product_id)
        )
        row = await cursor.fetchone()
        new_prod_id = row["id"] if row else 0

        # Ensure pinned "always enabled even when out of stock" and Page 1-2 products stay enabled
        if new_prod_id:
            always_ids = await self.get_always_enabled_ids()
            if new_prod_id in always_ids:
                await self.db.execute(
                    """UPDATE products SET enabled=1, auto_disabled_reason=''
                       WHERE id=?
                         AND COALESCE(auto_disabled_reason, '') NOT IN ('manual', 'smart_router')
                         AND (enabled=0 OR COALESCE(auto_disabled_reason, '') != '')""",
                    (new_prod_id,)
                )
                await self.db.commit()
                self._products_cache.clear()

        # Place newly added products on Page 3 (keeping Pages 1-2 fixed) or trailing API/VPN pages
        if is_brand_new and new_prod_id:
            try:
                await self._place_new_product_pin(new_prod_id, product)
            except Exception as pin_err:
                logger.debug(f"Could not place new product into catalog pins: {pin_err}")

        return new_prod_id

    async def _place_new_product_pin(self, new_prod_id: int, product: Product, fixed_top_slots: int = 20):
        """Insert a brand-new product on Page 3+ (after Pages 1-2 fixed 20 items) or API/VPN tail."""
        active_prods = [p for p in await self.get_all_products(enabled_only=True) if p.id != new_prod_id]
        all_prods = [p for p in await self.get_all_products(enabled_only=False) if p.id != new_prod_id]

        pins_raw = await self.get_setting("catalog_custom_pins", "[]")
        try:
            pins = [int(x) for x in json.loads(pins_raw)] if pins_raw else []
        except Exception:
            pins = []

        if not pins:
            pins = [p.id for p in all_prods]
        else:
            seen = set(pins)
            for p in all_prods:
                if p.id not in seen:
                    pins.append(p.id)
                    seen.add(p.id)

        if new_prod_id in pins:
            pins.remove(new_prod_id)

        if is_vpn_product(product):
            # Place after last active item so VPN stays on trailing page(s)
            if active_prods and active_prods[-1].id in pins:
                insert_idx = pins.index(active_prods[-1].id) + 1
            else:
                insert_idx = len(pins)
        elif is_api_token_product(product):
            # Place inside API Tokens tail right before the first active VPN product
            first_vpn = next((p for p in active_prods if is_vpn_product(p)), None)
            if first_vpn and first_vpn.id in pins:
                insert_idx = pins.index(first_vpn.id)
            elif active_prods and active_prods[-1].id in pins:
                insert_idx = pins.index(active_prods[-1].id) + 1
            else:
                insert_idx = len(pins)
        else:
            # Place at start of Page 3 (preserving Pages 1-2 = first 20 active slots)
            if len(active_prods) > fixed_top_slots and active_prods[fixed_top_slots].id in pins:
                insert_idx = pins.index(active_prods[fixed_top_slots].id)
            else:
                tail_start = next((p for p in active_prods if is_api_token_product(p) or is_vpn_product(p)), None)
                if tail_start and tail_start.id in pins:
                    insert_idx = pins.index(tail_start.id)
                elif active_prods and active_prods[-1].id in pins:
                    insert_idx = pins.index(active_prods[-1].id) + 1
                else:
                    insert_idx = len(pins)

        pins.insert(insert_idx, new_prod_id)
        await self.set_setting("catalog_custom_pins", json.dumps(pins))
        await self.set_setting("catalog_order_preset", "custom")
        self.clear_products_cache()

    async def reorganize_catalog_preserving_top(self, fixed_top_slots: int = 20) -> dict:
        """
        Preserve Pages 1-2 (first fixed_top_slots products set by admin) untouched,
        group Page 3+ with AI accounts/plans first, followed by Design, Streaming, Office & Social,
        and place API Token & VPN products on the trailing pages.
        """
        self.clear_products_cache()
        all_prods = await self.get_all_products(enabled_only=False)
        active = [p for p in all_prods if p.enabled]
        disabled = [p for p in all_prods if not p.enabled]

        fixed_top = active[:fixed_top_slots]
        fixed_ids = {p.id for p in fixed_top}

        rest_active = [p for p in active if p.id not in fixed_ids]
        brand_in_stock = {
            _extract_brand_group(p)[2]
            for p in rest_active
            if p.stock > 0
        }
        rest_sorted = sorted(
            rest_active,
            key=lambda p: _extract_similar_brand(p, brand_in_stock=brand_in_stock),
        )

        final_active = fixed_top + rest_sorted
        final_pins = [p.id for p in final_active] + [p.id for p in disabled]
        await self.set_setting("catalog_custom_pins", json.dumps(final_pins))
        await self.set_setting("catalog_order_preset", "custom")
        await self.set_fixed_top_pin_ids([p.id for p in fixed_top], max_slots=fixed_top_slots)
        self.clear_products_cache()

        return {
            "total_active": len(final_active),
            "fixed_top_count": len(fixed_top),
            "api_count": sum(1 for p in final_active if is_api_token_product(p)),
            "vpn_count": sum(1 for p in final_active if is_vpn_product(p)),
        }

    async def get_catalog_layout_pins(self, enabled_only: bool = True) -> list[int]:
        """Fetch all product IDs in their exact current sorted catalog display order."""
        all_prods = await self.get_all_products(enabled_only=enabled_only)
        return [p.id for p in all_prods]

    async def move_product_position(self, product_id: int, target_position: int) -> tuple[bool, int, int]:
        """
        Move product to target_position (1-based index in active catalog).
        Automatically shifts all other products smoothly and saves to catalog_custom_pins.
        Returns (success, old_position, new_position).
        """
        import json
        enabled_prods = await self.get_all_products(enabled_only=True)
        enabled_ids = [p.id for p in enabled_prods]
        all_prods = await self.get_all_products(enabled_only=False)
        all_ids = [p.id for p in all_prods]
        disabled_ids = [pid for pid in all_ids if pid not in enabled_ids]

        if product_id in enabled_ids:
            old_index = enabled_ids.index(product_id)
            old_position = old_index + 1
            target_index = max(0, min(len(enabled_ids) - 1, target_position - 1))
            new_position = target_index + 1

            if old_index != target_index:
                enabled_ids.pop(old_index)
                enabled_ids.insert(target_index, product_id)
                final_pins = enabled_ids + disabled_ids
                await self.set_setting("catalog_custom_pins", json.dumps(final_pins))
                await self.set_setting("catalog_order_preset", "custom")
                await self.set_fixed_top_pin_ids(enabled_ids[:20], max_slots=20)
                self.clear_products_cache()

            return True, old_position, new_position

        if product_id in all_ids:
            old_index = all_ids.index(product_id)
            old_position = old_index + 1
            target_index = max(0, min(len(all_ids) - 1, target_position - 1))
            new_position = target_index + 1

            if old_index != target_index:
                all_ids.pop(old_index)
                all_ids.insert(target_index, product_id)
                await self.set_setting("catalog_custom_pins", json.dumps(all_ids))
                await self.set_setting("catalog_order_preset", "custom")
                self.clear_products_cache()

            return True, old_position, new_position

        return False, 0, 0

    async def swap_product_positions(self, product_id_a: int, product_id_b: int) -> tuple[bool, int, int]:
        """
        Swap catalog positions directly between two products without shifting the rest of the catalog.
        Returns (success, pos_a, pos_b).
        """
        import json
        if product_id_a == product_id_b:
            enabled_prods = await self.get_all_products(enabled_only=True)
            enabled_ids = [p.id for p in enabled_prods]
            if product_id_a in enabled_ids:
                pos = enabled_ids.index(product_id_a) + 1
                return True, pos, pos
            return False, 0, 0

        enabled_prods = await self.get_all_products(enabled_only=True)
        enabled_ids = [p.id for p in enabled_prods]
        all_prods = await self.get_all_products(enabled_only=False)
        all_ids = [p.id for p in all_prods]
        disabled_ids = [pid for pid in all_ids if pid not in enabled_ids]

        if product_id_a in enabled_ids and product_id_b in enabled_ids:
            idx_a = enabled_ids.index(product_id_a)
            idx_b = enabled_ids.index(product_id_b)
            pos_a, pos_b = idx_a + 1, idx_b + 1
            enabled_ids[idx_a], enabled_ids[idx_b] = enabled_ids[idx_b], enabled_ids[idx_a]
            final_pins = enabled_ids + disabled_ids
            await self.set_setting("catalog_custom_pins", json.dumps(final_pins))
            await self.set_setting("catalog_order_preset", "custom")
            await self.set_fixed_top_pin_ids(enabled_ids[:20], max_slots=20)
            self.clear_products_cache()
            return True, pos_a, pos_b

        if product_id_a in all_ids and product_id_b in all_ids:
            idx_a = all_ids.index(product_id_a)
            idx_b = all_ids.index(product_id_b)
            pos_a, pos_b = idx_a + 1, idx_b + 1
            all_ids[idx_a], all_ids[idx_b] = all_ids[idx_b], all_ids[idx_a]
            await self.set_setting("catalog_custom_pins", json.dumps(all_ids))
            await self.set_setting("catalog_order_preset", "custom")
            self.clear_products_cache()
            return True, pos_a, pos_b

        return False, 0, 0

    async def get_product(self, product_id: int) -> Optional[Product]:
        cursor = await self.db.execute("SELECT * FROM products WHERE id=?", (product_id,))
        row = await cursor.fetchone()
        return self._row_to_product(row) if row else None

    def clear_products_cache(self):
        """Invalidate products cache when stock or layout changes."""
        self._products_cache.clear()

    async def get_all_products(self, enabled_only: bool = True) -> list[Product]:
        import time, json
        cache_key = f"all_{enabled_only}"
        now = time.time()
        if cache_key in self._products_cache:
            ts, cached_prods = self._products_cache[cache_key]
            if now - ts < 15.0:
                return cached_prods

        query = "SELECT * FROM products"
        if enabled_only:
            query += " WHERE enabled=1"

        cursor = await self.db.execute(query)
        rows = await cursor.fetchall()
        prods = [self._row_to_product(r) for r in rows]

        preset = await self.get_setting("catalog_order_preset", "stock_popular")
        custom_pins_raw = await self.get_setting("catalog_custom_pins", "[]")
        in_stock_first_val = await self.get_setting("catalog_in_stock_first", "1")
        in_stock_first = in_stock_first_val != "0"
        try:
            custom_pins = json.loads(custom_pins_raw) if custom_pins_raw else []
        except Exception:
            custom_pins = []

        sorted_prods = sort_catalog_products(prods, preset=preset, custom_pins=custom_pins, in_stock_first=in_stock_first)
        self._products_cache[cache_key] = (now, sorted_prods)
        return sorted_prods

    async def get_products_by_supplier(self, supplier_id: str) -> list[Product]:
        cursor = await self.db.execute(
            """SELECT * FROM products WHERE supplier_id=? AND enabled=1 
               ORDER BY CASE WHEN stock > 0 THEN 0 ELSE 1 END, name ASC""",
            (supplier_id,)
        )
        rows = await cursor.fetchall()
        return [self._row_to_product(r) for r in rows]

    async def get_products_by_category(self, category: Union[str, list[str], tuple[str, ...]]) -> list[Product]:
        import time
        cat_key = f"cat_{str(category)}"
        now = time.time()
        if cat_key in self._products_cache:
            ts, cached_prods = self._products_cache[cat_key]
            if now - ts < 15.0:
                return cached_prods

        if isinstance(category, (list, tuple)):
            placeholders = ",".join("?" for _ in category)
            where_clause = f"category IN ({placeholders}) AND enabled=1"
            params = tuple(category)
        else:
            where_clause = "category=? AND enabled=1"
            params = (category,)

        cursor = await self.db.execute(
            f"""SELECT * FROM products WHERE {where_clause} 
               ORDER BY 
                   CASE WHEN stock > 0 THEN 0 ELSE 1 END ASC,
                   CASE 
                       WHEN LOWER(name) LIKE '%gemini pro%' THEN 1
                       WHEN LOWER(name) LIKE '%spotify%' THEN 2
                       WHEN LOWER(name) LIKE '%lovable%' THEN 3
                       WHEN LOWER(name) LIKE '%chatgpt%' OR LOWER(name) LIKE '%chat gpt%' THEN 4
                       WHEN LOWER(name) LIKE '%claude%' THEN 5
                       WHEN LOWER(name) LIKE '%canva%' THEN 6
                       WHEN LOWER(name) LIKE '%notion%' THEN 7
                       WHEN LOWER(name) LIKE '%duolingo%' THEN 8
                       WHEN LOWER(name) LIKE '%elevenlabs%' THEN 9
                       WHEN LOWER(name) LIKE '%deepseek%' OR LOWER(name) LIKE '%kimi%' THEN 10
                       WHEN LOWER(name) LIKE '%netflix%' THEN 11
                       WHEN LOWER(name) LIKE '%youtube%' THEN 12
                       WHEN LOWER(name) LIKE '%adobe%' THEN 13
                       WHEN LOWER(name) LIKE '%coursera%' THEN 14
                       WHEN LOWER(name) LIKE '%nordvpn%' OR LOWER(name) LIKE '%surfshark%' THEN 15
                       ELSE 40
                   END ASC,
                   our_price ASC""",
            params
        )
        rows = await cursor.fetchall()
        prods = [self._row_to_product(r) for r in rows]
        self._products_cache[cat_key] = (now, prods)
        return prods

    async def get_categories(self) -> list[str]:
        cursor = await self.db.execute(
            "SELECT DISTINCT category FROM products WHERE enabled=1 ORDER BY category"
        )
        rows = await cursor.fetchall()
        return [r["category"] for r in rows]

    async def update_stock(self, supplier_id: str, supplier_product_id: str,
                           stock: int, price: float = None):
        """Update stock count (and optionally price) for a product."""
        if price is not None:
            await self.db.execute("""
                UPDATE products SET stock=?, supplier_price=?, last_stock_update=?
                WHERE supplier_id=? AND supplier_product_id=?
            """, (stock, price, datetime.now().isoformat(), supplier_id, supplier_product_id))
        else:
            await self.db.execute("""
                UPDATE products SET stock=?, last_stock_update=?
                WHERE supplier_id=? AND supplier_product_id=?
            """, (stock, datetime.now().isoformat(), supplier_id, supplier_product_id))
        await self.db.commit()

        # Save snapshot
        await self.db.execute("""
            INSERT INTO stock_snapshots (supplier_id, supplier_product_id, stock_count, price)
            VALUES (?, ?, ?, ?)
        """, (supplier_id, supplier_product_id, stock, price or 0))
        await self.db.commit()
        self._products_cache.clear()

    async def update_product_price(self, product_id: int, our_price: float, is_custom_price: bool = True):
        await self.db.execute(
            "UPDATE products SET our_price=?, price_from=?, is_custom_price=? WHERE id=?",
            (our_price, our_price, 1 if is_custom_price else 0, product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def update_product_name(self, product_id: int, name: str, is_custom_name: bool = True):
        await self.db.execute(
            "UPDATE products SET name=?, is_custom_name=? WHERE id=?",
            (name.strip(), 1 if is_custom_name else 0, product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def update_product_stock_by_id(self, product_id: int, stock: int):
        await self.db.execute(
            "UPDATE products SET stock=?, last_stock_update=? WHERE id=?",
            (stock, datetime.now().isoformat(), product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def get_fixed_top_pin_ids(self) -> list[int]:
        """Return ordered product IDs pinned to Pages 1-2 (slots #1..#20)."""
        raw = await self.get_setting("fixed_top_pin_ids", "[]")
        try:
            data = json.loads(raw) if raw else []
            seen: set[int] = set()
            result: list[int] = []
            for pid in data:
                ip = int(pid)
                if ip not in seen:
                    result.append(ip)
                    seen.add(ip)
            return result
        except Exception:
            return []

    async def set_fixed_top_pin_ids(self, pin_ids: list[int], max_slots: int = 20):
        """Persist ordered Pages 1-2 locked product IDs."""
        seen: set[int] = set()
        cleaned: list[int] = []
        for pid in pin_ids:
            ip = int(pid)
            if ip not in seen:
                cleaned.append(ip)
                seen.add(ip)
            if len(cleaned) >= max_slots:
                break
        await self.set_setting("fixed_top_pin_ids", json.dumps(cleaned))
        self.clear_products_cache()

    async def update_product_status(self, product_id: int, enabled: bool, reason: str = ""):
        clean_reason = "" if enabled else (reason or "")
        await self.db.execute(
            "UPDATE products SET enabled=?, auto_disabled_reason=? WHERE id=?",
            (1 if enabled else 0, clean_reason, product_id)
        )
        await self.db.commit()
        if (not enabled) and clean_reason == "manual":
            fixed_ids = await self.get_fixed_top_pin_ids()
            if int(product_id) in fixed_ids:
                await self.set_fixed_top_pin_ids([pid for pid in fixed_ids if pid != int(product_id)])
        self._products_cache.clear()

    async def get_always_enabled_ids(self, include_fixed_top: bool = True) -> set[int]:
        """Return product IDs that must stay enabled at stock=0 (explicit + locked Page 1-2 slots)."""
        raw = await self.get_setting("always_enabled_product_ids", "[]")
        try:
            data = json.loads(raw) if raw else []
            ids = {int(pid) for pid in data}
        except Exception:
            ids = set()
        if include_fixed_top:
            ids.update(await self.get_fixed_top_pin_ids())
        return ids

    async def set_product_always_enabled(self, product_id: int, always_enabled: bool = True):
        """Pin/unpin a product ID so sync/orphan cleanup never auto-disables it when out of stock."""
        ids = await self.get_always_enabled_ids(include_fixed_top=False)
        if always_enabled:
            ids.add(int(product_id))
            await self.update_product_status(product_id, True, reason="")
        else:
            ids.discard(int(product_id))
        await self.set_setting("always_enabled_product_ids", json.dumps(sorted(ids)))
        self.clear_products_cache()

    async def mark_orphaned_products(self, supplier_id: str, valid_slugs: list[str]) -> int:
        """
        Mark products from supplier_id not present in valid_slugs as out-of-stock (0) & orphaned.
        Preserves manual/smart_router disabled reasons so only orphaned items auto-recover upon restock,
        and keeps always_enabled + Page 1-2 locked products active (enabled=1) even at stock=0.
        """
        if not valid_slugs:
            return 0
        placeholders = ",".join("?" for _ in valid_slugs)
        always_ids = sorted(await self.get_always_enabled_ids())

        if always_ids:
            aid_ph = ",".join("?" for _ in always_ids)
            await self.db.execute(
                f"""UPDATE products SET stock=0, enabled=1, auto_disabled_reason=''
                    WHERE supplier_id=? AND supplier_product_id NOT IN ({placeholders})
                      AND id IN ({aid_ph})
                      AND COALESCE(auto_disabled_reason, '') NOT IN ('manual', 'smart_router')""",
                (supplier_id, *valid_slugs, *always_ids),
            )
            cursor = await self.db.execute(
                f"""UPDATE products SET stock=0, enabled=0,
                        auto_disabled_reason=CASE
                            WHEN COALESCE(auto_disabled_reason, '') IN ('', 'orphaned') THEN 'orphaned'
                            ELSE auto_disabled_reason
                        END
                    WHERE supplier_id=? AND supplier_product_id NOT IN ({placeholders})
                      AND id NOT IN ({aid_ph})
                      AND (stock > 0 OR enabled = 1 OR COALESCE(auto_disabled_reason, '') = '')""",
                (supplier_id, *valid_slugs, *always_ids),
            )
        else:
            cursor = await self.db.execute(
                f"""UPDATE products SET stock=0, enabled=0,
                        auto_disabled_reason=CASE
                            WHEN COALESCE(auto_disabled_reason, '') IN ('', 'orphaned') THEN 'orphaned'
                            ELSE auto_disabled_reason
                        END
                    WHERE supplier_id=? AND supplier_product_id NOT IN ({placeholders})
                      AND (stock > 0 OR enabled = 1 OR COALESCE(auto_disabled_reason, '') = '')""",
                (supplier_id, *valid_slugs),
            )
        await self.db.commit()
        self._products_cache.clear()
        return cursor.rowcount

    async def get_all_product_states(self) -> dict[str, tuple[int, bool]]:
        """Returns map of {f'{supplier_id}:{supplier_product_id}': (stock, enabled)}."""
        cursor = await self.db.execute("SELECT supplier_id, supplier_product_id, stock, enabled FROM products")
        rows = await cursor.fetchall()
        return {f"{r['supplier_id']}:{r['supplier_product_id']}": (int(r["stock"]), bool(r["enabled"])) for r in rows}

    async def update_product_supplier_price(self, product_id: int, new_supplier_price: float):
        """Update supplier price (HPP/modal) for a product."""
        await self.db.execute(
            "UPDATE products SET supplier_price=? WHERE id=?",
            (max(0.0, float(new_supplier_price)), product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def update_product_description(self, product_id: int, description: str):
        """Update customized description for a product."""
        await self.db.execute(
            "UPDATE products SET description=? WHERE id=?",
            (description, product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def update_product_features(self, product_id: int, features: list):
        """Update customized features/badges for a product."""
        feat_json = json.dumps(features) if isinstance(features, list) else str(features or "[]")
        await self.db.execute(
            "UPDATE products SET features=? WHERE id=?",
            (feat_json, product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def update_product_emoji(self, product_id: int, emoji: str):
        """Update customized primary emoji for a product."""
        await self.db.execute(
            "UPDATE products SET emoji=? WHERE id=?",
            (emoji, product_id)
        )
        await self.db.commit()
        self._products_cache.clear()

    async def apply_features_to_all_products(self, source_product_id: int, features: list) -> int:
        """
        Duplicate / apply features (icon badges) from one product to ALL other products.
        CRITICAL: Leaves each product's specific description completely intact!
        """
        feat_json = json.dumps(features) if isinstance(features, list) else str(features or "[]")
        cursor = await self.db.execute(
            "UPDATE products SET features=? WHERE id != ?",
            (feat_json, source_product_id)
        )
        await self.db.commit()
        self._products_cache.clear()
        return cursor.rowcount

    async def get_all_stock_counts(self) -> dict[str, int]:
        """Returns map of {f'{supplier_id}:{supplier_product_id}': stock}"""
        cursor = await self.db.execute("SELECT supplier_id, supplier_product_id, stock FROM products")
        rows = await cursor.fetchall()
        return {f"{r['supplier_id']}:{r['supplier_product_id']}": int(r['stock']) for r in rows}

    async def get_setting(self, key: str, default: str = "") -> str:
        cursor = await self.db.execute("SELECT value FROM app_settings WHERE key=?", (key,))
        row = await cursor.fetchone()
        return row["value"] if row else default

    async def set_setting(self, key: str, value: str):
        await self.db.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value))
        )
        await self.db.commit()

    async def get_payment_settings(self) -> dict:
        cursor = await self.db.execute("SELECT key, value FROM app_settings WHERE key LIKE 'payment_%'")
        rows = await cursor.fetchall()
        settings = {r["key"]: r["value"] for r in rows}
        defaults = {
            "payment_qris_active": "1",
            "payment_qris_name": "heyalkstore, Konter",
            "payment_qris_content": "00020101021126570011ID.DANA.WWW011893600915303655626402090365562640303UMI51440014ID.CO.QRIS.WWW0215ID10266287790130303UMI5204481453033605802ID5919heyalkstore, Konter6009Purworejo61055426563041589",
            "payment_qris_image_url": "",
            "payment_dana_webhook_secret": "heyalk_dana_sec_2026",
            "payment_tripay_active": "0",
            "payment_tripay_mode": "sandbox",
            "payment_tripay_merchant_code": "",
            "payment_tripay_api_key": "",
            "payment_tripay_private_key": "",
            "payment_midtrans_active": "0",
            "payment_midtrans_mode": "sandbox",
            "payment_midtrans_server_key": "",
            "payment_midtrans_client_key": "",
            "payment_midtrans_merchant_id": "",
            "payment_dana_active": "1",
            "payment_dana_number": "085786018950",
            "payment_dana_name": "Hey Alk",
            "payment_bank_active": "1",
            "payment_bank_name": "Bank BCA",
            "payment_bank_account": "85786018950",
            "payment_bank_holder": "Hey Alk",
            "payment_usd_to_idr": "16200",
            "payment_store_channel": "none",
            "admin_contact_username": "heyalkaaaa",
        }
        for k, v in defaults.items():
            if k not in settings or not settings[k]:
                settings[k] = v
        # Ensure DANA QRIS is used if old dummy linkaja qris was stored
        if "ID.LINKAJA.WWW" in settings.get("payment_qris_content", ""):
            settings["payment_qris_content"] = defaults["payment_qris_content"]
            settings["payment_qris_name"] = defaults["payment_qris_name"]
        return settings

    async def set_payment_settings(self, settings: dict):
        for k, v in settings.items():
            await self.set_setting(k, str(v))

    # ── Canva & Promo Operations ────────────────────────────

    async def get_canva_promo_settings(self) -> dict:
        """Get settings for Canva Pro promo claim."""
        cursor = await self.db.execute("SELECT key, value FROM app_settings WHERE key LIKE 'promo_canva_%'")
        rows = await cursor.fetchall()
        settings = {r["key"]: r["value"] for r in rows}
        defaults = {
            "promo_canva_enabled": "1",
            "promo_canva_link": "https://www.canva.com/brand/join?token=GANTI_DENGAN_LINK_INVITE_CANVA_ANDA",
            "promo_canva_guide": "",
            "promo_canva_hide_after_claim": "0",
            "promo_canva_btn_text": "🎁 KLAIM CANVA PRO GRATIS",
        }
        res = {}
        for k, v in defaults.items():
            short_k = k.replace("promo_canva_", "")
            res[short_k] = settings.get(k, v)
        return res

    async def set_canva_promo_settings(self, **kwargs):
        """Update Canva Pro promo settings."""
        for k, v in kwargs.items():
            if v is not None:
                full_key = f"promo_canva_{k}" if not k.startswith("promo_canva_") else k
                await self.set_setting(full_key, str(v))

    async def get_capcut_promo_settings(self) -> dict:
        """Get settings for CapCut Pro promo claim."""
        cursor = await self.db.execute("SELECT key, value FROM app_settings WHERE key LIKE 'promo_capcut_%'")
        rows = await cursor.fetchall()
        settings = {r["key"]: r["value"] for r in rows}
        defaults = {
            "promo_capcut_enabled": "1",
            "promo_capcut_title": "CapCut Pro",
            "promo_capcut_subtitle": "Akses Editing Pro Gratis",
            "promo_capcut_action_url": "https://www.capcut.com/",
            "promo_capcut_channel_btn_text": "",
            "promo_capcut_link": "tidyfalconma41@capcutz.id|masuk123",
            "promo_capcut_credentials": "tidyfalconma41@capcutz.id|masuk123",
            "promo_capcut_guide": "",
            "promo_capcut_hide_after_claim": "0",
            "promo_capcut_btn_text": "🎬 KLAIM CAPCUT PRO GRATIS",
        }
        res = {}
        for k, v in defaults.items():
            short_k = k.replace("promo_capcut_", "")
            res[short_k] = settings.get(k, v)
        return res

    async def set_capcut_promo_settings(self, **kwargs):
        """Update CapCut Pro promo settings."""
        for k, v in kwargs.items():
            if v is not None:
                full_key = f"promo_capcut_{k}" if not k.startswith("promo_capcut_") else k
                await self.set_setting(full_key, str(v))

    async def has_user_claimed_promo(self, user_id: int, promo_code: str = "canva_pro") -> bool:
        """Check if a specific Telegram user ID has already claimed this promo."""
        cursor = await self.db.execute(
            "SELECT 1 FROM promo_claims WHERE user_id = ? AND promo_code = ? LIMIT 1",
            (int(user_id), str(promo_code))
        )
        row = await cursor.fetchone()
        return bool(row)

    async def claim_promo(self, user_id: int, promo_code: str = "canva_pro", extra_info: str = "") -> bool:
        """Record promo claim for user. Returns True if successful, False if already claimed."""
        try:
            await self.db.execute(
                "INSERT INTO promo_claims (user_id, promo_code, extra_info, claimed_at) VALUES (?, ?, ?, datetime('now'))",
                (int(user_id), str(promo_code), str(extra_info))
            )
            await self.db.commit()
            return True
        except Exception:
            return False

    async def get_user_promo_claim(self, user_id: int, promo_code: str = "canva_pro") -> Optional[dict]:
        """Get detail of a user's promo claim."""
        cursor = await self.db.execute(
            "SELECT * FROM promo_claims WHERE user_id = ? AND promo_code = ?",
            (int(user_id), str(promo_code))
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def reset_promo_claim(self, user_id: int, promo_code: str = "canva_pro") -> bool:
        """Reset promo claim for a user (admin tool)."""
        cursor = await self.db.execute(
            "DELETE FROM promo_claims WHERE user_id = ? AND promo_code = ?",
            (int(user_id), str(promo_code))
        )
        await self.db.commit()
        await self.unignore_promo(user_id, promo_code)
        return cursor.rowcount > 0

    async def ignore_promo(self, user_id: int, promo_code: str = "canva_pro") -> bool:
        """Mark that user explicitly chose to ignore/dismiss the promo."""
        await self.set_setting(f"promo_ignore_{promo_code}_{user_id}", "1")
        return True

    async def unignore_promo(self, user_id: int, promo_code: str = "canva_pro") -> bool:
        """Unmark user ignored promo."""
        await self.set_setting(f"promo_ignore_{promo_code}_{user_id}", "0")
        return True

    async def has_user_ignored_promo(self, user_id: int, promo_code: str = "canva_pro") -> bool:
        """Check if user explicitly chose to ignore the promo."""
        val = await self.get_setting(f"promo_ignore_{promo_code}_{user_id}")
        return val == "1"

    # ── Customer Notification Preferences ────────────────────────
    async def get_user_notif_prefs(self, user_id: int) -> dict:
        """Get notification preferences for a customer."""
        restock = await self.get_setting(f"notif_restock_{user_id}", "1")
        sound = await self.get_setting(f"notif_sound_{user_id}", "1")
        return {
            "restock": restock != "0",  # default True
            "sound": sound != "0",      # default True (Loud/berdering di HP)
        }

    async def set_user_notif_pref(self, user_id: int, key: str, value: bool) -> bool:
        """Update notification preference (key='restock' or 'sound')."""
        val_str = "1" if value else "0"
        await self.set_setting(f"notif_{key}_{user_id}", val_str)
        return True

    async def is_user_subscribed_to_restock(self, user_id: int) -> bool:
        """Check if user wants restock broadcast notifications."""
        val = await self.get_setting(f"notif_restock_{user_id}", "1")
        return val != "0"

    async def is_user_notif_loud(self, user_id: int) -> bool:
        """Check if user wants notifications with loud ring/vibration on phone."""
        val = await self.get_setting(f"notif_sound_{user_id}", "1")
        return val != "0"

    async def get_promo_stats(self, promo_code: str = "canva_pro") -> dict:
        """Get total claims count and recent users for promo."""
        cursor = await self.db.execute(
            "SELECT COUNT(*) as total FROM promo_claims WHERE promo_code = ?",
            (str(promo_code),)
        )
        row = await cursor.fetchone()
        total = row["total"] if row else 0

        cursor_recent = await self.db.execute(
            "SELECT p.user_id, p.claimed_at, c.username, c.first_name FROM promo_claims p "
            "LEFT JOIN customers c ON p.user_id = c.id "
            "WHERE p.promo_code = ? ORDER BY p.id DESC LIMIT 15",
            (str(promo_code),)
        )
        recent = [dict(r) for r in await cursor_recent.fetchall()]

        return {
            "promo_code": promo_code,
            "total_claims": total,
            "recent_claims": recent,
        }

    async def get_product_by_supplier_item(self, supplier_id: str, supplier_product_id: str) -> Optional[Product]:
        cursor = await self.db.execute(
            "SELECT * FROM products WHERE supplier_id=? AND supplier_product_id=?",
            (supplier_id, supplier_product_id)
        )
        row = await cursor.fetchone()
        return self._row_to_product(row) if row else None

    # ── Order Operations ────────────────────────────────────

    async def create_order(self, order: Order) -> int:
        cursor = await self.db.execute("""
            INSERT INTO orders (
                customer_id, customer_username, product_id, supplier_id,
                supplier_product_id, quantity, our_price, supplier_price,
                profit, status, payment_method, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            order.customer_id, order.customer_username, order.product_id,
            order.supplier_id, order.supplier_product_id, order.quantity,
            order.our_price, order.supplier_price, order.profit,
            order.status.value, order.payment_method, order.notes
        ))
        await self.db.commit()
        return cursor.lastrowid

    async def get_order(self, order_id: int) -> Optional[Order]:
        cursor = await self.db.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        row = await cursor.fetchone()
        return self._row_to_order(row) if row else None

    async def get_customer_orders(self, customer_id: int,
                                   limit: int = 20) -> list[Order]:
        cursor = await self.db.execute(
            "SELECT * FROM orders WHERE customer_id=? ORDER BY created_at DESC LIMIT ?",
            (customer_id, limit)
        )
        rows = await cursor.fetchall()
        return [self._row_to_order(r) for r in rows]

    async def update_order_status(self, order_id: int, status: OrderStatus,
                                   delivery_data: str = None, notes: str = None):
        updates = ["status=?", "updated_at=?"]
        params = [status.value, datetime.now().isoformat()]

        if delivery_data is not None:
            updates.append("delivery_data=?")
            params.append(delivery_data)

        if notes is not None:
            updates.append("notes=?")
            params.append(notes)

        if status == OrderStatus.DELIVERED:
            updates.append("delivered_at=?")
            params.append(datetime.now().isoformat())

        params.append(order_id)
        await self.db.execute(
            f"UPDATE orders SET {', '.join(updates)} WHERE id=?",
            params
        )
        await self.db.commit()

    async def get_orders_by_status(self, status: OrderStatus,
                                    limit: int = 50) -> list[Order]:
        cursor = await self.db.execute(
            "SELECT * FROM orders WHERE status=? ORDER BY created_at DESC LIMIT ?",
            (status.value, limit)
        )
        rows = await cursor.fetchall()
        return [self._row_to_order(r) for r in rows]

    async def get_pending_orders(self, limit: int = 50) -> list[Order]:
        cursor = await self.db.execute(
            """
            SELECT * FROM orders 
            WHERE status IN ('awaiting_verification', 'pending', 'pending_supplier_balance') 
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,)
        )
        rows = await cursor.fetchall()
        return [self._row_to_order(r) for r in rows]

    async def get_recent_orders(self, limit: int = 50) -> list[Order]:
        cursor = await self.db.execute(
            "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?",
            (limit,)
        )
        rows = await cursor.fetchall()
        return [self._row_to_order(r) for r in rows]

    async def find_pending_order_by_qris_amount(self, amount_idr: int, max_age_minutes: int = 60) -> Optional[Order]:
        """
        Find pending order matching exact unique IDR amount within max_age_minutes.
        Checks:
        1. notes containing 'qris_unique:<amount_idr>' or 'qris_dana_unique:<amount_idr>'
        2. 'topup_idr:<amount_idr>' in notes
        3. notes containing exact numeric amount token
        """
        cursor = await self.db.execute(
            """
            SELECT * FROM orders 
            WHERE status IN ('pending', 'awaiting_verification') 
              AND datetime(created_at) >= datetime('now', ?)
            ORDER BY created_at DESC
            """,
            (f"-{max_age_minutes} minutes",)
        )
        rows = await cursor.fetchall()
        for r in rows:
            order = self._row_to_order(r)
            notes = order.notes or ""
            if f":{amount_idr}:" in notes or f":{amount_idr}" in notes:
                return order
            if f"qris_dana_unique:{amount_idr}" in notes or f"qris_unique:{amount_idr}" in notes:
                return order
            if f"topup_idr:{amount_idr}" in notes:
                return order
        return None

    # ── Customer Operations ─────────────────────────────────

    async def upsert_customer(self, customer: Customer):
        await self.db.execute("""
            INSERT INTO customers (id, username, first_name, lang)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                lang=COALESCE(excluded.lang, customers.lang)
        """, (customer.id, customer.username, customer.first_name, customer.lang or "en"))
        await self.db.commit()

    async def get_customer_language(self, customer_id: int) -> str:
        cursor = await self.db.execute("SELECT lang FROM customers WHERE id=?", (customer_id,))
        row = await cursor.fetchone()
        if row and row["lang"]:
            return row["lang"]
        return "en"

    async def set_customer_language(self, customer_id: int, lang: str):
        await self.db.execute("UPDATE customers SET lang=? WHERE id=?", (lang, customer_id))
        await self.db.commit()

    async def get_customer(self, customer_id: int) -> Optional[Customer]:
        cursor = await self.db.execute(
            "SELECT * FROM customers WHERE id=?", (customer_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_customer(row) if row else None

    async def increment_customer_stats(self, customer_id: int, amount: float):
        await self.db.execute("""
            UPDATE customers SET
                total_orders = total_orders + 1,
                total_spent = total_spent + ?,
                last_order = ?
            WHERE id=?
        """, (amount, datetime.now().isoformat(), customer_id))
        await self.db.commit()

    async def get_all_customers(self, limit: int = 100) -> list[Customer]:
        cursor = await self.db.execute(
            "SELECT * FROM customers ORDER BY total_spent DESC LIMIT ?",
            (limit,)
        )
        rows = await cursor.fetchall()
        return [self._row_to_customer(r) for r in rows]

    # ── Supplier Operations ─────────────────────────────────

    async def upsert_supplier(self, supplier: Supplier):
        await self.db.execute("""
            INSERT INTO suppliers (
                id, name, bot_username, chat_id, enabled, scan_interval,
                deposit_balance, min_balance_alert, currency, menu_command,
                balance_command, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, bot_username=excluded.bot_username,
                chat_id=excluded.chat_id, enabled=excluded.enabled,
                scan_interval=excluded.scan_interval,
                min_balance_alert=excluded.min_balance_alert,
                currency=excluded.currency, menu_command=excluded.menu_command,
                balance_command=excluded.balance_command, notes=excluded.notes
        """, (
            supplier.id, supplier.name, supplier.bot_username, supplier.chat_id,
            int(supplier.enabled), supplier.scan_interval, supplier.deposit_balance,
            supplier.min_balance_alert, supplier.currency, supplier.menu_command,
            supplier.balance_command, supplier.status.value, supplier.notes
        ))
        await self.db.commit()

    async def get_supplier(self, supplier_id: str) -> Optional[Supplier]:
        cursor = await self.db.execute(
            "SELECT * FROM suppliers WHERE id=?", (supplier_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_supplier(row) if row else None

    async def get_all_suppliers(self) -> list[Supplier]:
        cursor = await self.db.execute(
            "SELECT * FROM suppliers ORDER BY name"
        )
        rows = await cursor.fetchall()
        return [self._row_to_supplier(r) for r in rows]

    async def update_supplier_balance(self, supplier_id: str, new_balance: float,
                                       action: str, amount: float,
                                       order_id: int = None, notes: str = ""):
        # Get current balance
        supplier = await self.get_supplier(supplier_id)
        old_balance = supplier.deposit_balance if supplier else 0

        await self.db.execute(
            "UPDATE suppliers SET deposit_balance=? WHERE id=?",
            (new_balance, supplier_id)
        )

        # Log the balance change
        await self.db.execute("""
            INSERT INTO balance_logs (
                supplier_id, action, amount, balance_before,
                balance_after, related_order_id, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (supplier_id, action, amount, old_balance, new_balance, order_id, notes))
        await self.db.commit()

        # Check if low balance
        if supplier and new_balance <= supplier.min_balance_alert:
            await self.db.execute(
                "UPDATE suppliers SET status=? WHERE id=?",
                (SupplierStatus.LOW_BALANCE.value, supplier_id)
            )
            await self.db.commit()

    async def update_supplier_scan_time(self, supplier_id: str):
        await self.db.execute(
            "UPDATE suppliers SET last_scan=? WHERE id=?",
            (datetime.now().isoformat(), supplier_id)
        )
        await self.db.commit()

    async def increment_supplier_orders(self, supplier_id: str, amount: float):
        await self.db.execute("""
            UPDATE suppliers SET
                total_orders = total_orders + 1,
                total_spent = total_spent + ?
            WHERE id=?
        """, (amount, supplier_id))
        await self.db.commit()

    async def delete_supplier(self, supplier_id: str):
        """Delete supplier and its products."""
        await self.db.execute("DELETE FROM products WHERE supplier_id=?", (supplier_id,))
        await self.db.execute("DELETE FROM suppliers WHERE id=?", (supplier_id,))
        await self.db.commit()

    async def get_supplier_by_username(self, bot_username: str) -> Optional[Supplier]:
        clean = bot_username.strip().lstrip("@").lower()
        cursor = await self.db.execute(
            "SELECT * FROM suppliers WHERE LOWER(REPLACE(bot_username, '@', ''))=?",
            (clean,)
        )
        row = await cursor.fetchone()
        return self._row_to_supplier(row) if row else None

    async def delete_product(self, product_id: int):
        await self.db.execute("DELETE FROM products WHERE id=?", (product_id,))
        await self.db.commit()
        self._products_cache.clear()

    # ── Analytics Queries ───────────────────────────────────

    async def get_revenue_stats(self, days: int = 30) -> dict:
        cursor = await self.db.execute("""
            SELECT
                COUNT(*) as total_orders,
                COALESCE(SUM(CASE WHEN status='delivered' THEN our_price ELSE 0 END), 0) as total_revenue,
                COALESCE(SUM(CASE WHEN status='delivered' THEN supplier_price ELSE 0 END), 0) as total_cost,
                COALESCE(SUM(CASE WHEN status='delivered' THEN profit ELSE 0 END), 0) as total_profit,
                COALESCE(SUM(CASE WHEN status='delivered' THEN 1 ELSE 0 END), 0) as delivered_count,
                COALESCE(SUM(CASE WHEN status IN ('pending', 'paid') THEN 1 ELSE 0 END), 0) as pending_count,
                COALESCE(SUM(CASE WHEN status='processing' THEN 1 ELSE 0 END), 0) as processing_count,
                COALESCE(SUM(CASE WHEN status IN ('failed', 'cancelled') THEN 1 ELSE 0 END), 0) as failed_count
            FROM orders
            WHERE created_at >= datetime('now', ?)
        """, (f"-{days} days",))
        row = await cursor.fetchone()
        return dict(row) if row else {
            "total_orders": 0, "total_revenue": 0.0, "total_cost": 0.0, "total_profit": 0.0,
            "delivered_count": 0, "pending_count": 0, "processing_count": 0, "failed_count": 0
        }

    async def get_top_products(self, limit: int = 10, days: int = 30) -> list[dict]:
        cursor = await self.db.execute("""
            SELECT
                p.name, p.emoji, p.supplier_id,
                COUNT(o.id) as order_count,
                SUM(o.profit) as total_profit
            FROM orders o
            JOIN products p ON o.product_id = p.id
            WHERE o.status='delivered'
            AND o.created_at >= datetime('now', ?)
            GROUP BY o.product_id
            ORDER BY order_count DESC
            LIMIT ?
        """, (f"-{days} days", limit))
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_daily_stats(self, days: int = 7) -> list[dict]:
        cursor = await self.db.execute("""
            SELECT
                DATE(created_at) as date,
                COUNT(*) as orders,
                COALESCE(SUM(CASE WHEN status='delivered' THEN our_price ELSE 0 END), 0) as revenue,
                COALESCE(SUM(CASE WHEN status='delivered' THEN supplier_price ELSE 0 END), 0) as cost,
                COALESCE(SUM(CASE WHEN status='delivered' THEN profit ELSE 0 END), 0) as profit
            FROM orders
            WHERE created_at >= datetime('now', ?)
            GROUP BY DATE(created_at)
            ORDER BY date ASC
        """, (f"-{days} days",))
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_stock_history(self, supplier_id: str,
                                 product_id: str, hours: int = 24) -> list[dict]:
        cursor = await self.db.execute("""
            SELECT stock_count, price, scanned_at
            FROM stock_snapshots
            WHERE supplier_id=? AND supplier_product_id=?
            AND scanned_at >= datetime('now', ?)
            ORDER BY scanned_at DESC
        """, (supplier_id, product_id, f"-{hours} hours"))
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_balance_logs(self, supplier_id: str = None,
                                limit: int = 50) -> list[BalanceLog]:
        if supplier_id:
            cursor = await self.db.execute(
                "SELECT * FROM balance_logs WHERE supplier_id=? ORDER BY timestamp DESC LIMIT ?",
                (supplier_id, limit)
            )
        else:
            cursor = await self.db.execute(
                "SELECT * FROM balance_logs ORDER BY timestamp DESC LIMIT ?",
                (limit,)
            )
        rows = await cursor.fetchall()
        return [self._row_to_balance_log(r) for r in rows]

    async def get_low_stock_products(self, threshold: int = 3) -> list[Product]:
        cursor = await self.db.execute(
            "SELECT * FROM products WHERE stock <= ? AND enabled=1 ORDER BY stock ASC",
            (threshold,)
        )
        rows = await cursor.fetchall()
        return [self._row_to_product(r) for r in rows]

    # ── Row Mappers ─────────────────────────────────────────

    @staticmethod
    def _row_to_product(row) -> Product:
        tiers = []
        if "wholesale_tiers" in row.keys() and row["wholesale_tiers"]:
            try:
                tiers = json.loads(row["wholesale_tiers"])
            except Exception:
                tiers = []

        features = []
        if "features" in row.keys() and row["features"]:
            try:
                features = json.loads(row["features"])
            except Exception:
                features = []

        terms = []
        if "terms" in row.keys() and row["terms"]:
            try:
                terms = json.loads(row["terms"])
            except Exception:
                terms = []

        price_from = row["our_price"]
        if "price_from" in row.keys() and row["price_from"]:
            price_from = float(row["price_from"])

        description = ""
        if "description" in row.keys() and row["description"]:
            description = row["description"]

        supplier_description = ""
        if "supplier_description" in row.keys() and row["supplier_description"]:
            supplier_description = row["supplier_description"]

        return Product(
            id=row["id"],
            supplier_id=row["supplier_id"],
            supplier_product_id=row["supplier_product_id"],
            name=row["name"],
            duration=row["duration"] or "",
            emoji=row["emoji"] or "",
            category=row["category"] or "",
            supplier_price=row["supplier_price"],
            our_price=row["our_price"],
            stock=row["stock"],
            price_from=price_from,
            description=description,
            supplier_description=supplier_description,
            wholesale_tiers=tiers,
            features=features,
            terms=terms,
            buy_button_text=row["buy_button_text"] or "",
            buy_command=row["buy_command"],
            enabled=bool(row["enabled"]),
            last_stock_update=(
                datetime.fromisoformat(row["last_stock_update"])
                if row["last_stock_update"] else None
            ),
            is_custom_price=bool(row["is_custom_price"]) if ("is_custom_price" in row.keys() and row["is_custom_price"] is not None) else False,
            is_custom_name=bool(row["is_custom_name"]) if ("is_custom_name" in row.keys() and row["is_custom_name"] is not None) else False,
            auto_disabled_reason=(row["auto_disabled_reason"] or "") if ("auto_disabled_reason" in row.keys() and row["auto_disabled_reason"] is not None) else "",
        )

    @staticmethod
    def _row_to_order(row) -> Order:
        try:
            status = OrderStatus(row["status"])
        except (ValueError, KeyError, TypeError):
            status = OrderStatus.PENDING

        return Order(
            id=row["id"],
            customer_id=row["customer_id"],
            customer_username=row["customer_username"] or "",
            product_id=row["product_id"],
            supplier_id=row["supplier_id"],
            supplier_product_id=row["supplier_product_id"],
            quantity=row["quantity"],
            our_price=row["our_price"],
            supplier_price=row["supplier_price"],
            profit=row["profit"],
            status=status,
            delivery_data=row["delivery_data"] or "",
            payment_method=row["payment_method"] or "",
            payment_proof=row["payment_proof"] or "",
            created_at=(
                datetime.fromisoformat(row["created_at"])
                if row["created_at"] else None
            ),
            updated_at=(
                datetime.fromisoformat(row["updated_at"])
                if row["updated_at"] else None
            ),
            delivered_at=(
                datetime.fromisoformat(row["delivered_at"])
                if row["delivered_at"] else None
            ),
            notes=row["notes"] or "",
        )

    @staticmethod
    def _row_to_customer(row) -> Customer:
        lang = "en"
        if "lang" in row.keys() and row["lang"]:
            lang = row["lang"]
        balance = 0.0
        if "balance" in row.keys() and row["balance"] is not None:
            balance = float(row["balance"])
        api_key = ""
        if "api_key" in row.keys() and row["api_key"]:
            api_key = row["api_key"]

        return Customer(
            id=row["id"],
            username=row["username"] or "",
            first_name=row["first_name"] or "",
            total_orders=row["total_orders"],
            total_spent=row["total_spent"],
            joined_at=(
                datetime.fromisoformat(row["joined_at"])
                if row["joined_at"] else None
            ),
            last_order=(
                datetime.fromisoformat(row["last_order"])
                if row["last_order"] else None
            ),
            is_banned=bool(row["is_banned"]),
            lang=lang,
            balance=balance,
            api_key=api_key,
        )

    async def get_customer_balance(self, customer_id: int) -> float:
        """Get available wallet balance for a customer."""
        cursor = await self.db.execute("SELECT balance FROM customers WHERE id=?", (customer_id,))
        row = await cursor.fetchone()
        if row and row["balance"] is not None:
            return float(row["balance"])
        return 0.0

    async def add_customer_balance(self, customer_id: int, amount: float) -> float:
        """Add (or subtract) funds from customer wallet."""
        current = await self.get_customer_balance(customer_id)
        new_bal = max(0.0, current + amount)
        await self.db.execute("UPDATE customers SET balance=? WHERE id=?", (new_bal, customer_id))
        await self.db.commit()
        return new_bal

    async def get_or_create_customer_api_key(self, customer_id: int) -> str:
        """Get or generate personal API key for customer/reseller."""
        cursor = await self.db.execute("SELECT api_key FROM customers WHERE id=?", (customer_id,))
        row = await cursor.fetchone()
        if row and row["api_key"]:
            return row["api_key"]
        import uuid
        key = f"heyalk_{uuid.uuid4().hex[:24]}"
        await self.db.execute("UPDATE customers SET api_key=? WHERE id=?", (key, customer_id))
        await self.db.commit()
        return key


    @staticmethod
    def _row_to_supplier(row) -> Supplier:
        return Supplier(
            id=row["id"],
            name=row["name"],
            bot_username=row["bot_username"],
            chat_id=row["chat_id"],
            enabled=bool(row["enabled"]),
            scan_interval=row["scan_interval"],
            deposit_balance=row["deposit_balance"],
            min_balance_alert=row["min_balance_alert"],
            currency=row["currency"] or "USD",
            menu_command=row["menu_command"] or "/start",
            balance_command=row["balance_command"] or "/balance",
            status=SupplierStatus(row["status"]),
            last_scan=(
                datetime.fromisoformat(row["last_scan"])
                if row["last_scan"] else None
            ),
            total_orders=row["total_orders"],
            total_spent=row["total_spent"],
            notes=row["notes"] or "",
        )

    @staticmethod
    def _row_to_balance_log(row) -> BalanceLog:
        return BalanceLog(
            id=row["id"],
            supplier_id=row["supplier_id"],
            action=row["action"],
            amount=row["amount"],
            balance_before=row["balance_before"],
            balance_after=row["balance_after"],
            related_order_id=row["related_order_id"],
            timestamp=(
                datetime.fromisoformat(row["timestamp"])
                if row["timestamp"] else None
            ),
            notes=row["notes"] or "",
        )
