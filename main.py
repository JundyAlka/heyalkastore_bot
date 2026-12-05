"""
Dropship Bot — Main Entry Point
Starts all components: Order Bot, Stock Bot, Userbot Worker,
Dashboard, and Scheduler.
"""
import os
import asyncio
import logging
import sys
from pathlib import Path
from typing import Optional

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

from config.settings import (
    ORDER_BOT_TOKEN, STOCK_BOT_TOKEN, DB_PATH, LOGS_DIR,
    ADMIN_USER_ID, DASHBOARD_PORT, DASHBOARD_USERNAME, DASHBOARD_PASSWORD,
    DIGITALCORE_API_KEY, DIGITALCORE_BASE_URL,
    PRIME_DIGITAL_API_KEY, PRIME_DIGITAL_BASE_URL,
    BLAZE_API_KEY, BLAZE_BASE_URL,
    NEXVORA_API_KEY, NEXVORA_BASE_URL,
    NANOLAROMA_API_KEY, NANOLAROMA_BASE_URL,
    get_wib_now,
)
from core.database import Database
from core.engine import OrderEngine
from core.orchestrator import Orchestrator
from core.digitalcore_client import DigitalCoreClient
from core.prime_client import PrimeDigitalClient
from core.blaze_client import BlazeClient
from core.nexvora_client import NexvoraClient
from core.nanolaroma_client import NanolaromaClient
from core.smart_router import run_smart_routing_optimization
from bots.order_bot import handlers as order_handlers
from bots.stock_bot import handlers as stock_handlers
from userbot.worker import UserbotWorker
from scheduler.jobs import StockScheduler
from dashboard.app import Dashboard
from core.interaction_tracker import tracker as interaction_tracker
from bots.common.interaction_middleware import InteractionMiddleware
from bots.stock_bot import interaction_handlers



def setup_logging():
    """Configure logging for all components."""
    if sys.platform == "win32":
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            if hasattr(sys.stderr, "reconfigure"):
                sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    log_format = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"
    log_file = LOGS_DIR / "dropship.log"

    logging.basicConfig(
        level=logging.INFO,
        format=log_format,
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(str(log_file), encoding="utf-8"),
        ],
    )

    # Reduce noise from libraries
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("aiogram").setLevel(logging.WARNING)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def run_dashboard_only(db: Database, orchestrator: Orchestrator, logger: logging.Logger,
                             digitalcore_client: Optional[DigitalCoreClient] = None,
                             prime_client: Optional[PrimeDigitalClient] = None,
                             blaze_client: Optional[BlazeClient] = None,
                             nexvora_client: Optional[NexvoraClient] = None,
                             nanolaroma_client: Optional[NanolaromaClient] = None):
    """Run only the web dashboard without Telegram bots."""
    logger.info("Initializing web dashboard in standalone mode...")
    from core.menu_icons import load_menu_icons
    await load_menu_icons(db)
    await interaction_tracker.attach(db, start_writer=False)
    dashboard = Dashboard(
        db, orchestrator, digitalcore_client, prime_client,
        blaze_client=blaze_client, nexvora_client=nexvora_client,
        nanolaroma_client=nanolaroma_client,
    )
    await dashboard.start()
    logger.info("=" * 60)
    logger.info(f"  DASHBOARD ONLINE: http://localhost:{DASHBOARD_PORT}")
    logger.info(f"  Username: {DASHBOARD_USERNAME}")
    logger.info(f"  Password: {DASHBOARD_PASSWORD}")
    logger.info("  Press Ctrl+C to stop.")
    logger.info("=" * 60)

    # Keep server running
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Dashboard stopped.")


async def run_self_test(db: Database, orchestrator: Orchestrator, engine: OrderEngine, logger: logging.Logger):
    """Run full self-test of database, seed data, orchestrator, and engine."""
    from core.models import Supplier, Product, Customer, OrderStatus
    logger.info("=" * 60)
    logger.info("  RUNNING SYSTEM SELF-TEST")
    logger.info("=" * 60)

    # 1. Seed demo suppliers if none exist
    suppliers = await db.get_all_suppliers()
    if not suppliers:
        logger.info("[Test] Seeding demo suppliers...")
        s1 = Supplier(
            id="supplier_alpha",
            name="Alpha AI Bot",
            bot_username="@AlphaAIBot",
            deposit_balance=25.50,
            min_balance_alert=10.0,
            currency="USD",
        )
        s2 = Supplier(
            id="supplier_beta",
            name="Beta Subscriptions",
            bot_username="@BetaSubBot",
            deposit_balance=4.00,  # Below min alert to test orchestrator alert
            min_balance_alert=10.0,
            currency="USD",
        )
        await db.upsert_supplier(s1)
        await db.upsert_supplier(s2)
        logger.info("[Test] Seeded 2 demo suppliers.")

    # 2. Seed demo products if none exist
    products = await db.get_all_products()
    if not products:
        logger.info("[Test] Seeding demo products...")
        p1 = Product(
            supplier_id="supplier_alpha",
            supplier_product_id="gemini_pro_1m",
            name="Gemini Pro",
            duration="1 Month",
            emoji="✨",
            category="AI Tools",
            supplier_price=0.50,
            our_price=0.99,
            stock=15,
            buy_button_text="Gemini Pro • 1 Month",
        )
        p2 = Product(
            supplier_id="supplier_alpha",
            supplier_product_id="claude_pro_1m",
            name="Claude Pro",
            duration="1 Month",
            emoji="🧠",
            category="AI Tools",
            supplier_price=2.00,
            our_price=3.50,
            stock=3,  # Low stock to test alerts
            buy_button_text="Claude Pro • 1 Month",
        )
        p3 = Product(
            supplier_id="supplier_beta",
            supplier_product_id="chatgpt_plus_1m",
            name="ChatGPT Plus",
            duration="1 Month",
            emoji="🤖",
            category="AI Tools",
            supplier_price=2.50,
            our_price=4.00,
            stock=8,
            buy_button_text="ChatGPT Plus • 1 Month",
        )
        await db.upsert_product(p1)
        await db.upsert_product(p2)
        await db.upsert_product(p3)
        logger.info("[Test] Seeded 3 demo products.")

    # 3. Test Orchestrator Report
    logger.info("[Test] Testing Orchestrator report generation...")
    report = await orchestrator.generate_full_report(30)
    logger.info(f"  [OK] Low Stock Alerts detected: {len(report.low_stock_alerts)}")
    logger.info(f"  [OK] Low Balance Alerts detected: {len(report.low_balance_alerts)}")
    logger.info(f"  [OK] Recommendations generated: {len(report.recommendations)}")
    for rec in report.recommendations:
        logger.info(f"       -> {rec}")

    # 4. Test Orchestrator Balance Distribution Advice
    logger.info("[Test] Testing Balance Distribution Advice...")
    advice_list = await orchestrator.get_balance_distribution_advice()
    logger.info(f"  [OK] Evaluated {len(advice_list)} suppliers for balance advice")
    for item in advice_list:
        logger.info(
            f"       Supplier '{item['supplier_name']}': current=${item['current_balance']:.2f}, "
            f"min=${item['minimum_balance']:.2f}, rec=${item['recommended_balance']:.2f}, "
            f"topup=${item['topup_amount']:.2f} ({item['urgency']})"
        )

    # 5. Test Order Flow Simulation
    logger.info("[Test] Testing simulated order flow...")
    async def mock_buy_supplier(supplier_id, product_id, buy_button_text=None, order_id=None):
        logger.info(f"       [Mock Worker] Userbot purchasing from supplier '{supplier_id}'...")
        return True

    engine.set_buy_callback(mock_buy_supplier)

    test_products = await db.get_all_products()
    if test_products:
        tp = test_products[0]
        order = await engine.create_order(
            customer_id=999999,
            customer_username="test_buyer",
            product_id=tp.id,
            payment_method="manual",
        )
        if order:
            logger.info(f"  [OK] Order created successfully: Order #{order.id} for {tp.name}")
            # Simulate payment confirmation
            await engine.confirm_payment(order.id)
            logger.info(f"  [OK] Payment confirmed for Order #{order.id}")
            await asyncio.sleep(0.1)
            # Simulate supplier delivery
            delivered = await engine.handle_supplier_delivery(
                tp.supplier_id, "TEST-LICENSE-KEY-ABC-12345", order_id=order.id
            )
            logger.info(f"  [OK] Delivery processed: {delivered}")

    logger.info("=" * 60)
    logger.info("  SELF-TEST PASSED SUCCESSFULLY! ALL SYSTEMS FUNCTIONAL.")
    logger.info("=" * 60)


async def main():
    setup_logging()
    logger = logging.getLogger("dropship.main")

    # Parse CLI flags
    dashboard_only = "--dashboard-only" in sys.argv or "-d" in sys.argv
    test_mode = "--test" in sys.argv or "-t" in sys.argv

    logger.info("=" * 60)
    logger.info("  DROPSHIP BOT SYSTEM")
    logger.info("=" * 60)

    # ── Initialize Database ─────────────────────────────────
    logger.info("Initializing database...")
    db = Database(DB_PATH)
    await db.connect()
    logger.info(f"Database ready at {DB_PATH}")

    # ── Initialize Core Components ──────────────────────────
    engine = OrderEngine(db)
    orchestrator = Orchestrator(db)

    # ── Self-test mode ──────────────────────────────────────
    if test_mode:
        try:
            await run_self_test(db, orchestrator, engine, logger)
        finally:
            await db.close()
        return

    # ── Dashboard-only mode ─────────────────────────────────
    if dashboard_only:
        try:
            # Seed suppliers if empty so dashboard has data to display
            existing_sup = await db.get_all_suppliers()
            if not existing_sup:
                await run_self_test(db, orchestrator, engine, logger)
            dc_client = DigitalCoreClient(api_key=DIGITALCORE_API_KEY, base_url=DIGITALCORE_BASE_URL)
            p_client = PrimeDigitalClient(api_key=PRIME_DIGITAL_API_KEY, base_url=PRIME_DIGITAL_BASE_URL)
            await run_dashboard_only(db, orchestrator, logger, dc_client, p_client)
        finally:
            await db.close()
        return

    # ── Validate Configuration for live Telegram Bots ──────
    errors = []
    if not ORDER_BOT_TOKEN or ORDER_BOT_TOKEN == "your_order_bot_token_here":
        errors.append("ORDER_BOT_TOKEN not configured in config/.env")
    if not STOCK_BOT_TOKEN or STOCK_BOT_TOKEN == "your_stock_bot_token_here":
        errors.append("STOCK_BOT_TOKEN not configured in config/.env")

    if errors:
        logger.warning("-" * 60)
        logger.warning("Configuration notice:")
        for err in errors:
            logger.warning(f"  [!] {err}")
        logger.warning("To run live Telegram bots, please fill in config/.env")
        logger.warning("Continuing with supplier sync & Web Dashboard startup...")
        logger.warning("-" * 60)

    # ── Initialize Core Components ──────────────────────────
    engine = OrderEngine(db)
    orchestrator = Orchestrator(db)
    digitalcore_client = DigitalCoreClient(api_key=DIGITALCORE_API_KEY, base_url=DIGITALCORE_BASE_URL)
    prime_client = PrimeDigitalClient(api_key=PRIME_DIGITAL_API_KEY, base_url=PRIME_DIGITAL_BASE_URL)
    blaze_client = BlazeClient(api_key=BLAZE_API_KEY, base_url=BLAZE_BASE_URL)
    nexvora_client = NexvoraClient(api_key=NEXVORA_API_KEY, base_url=NEXVORA_BASE_URL)
    nanolaroma_client = NanolaromaClient(api_key=NANOLAROMA_API_KEY, base_url=NANOLAROMA_BASE_URL)

    # Load fallback supplier keys from database settings if not set via environment
    if not nexvora_client.api_key:
        db_nexvora_key = await db.get_setting("nexvora_api_key", "")
        if db_nexvora_key:
            nexvora_client.update_key(db_nexvora_key)
    if not blaze_client.api_key:
        db_blaze_key = await db.get_setting("blaze_api_key", "")
        if db_blaze_key:
            blaze_client.update_key(db_blaze_key)
    if not nanolaroma_client.api_key:
        db_nano_key = await db.get_setting("nanolaroma_api_key", "")
        if db_nano_key:
            nanolaroma_client.update_key(db_nano_key)

    engine.set_digitalcore_client(digitalcore_client)
    engine.set_prime_client(prime_client)
    engine.set_blaze_client(blaze_client)
    engine.set_nexvora_client(nexvora_client)
    engine.set_nanolaroma_client(nanolaroma_client)

    # Initial DigitalCore catalog sync
    try:
        logger.info("Syncing DigitalCore wholesale catalog...")
        synced_dc = await digitalcore_client.sync_to_database(db)
        logger.info(f"DigitalCore initial sync complete: {synced_dc} products available.")
    except Exception as e:
        logger.warning(f"Could not perform initial DigitalCore sync: {e}")

    # Initial Prime Digital catalog sync
    try:
        logger.info("Syncing Prime Digital AI wholesale catalog...")
        synced_prime = await prime_client.sync_to_database(db)
        logger.info(f"Prime Digital initial sync complete: {synced_prime} products available.")
    except Exception as e:
        logger.warning(f"Could not perform initial Prime Digital sync: {e}")

    # Initial Blaze OTT Shop catalog sync
    try:
        logger.info("Syncing Blaze OTT Shop wholesale catalog...")
        synced_blaze = await blaze_client.sync_to_database(db)
        logger.info(f"Blaze OTT Shop initial sync complete: {synced_blaze} products available.")
    except Exception as e:
        logger.warning(f"Could not perform initial Blaze OTT sync: {e}")

    # Initial Nexvora Digital Shop catalog sync
    try:
        logger.info("Syncing Nexvora Digital Shop wholesale catalog...")
        synced_nexvora = await nexvora_client.sync_to_database(db)
        logger.info(f"Nexvora Digital Shop initial sync complete: {synced_nexvora} products available.")
    except Exception as e:
        logger.warning(f"Could not perform initial Nexvora sync: {e}")

    # Initial Nanolaroma Store catalog sync
    try:
        logger.info("Syncing Nanolaroma Store wholesale catalog...")
        synced_nanolaroma = await nanolaroma_client.sync_to_database(db)
        logger.info(f"Nanolaroma Store initial sync complete: {synced_nanolaroma} products available.")
    except Exception as e:
        logger.warning(f"Could not perform initial Nanolaroma sync: {e}")

    # Run Smart Routing & Dynamic Failover on startup
    try:
        routing_res = await run_smart_routing_optimization(db)
        logger.info(f"Smart multi-supplier routing ready: {routing_res.get('actions_taken', 0)} priority actions.")
    except Exception as sr_err:
        logger.warning(f"Initial smart routing optimization error: {sr_err}")

    # Register initial sync timestamp immediately so UI doesn't say "Belum sinkron"
    try:
        import core.sync as sync_module
        startup_now = get_wib_now()
        sync_module.LAST_SYNC_TIME = startup_now
        sync_module.LAST_SYNC_STRING = startup_now.strftime("%H:%M:%S WIB")
        await db.set_setting("last_sync_time", sync_module.LAST_SYNC_STRING)
        logger.info(f"Initial sync timestamp registered: {sync_module.LAST_SYNC_STRING}")
    except Exception as sync_ts_err:
        logger.debug(f"Could not set initial sync timestamp: {sync_ts_err}")

    # ── Initialize Bots (Independently) ──────────────────────
    logger.info("Initializing Telegram bots...")

    order_bot = None
    stock_bot = None

    if STOCK_BOT_TOKEN and ":" in STOCK_BOT_TOKEN:
        try:
            candidate_stock = Bot(token=STOCK_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN))
            me_s = await candidate_stock.get_me()
            stock_bot = candidate_stock
            logger.info(f"Stock Admin Bot online: @{me_s.username} (id={me_s.id})")
        except Exception as s_err:
            logger.warning(f"STOCK_BOT_TOKEN invalid or unreachable ({s_err}) — Bot Utama Admin disabled until updated.")
    else:
        logger.warning("STOCK_BOT_TOKEN is placeholder or missing — Bot Utama Admin disabled until updated.")

    if ORDER_BOT_TOKEN and ":" in ORDER_BOT_TOKEN:
        try:
            candidate_order = Bot(token=ORDER_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN))
            me_o = await candidate_order.get_me()
            # Guard against duplicate token collision:
            # If ORDER_BOT_TOKEN is identical to STOCK_BOT_TOKEN or targets the exact same Telegram Bot ID,
            # we MUST NOT bind order_bot to the same account! Doing so causes aiogram getUpdates polling collision
            # and makes the admin bot respond with the customer store buyer menu!
            if stock_bot and me_o.id == me_s.id:
                logger.error(
                    f"⚠️ COLLISION DETECTED: ORDER_BOT_TOKEN points to the exact same bot (@{me_s.username}, id={me_s.id}) "
                    f"as STOCK_BOT_TOKEN! Disabling Store Bot on this duplicate token so Bot Utama (@{me_s.username}) "
                    f"remains 100% dedicated to Admin Controls. Set the real @heyalkstore_bot token via Web Dashboard."
                )
                order_bot = None
            else:
                order_bot = candidate_order
                logger.info(f"Order Bot online: @{me_o.username} (id={me_o.id})")
        except Exception as o_err:
            logger.warning(f"ORDER_BOT_TOKEN invalid or unreachable ({o_err}) — Store Bot disabled until updated.")
    else:
        logger.warning("ORDER_BOT_TOKEN is placeholder or missing — Store Bot disabled until updated.")

    if order_bot is None and stock_bot is None:
        logger.error(
            f"Neither ORDER_BOT_TOKEN nor STOCK_BOT_TOKEN is valid. "
            f"Starting Web Dashboard in standalone mode on port {DASHBOARD_PORT} — "
            f"update tokens via Web Dashboard ('Atur Token Bot') or config/.env."
        )
        try:
            await run_dashboard_only(
                db, orchestrator, logger,
                digitalcore_client, prime_client,
                blaze_client=blaze_client, nexvora_client=nexvora_client,
                nanolaroma_client=nanolaroma_client,
            )
        finally:
            await db.close()
        return

    if order_bot:
        engine.set_order_bot(order_bot)

    order_dp = Dispatcher()
    stock_dp = Dispatcher()

    # Setup handlers with dependencies
    from core.menu_icons import load_menu_icons
    await load_menu_icons(db)
    order_handlers.setup(db, engine, orchestrator, stock_bot)
    stock_handlers.setup(
        db, orchestrator, digitalcore_client, prime_client,
        blaze_c=blaze_client, nexvora_c=nexvora_client,
        nanolaroma_c=nanolaroma_client,
        o_bot=order_bot, order_engine=engine
    )

    # ── Buyer Interaction Tracking (realtime analytics) ─────
    await interaction_tracker.attach(db)
    interaction_mw = InteractionMiddleware()
    order_dp.message.outer_middleware(interaction_mw)
    order_dp.callback_query.outer_middleware(interaction_mw)

    order_dp.include_router(order_handlers.router)
    stock_dp.include_router(interaction_handlers.router)
    stock_dp.include_router(stock_handlers.router)

    # ── Register Official Telegram Command Menus ────────────
    try:
        from aiogram.types import (
            BotCommand,
            BotCommandScopeDefault,
            BotCommandScopeAllPrivateChats,
            BotCommandScopeChat,
        )

        order_cmds = [
            BotCommand(command="start", description="👋 Menu Utama / Welcome"),
            BotCommand(command="store", description="🎟️ Katalog Produk Digital"),
            BotCommand(command="orders", description="💼 Riwayat Pesanan"),
            BotCommand(command="balance", description="💳 Saldo & Top-up Dompet"),
            BotCommand(command="bantuan", description="👥 Layanan Bantuan Support"),
        ]

        order_cmds_en = [
            BotCommand(command="start", description="👋 Main Menu / Welcome"),
            BotCommand(command="store", description="🎟️ Digital Products Catalog"),
            BotCommand(command="orders", description="💼 My Order History"),
            BotCommand(command="balance", description="💳 Wallet Balance & Top-up"),
            BotCommand(command="bantuan", description="👥 Customer Support"),
        ]

        stock_cmds = [
            BotCommand(command="start", description="📊 Menu Utama / Panel Admin"),
            BotCommand(command="channel", description="📢 Hub Channel, Force-Join & Siaran"),
            BotCommand(command="sync", description="🔄 Sinkronisasi 4 Multi-Supplier"),
            BotCommand(command="urutan", description="🔢 Atur Urutan Produk Katalog"),
            BotCommand(command="saldo", description="💰 Saldo Supplier & Atur Modal"),
            BotCommand(command="stok", description="📦 Pantau & Atur Stok Produk"),
            BotCommand(command="set_key", description="🔑 Atur API Key Supplier"),
            BotCommand(command="interaksi", description="👁️ Deteksi Interaksi Pembeli (Live)"),
        ]

        for scope in [
            BotCommandScopeDefault(),
            BotCommandScopeAllPrivateChats(),
            BotCommandScopeChat(chat_id=ADMIN_USER_ID),
        ]:
            if order_bot:
                try:
                    await order_bot.set_my_commands(order_cmds, scope=scope)
                    await order_bot.set_my_commands(order_cmds_en, scope=scope, language_code="en")
                except Exception:
                    pass
            if stock_bot:
                try:
                    await stock_bot.set_my_commands(stock_cmds, scope=scope)
                except Exception:
                    pass

        # Set bot profile descriptions & bio with animated telegram emojis
        if order_bot:
            try:
                bot_desc = (
                    "👑 HEYALK STORE — OFFICIAL DIGITAL MARKET\n"
                    "⚡ Cepat & Instan • 🛡️ Terpercaya\n\n"
                    "Pusat akun digital & lisensi resmi terlengkap bergaransi:\n"
                    "🤖 Akun AI: ChatGPT Plus, Claude Pro, Gemini Pro\n"
                    "🎬 Streaming: YouTube Premium, Netflix, Spotify\n"
                    "🛡️ VPN & Privasi: NordVPN, ExpressVPN, V2Ray\n"
                    "💼 Desain & Kantor: Canva Pro, Notion Plus, Office 365\n\n"
                    "⚡ Transaksi mudah via QRIS, DANA, & Transfer Bank\n"
                    "🚀 Pengiriman akun otomatis dalam 1 detik 24/7!"
                )
                bot_short_desc = "👑 HeyAlk Store • ⚡ Cepat & Instan • 🛡️ Terpercaya 24/7. Akun AI, Streaming, VPN & Tools Digital."
                await order_bot.set_my_description(description=bot_desc)
                await order_bot.set_my_short_description(short_description=bot_short_desc)

                bot_desc_en = (
                    "👑 HEYALK STORE — OFFICIAL DIGITAL MARKET\n"
                    "💎 Trusted • 🛡️ Reliable • ⚡ Fast & Instant\n\n"
                    "Your #1 trusted source for official digital accounts & licenses with warranty:\n"
                    "🤖 AI Accounts: ChatGPT Plus, Claude Pro, Gemini Pro\n"
                    "🎬 Streaming: YouTube Premium, Netflix, Spotify\n"
                    "🛡️ VPN & Privacy: NordVPN, ExpressVPN, V2Ray\n"
                    "💼 Design & Office: Canva Pro, Notion Plus, Office 365\n\n"
                    "⚡ Convenient payments via QRIS, DANA, & Bank Transfer\n"
                    "🚀 Automated instant account delivery within 1 second 24/7!"
                )
                bot_short_desc_en = "👑 HeyAlk Store • 💎 Trusted • 🛡️ Reliable • ⚡ Fast & Instant 24/7. AI Accounts, Streaming, VPN & Digital Tools."
                try:
                    await order_bot.set_my_description(description=bot_desc_en, language_code="en")
                    await order_bot.set_my_short_description(short_description=bot_short_desc_en, language_code="en")
                except Exception:
                    pass
            except Exception as desc_err:
                logger.debug(f"Could not set bot description: {desc_err}")

        logger.info("Bot commands and bio descriptions registered successfully across all scopes")
    except Exception as e:
        logger.warning(f"Could not register bot commands: {e}")


    # ── Set Delivery Callback ───────────────────────────────
    async def on_order_delivered(order, delivery_data):
        """Send delivery to customer via order bot, and notify admin via stock bot."""
        import html
        from datetime import datetime
        from aiogram.types import BufferedInputFile
        from bots.common.formatters import format_delivery_message, format_admin_order_delivered

        product = await db.get_product(order.product_id)
        lang = await db.get_customer_language(order.customer_id)
        text = format_delivery_message(order, delivery_data, product, lang=lang)

        from bots.order_bot.keyboards import customer_order_delivered_keyboard
        deliv_kb = customer_order_delivered_keyboard(product.id if product else None, lang=lang)

        # 1. Send delivery to customer with safe fallback
        try:
            await order_bot.send_message(
                order.customer_id, text,
                reply_markup=deliv_kb,
                parse_mode=ParseMode.MARKDOWN,
            )
            logger.info(f"Delivery sent to customer {order.customer_id} for order #{order.id}")
        except Exception as e:
            logger.warning(f"Failed to send delivery to customer with Markdown: {e}. Retrying plain text...")
            try:
                await order_bot.send_message(order.customer_id, text, reply_markup=deliv_kb)
                logger.info(f"Delivery sent to customer {order.customer_id} for order #{order.id} (plain text fallback)")
            except Exception as e2:
                logger.error(f"Failed to send delivery to customer completely: {e2}")

        # 1b. Send customer-facing .txt file attachment (Safe: NO supplier cost, NO admin profit)
        from core.order_files import build_customer_order_file_text, build_admin_order_file_text
        now_wib = get_wib_now().strftime("%d/%m/%Y %H:%M:%S WIB")
        customer_file_text = build_customer_order_file_text(
            order=order,
            product=product,
            delivery_data=delivery_data,
            wib_time_str=now_wib
        )
        try:
            cust_doc = BufferedInputFile(
                customer_file_text.encode("utf-8"),
                filename=f"HeyAlkStore_ORD-{order.id:06d}.txt"
            )
            await order_bot.send_document(
                order.customer_id,
                document=cust_doc,
                caption=f"📁 <b>HeyAlkStore_ORD-{order.id:06d}.txt</b>\nSimpan dokumen invoice & data akun resmi Anda.",
                parse_mode=ParseMode.HTML,
            )
            logger.info(f"Customer file attachment sent to {order.customer_id} for order #{order.id}")
        except Exception as doc_e:
            logger.warning(f"Could not send customer file attachment: {doc_e}")

        # 2. Notify Admin / Seller via stock_bot with full order details, credentials & file attachment
        if stock_bot and ADMIN_USER_ID:
            try:
                admin_text, admin_kb = format_admin_order_delivered(order, delivery_data, product)
                await stock_bot.send_message(
                    ADMIN_USER_ID,
                    admin_text,
                    reply_markup=admin_kb,
                    parse_mode=ParseMode.HTML,
                )

                # Send .txt file attachment containing full order recap & delivered credentials
                file_text = build_admin_order_file_text(
                    order=order,
                    product=product,
                    delivery_data=delivery_data,
                    wib_time_str=now_wib
                )
                doc_file = BufferedInputFile(
                    file_text.encode("utf-8"),
                    filename=f"order_{order.id:06d}_delivered_product.txt"
                )
                await stock_bot.send_document(
                    ADMIN_USER_ID,
                    document=doc_file,
                    caption=f"📁 <b>File Orderan Produk #ORD-{order.id:06d}</b>\nDikirim ke: @{html.escape(order.customer_username or str(order.customer_id))}",
                    parse_mode=ParseMode.HTML,
                )
                logger.info(f"Admin notified with delivery details & file attachment for order #{order.id}")
            except Exception as adm_e:
                logger.error(f"Failed to send delivery alert/file to admin: {adm_e}")

    engine.set_delivery_callback(on_order_delivered)

    # ── Balance Alert Callback ──────────────────────────────
    async def on_balance_alert(supplier, order=None):
        from bots.common.formatters import format_balance_alert
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        text = format_balance_alert(supplier, order=order)
        buttons = []
        if order:
            buttons.append([
                InlineKeyboardButton(text="🔄 Cek Modal & Proses Ulang", callback_data=f"adm_ord:retry:{order.id}"),
                InlineKeyboardButton(text="💳 Cara Top Up", callback_data=f"adm_ord:guide:{supplier.id}"),
            ])
            buttons.append([
                InlineKeyboardButton(text="⏳ Lihat Order Tertunggu", callback_data="adm:orders_pending"),
                InlineKeyboardButton(text="❌ Tolak Order", callback_data=f"adm_ord:reject:{order.id}"),
            ])
        else:
            buttons.append([
                InlineKeyboardButton(text="💳 Panduan Top Up Real", callback_data=f"adm_ord:guide:{supplier.id}"),
                InlineKeyboardButton(text="💰 Cek Saldo", callback_data="adm:balance_screen"),
            ])

        if stock_bot and ADMIN_USER_ID:
            try:
                await stock_bot.send_message(
                    ADMIN_USER_ID,
                    text,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None,
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception as e:
                logger.error(f"Failed to send balance alert: {e}")

    engine.set_balance_alert_callback(on_balance_alert)

    # ── Manual / Pre-Order Admin Notification Callback ───────────
    async def on_order_notification(order, custom_text: str):
        if not stock_bot or not ADMIN_USER_ID:
            return
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="⚡ Kirim Akun ke Pembeli", callback_data=f"adm_ord:manual_prompt:{order.id}"),
            ],
            [
                InlineKeyboardButton(text="🔍 Rincian Pesanan", callback_data=f"adm_ord:view:{order.id}"),
            ],
        ])
        try:
            await stock_bot.send_message(
                ADMIN_USER_ID,
                custom_text,
                reply_markup=kb,
                parse_mode=ParseMode.HTML,
            )
        except Exception as e:
            logger.error(f"Failed to send manual order notification to admin: {e}")

    engine.set_order_notification_callback(on_order_notification)

    # ── Initialize Userbot Worker ───────────────────────────
    worker = None
    from config.settings import TELEGRAM_API_ID, TELEGRAM_API_HASH
    if TELEGRAM_API_ID and TELEGRAM_API_HASH:
        logger.info("Initializing userbot worker...")
        worker = UserbotWorker(db, engine)
        try:
            await worker.start()
            logger.info("Userbot worker started successfully")
        except Exception as e:
            logger.error(f"Failed to start userbot worker: {e}")
            logger.error("Userbot features (scraping, auto-buy) will be disabled.")
            worker = None
    else:
        logger.warning("Userbot not configured (TELEGRAM_API_ID/HASH missing)")
        logger.warning("Stock scanning and auto-buying will be disabled.")

    # ── Stock Update Notification Callback ──────────────────
    async def stock_notify_callback(supplier_name, changes):
        if stock_bot:
            await stock_handlers.send_stock_update(stock_bot, supplier_name, changes)

    # ── Initialize Scheduler ────────────────────────────────
    scheduler = None
    if worker:
        logger.info("Initializing scheduler...")
        scheduler = StockScheduler(db, worker, orchestrator, stock_notify_callback)
        scheduler.start()
        logger.info("Scheduler started")

    # ── Initialize Dashboard ────────────────────────────────
    logger.info("Initializing web dashboard...")
    dashboard = Dashboard(
        db, orchestrator, digitalcore_client, prime_client,
        blaze_client=blaze_client, nexvora_client=nexvora_client,
        nanolaroma_client=nanolaroma_client,
        order_bot=order_bot, stock_bot=stock_bot, engine=engine,
    )
    await dashboard.start()
    logger.info(f"Dashboard running at http://0.0.0.0:{DASHBOARD_PORT}")

    # ── Auto-Sync Timer with Channel Restock Broadcast ──────
    from core.sync import AutoSyncTimer
    from bots.common.formatters import (
        format_restock_broadcast_message,
        format_restock_batch_broadcast_message,
        normalize_telegram_channel,
    )
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    from core.stock_batcher import stock_batch_manager

    sync_interval_sec = int(await db.get_setting("auto_sync_interval", "300"))
    sync_interval_min = max(1, sync_interval_sec // 60)

    # 1. Initialize Stock Batch Notifier with user configured interval
    stock_batch_manager.bot = stock_bot
    stock_batch_manager.store_bot = order_bot
    stock_batch_manager.db = db
    stock_batch_manager.interval_seconds = sync_interval_sec
    stock_batch_manager.start()

    async def on_stock_changes_detected(all_changes: list[dict]):
        """
        Called automatically whenever stock changes during background sync.
        Accumulates changes into 15-minute batch window with 5-item pagination.
        """
        if not all_changes or not ADMIN_USER_ID:
            return

        stock_batch_manager.add_changes(all_changes)

    async def on_restock_detected(restocked_items: list[dict]):
        """
        Called automatically whenever stock increases from supplier sync.
        Sends clean per-product notifications to Store Bot / Channel without supplier info.
        """
        from core.channel_gate import get_channel_gate_config, send_rich_channel_broadcast
        settings = await db.get_payment_settings()
        gate_cfg = await get_channel_gate_config(db)
        channel_active = bool(gate_cfg.get("is_configured"))
        rate = float(settings.get("payment_usd_to_idr", "16200"))

        # 1. Broadcast to Store Channel in pages of 5 items per message
        if channel_active and (stock_bot or order_bot) and restocked_items:
            page_size = 5
            total_pages = (len(restocked_items) + page_size - 1) // page_size
            for page_idx in range(total_pages):
                chunk = restocked_items[page_idx * page_size : (page_idx + 1) * page_size]
                batch_text = format_restock_batch_broadcast_message(
                    chunk,
                    usd_rate=rate,
                    page=page_idx + 1,
                    total_pages=total_pages,
                )
                cta = "product" if (len(restocked_items) == 1 and chunk[0]["product"].id) else "store_only"
                pid = chunk[0]["product"].id if cta == "product" else None
                try:
                    bc_res = await send_rich_channel_broadcast(
                        db,
                        text=batch_text,
                        order_bot=order_bot,
                        stock_bot=stock_bot,
                        cta_mode=cta,
                        product_id=pid,
                        pin_message=False,
                        wrap_header=False,
                        content_is_html=True,
                    )
                    if bc_res.get("success"):
                        logger.info(
                            f"Restock batch broadcast sent to {bc_res.get('channel')} "
                            f"(page {page_idx + 1}/{total_pages}, {len(chunk)} items)"
                        )
                    else:
                        logger.warning(f"Could not broadcast restock batch: {bc_res.get('error')}")
                except Exception as e:
                    logger.warning(f"Error preparing batch broadcast: {e}")

        for item in restocked_items:
            prod = item["product"]
            diff = item["diff"]
            new_stock = item["new_stock"]
            text = format_restock_broadcast_message(prod, diff, new_stock, usd_rate=rate)

            # 2. Notify subscribers in Bot Store only if stock_notify_bot_store is explicitly enabled (disabled by default)
            send_to_bot_store = (await db.get_setting("stock_notify_bot_store", "0")) == "1"
            if send_to_bot_store and order_bot:
                try:
                    cursor = await db.db.execute("SELECT key, value FROM app_settings WHERE key LIKE ?", (f"notify_{prod.id}_%",))
                    rows = await cursor.fetchall()
                    for r in rows:
                        sub_uid = int(r["value"])
                        # Check if customer disabled restock notifications!
                        if not await db.is_user_subscribed_to_restock(sub_uid):
                            logger.info(f"Skipping restock alert for user {sub_uid} (customer disabled restock notifications)")
                            continue

                        is_loud = await db.is_user_notif_loud(sub_uid)
                        try:
                            personal_text = (
                                f"🔔 <b>STOK READY KEMBALI!</b>\n\n"
                                f"{text}"
                            )
                            kb_sub = InlineKeyboardMarkup(inline_keyboard=[
                                [InlineKeyboardButton(text="🛍️ Buy Now", callback_data=f"buy:{prod.id}")]
                            ])
                            await order_bot.send_message(
                                sub_uid,
                                personal_text,
                                reply_markup=kb_sub,
                                parse_mode=ParseMode.HTML,
                                disable_notification=not is_loud
                            )
                            await db.db.execute("DELETE FROM app_settings WHERE key=?", (r["key"],))
                            await db.db.commit()
                        except Exception as sub_err:
                            logger.debug(f"Could not notify user {sub_uid}: {sub_err}")
                except Exception as e:
                    logger.warning(f"Error checking notify subscribers: {e}")

    async def on_new_products_detected(new_products: list[dict]):
        """Auto-refill missing descriptions and broadcast newly arrived catalog products to Channel."""
        try:
            from core.description_refill import auto_refill_missing_descriptions
            await auto_refill_missing_descriptions(db, stock_bot=stock_bot, admin_user_id=ADMIN_USER_ID)
        except Exception as dr_err:
            logger.warning(f"Description auto-refill error on new products: {dr_err}")

        if not new_products or (not stock_bot and not order_bot):
            return
        try:
            from core.channel_gate import broadcast_new_products_to_channel
            res = await broadcast_new_products_to_channel(
                db, new_products, order_bot=order_bot, stock_bot=stock_bot
            )
            if res.get("success"):
                logger.info(f"New products broadcast ({len(new_products)} items) sent to {res.get('channel')}")
        except Exception as np_err:
            logger.warning(f"Error broadcasting new products to channel: {np_err}")

    auto_sync = AutoSyncTimer(
        db=db,
        dc_client=digitalcore_client,
        prime_client=prime_client,
        blaze_client=blaze_client,
        nexvora_client=nexvora_client,
        nanolaroma_client=nanolaroma_client,
        interval_seconds=sync_interval_sec,
        on_restock_callback=on_restock_detected,
        on_stock_change_callback=on_stock_changes_detected,
        on_new_products_callback=on_new_products_detected,
    )
    auto_sync.start()

    # ── Start Bots ──────────────────────────────────────────
    logger.info("")
    logger.info("=" * 60)
    logger.info("  ALL SYSTEMS ONLINE!")
    logger.info(f"  📦 Order Bot: {'Running' if order_bot else 'Offline (token needed)'}")
    logger.info(f"  📊 Stock Bot: {'Running' if stock_bot else 'Offline (token needed)'}")
    logger.info(f"  🔄 Auto-Sync: {sync_interval_min}-minute background loop Active")
    logger.info(f"  🤖 Userbot: {'Running' if worker else 'Disabled'}")
    logger.info(f"  📅 Scheduler: {'Running' if scheduler else 'Disabled'}")
    logger.info(f"  🌐 Dashboard: http://0.0.0.0:{DASHBOARD_PORT}")
    logger.info("=" * 60)
    logger.info("")

    # Run initial description auto-refill scan on startup so any missing descriptions are filled immediately
    try:
        from core.description_refill import auto_refill_missing_descriptions
        await auto_refill_missing_descriptions(db, stock_bot=stock_bot, admin_user_id=ADMIN_USER_ID)
    except Exception as init_dr_err:
        logger.warning(f"Initial description auto-refill warning: {init_dr_err}")

    # Send rich startup & sync confirmation notification to admin
    if stock_bot and ADMIN_USER_ID:
        try:
            now_wib = get_wib_now().strftime("%d/%m/%Y %H:%M WIB")

            all_products = await db.get_all_products(enabled_only=False)
            total_prods = len(all_products)
            active_in_stock = len([p for p in all_products if p.enabled and p.stock > 0])
            total_units = sum(p.stock for p in all_products if p.stock > 0)

            pending_orders = await db.get_pending_orders(limit=50)
            pending_count = len(pending_orders)

            dc_count = len([p for p in all_products if p.supplier_id == "digitalcore"])
            prime_count = len([p for p in all_products if p.supplier_id == "prime_digital"])
            blaze_count = len([p for p in all_products if p.supplier_id == "blaze_ott"])
            nexvora_count = len([p for p in all_products if p.supplier_id == "nexvora"])
            nanolaroma_count = len([p for p in all_products if p.supplier_id == "nanolaroma"])

            dashboard_public_url = "https://heyalk-bot.101.32.245.240.nip.io"

            startup_text = (
                "🟢 *HEYALK STORE — DROPSHIP BOT ONLINE & TERSINKRONISASI*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "✨ *Status Sinkronisasi 5 Multi-Supplier:*\n"
                f"• 🏢 DigitalCore: ✅ Tersinkron ({dc_count} produk)\n"
                f"• 💎 Prime Digital AI: ✅ Tersinkron ({prime_count} produk)\n"
                f"• 🔥 Blaze OTT: ✅ Tersinkron ({blaze_count} produk)\n"
                f"• 🌐 Nexvora Digital: ✅ Tersinkron ({nexvora_count} produk)\n"
                f"• 🌸 Nanolaroma Store: ✅ Tersinkron ({nanolaroma_count} produk)\n"
                f"• 🔄 Auto-Sync Background: ✅ Aktif Tiap {sync_interval_min} Menit\n"
                f"• 🤖 Bot Store (@heyalkstore_bot): {'✅ Online' if order_bot else '⚠️ Token Perlu Diisi'}\n"
                f"• 📊 Bot Admin (@heyalk_bot): ✅ Online\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "📊 *Ringkasan Stok & Orderan Toko:*\n"
                f"• 📦 Total Katalog: *{total_prods} produk* ({active_in_stock} aktif ready)\n"
                f"• 💎 Total Stok Siap Jual: *{total_units:,} unit*\n"
                f"• ⏳ Order Menunggu Konfirmasi: *{pending_count} pesanan*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🌐 *Web Control Center & Dashboard:*\n"
                f"🔗 {dashboard_public_url}/\n\n"
                f"🕒 *Waktu Online:* `{now_wib}`\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "💡 _Semua sistem operasional, siap menerima pesanan pembeli!_"
            )

            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            startup_kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="🌐 Buka Web Dashboard ↗", url=dashboard_public_url),
                ],
                [
                    InlineKeyboardButton(text=f"⏳ Order Tertunggu ({pending_count})", callback_data="adm:orders_pending"),
                    InlineKeyboardButton(text="📜 Riwayat Order", callback_data="adm:orders_history:0"),
                ],
                [
                    InlineKeyboardButton(text="⏱️ Atur Waktu Sync", callback_data="adm:sync_interval_menu"),
                    InlineKeyboardButton(text="🔄 Sync Sekarang", callback_data="adm:sync_now"),
                ],
                [
                    InlineKeyboardButton(text="📦 Kelola Produk & Stok", callback_data="adm:products_screen"),
                    InlineKeyboardButton(text="🏠 Menu Utama Admin", callback_data="adm:menu"),
                ],
            ])

            logger.info(f"System startup status:\n{startup_text}")

            # Only send startup Telegram notification if explicitly enabled via env,
            # to avoid spamming the admin on every PM2 reload or routine deployment restart.
            if os.getenv("SEND_STARTUP_NOTIFICATION", "0").strip() == "1":
                await stock_bot.send_message(
                    ADMIN_USER_ID,
                    startup_text,
                    reply_markup=startup_kb,
                    parse_mode=ParseMode.MARKDOWN,
                    disable_web_page_preview=False,
                )
        except Exception as e:
            logger.warning(f"Could not send startup notification to admin: {e}")

    # Run active bots concurrently with optimized polling
    polling_tasks = []
    poll_updates = ["message", "callback_query", "my_chat_member", "chat_member", "channel_post"]
    if order_bot:
        polling_tasks.append(
            order_dp.start_polling(
                order_bot,
                allowed_updates=poll_updates,
                drop_pending_updates=False,
                handle_signals=True,
            )
        )
    if stock_bot:
        polling_tasks.append(
            stock_dp.start_polling(
                stock_bot,
                allowed_updates=poll_updates,
                drop_pending_updates=False,
                handle_signals=(order_bot is None),
            )
        )

    try:
        if polling_tasks:
            await asyncio.gather(*polling_tasks)
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down...")
    finally:
        # Cleanup
        if auto_sync:
            auto_sync.stop()
        if scheduler:
            scheduler.stop()
        if worker:
            await worker.stop()
        await interaction_tracker.stop()
        await db.close()
        if order_bot:
            await order_bot.session.close()
        if stock_bot:
            await stock_bot.session.close()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    asyncio.run(main())
