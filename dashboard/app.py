"""
Web Dashboard — aiohttp-based admin panel for managing the dropship bot.
Provides real-time overview, supplier management, and analytics.
"""
import asyncio
import html
import json
import logging
import os
from pathlib import Path

import aiohttp
import aiohttp_jinja2
import jinja2
from aiohttp import web

import re
from datetime import datetime, timedelta
from typing import Optional
from core.models import OrderStatus
from core.database import Database
from core.orchestrator import Orchestrator
from core.digitalcore_client import DigitalCoreClient
from core.prime_client import PrimeDigitalClient
from core.blaze_client import BlazeClient
from core.nexvora_client import NexvoraClient
from core.nanolaroma_client import NanolaromaClient
from core.smart_router import get_clustered_products, run_smart_routing_optimization, RECENT_FAILOVERS
from core.sync import get_last_sync_time_str
from core.menu_icons import load_menu_icons, invalidate_icons_cache, DEFAULT_ICONS
from core.bot_panels import load_bot_panels, save_bot_panel, reset_bot_panel, get_all_panels_sync
from core.interaction_tracker import tracker as interaction_tracker
from core.channel_gate import (
    DEFAULT_CHANNEL_BIO,
    DEFAULT_CHANNEL_TITLE,
    build_admin_deep_link,
    build_auto_stock_promo_broadcast,
    build_welcome_pin_broadcast,
    get_bot_username,
    get_broadcast_history,
    get_channel_gate_config,
    get_promo_cta_flags,
    probe_channel_bot_health,
    resolve_store_bot_username,
    save_channel_gate_config,
    send_rich_channel_broadcast,
)
from config.settings import DASHBOARD_HOST, DASHBOARD_PORT, DASHBOARD_USERNAME, DASHBOARD_PASSWORD, ADMIN_USER_ID, get_wib_now

logger = logging.getLogger("dropship.dashboard")

STATIC_DIR = Path(__file__).parent / "static"
TEMPLATES_DIR = Path(__file__).parent / "templates"


def format_notif_time_indonesia(created_at_str: str) -> str:
    """Format timestamp into contextual Indonesian relative or absolute time with date and hour."""
    if not created_at_str:
        return "Baru saja"
    try:
        s = str(created_at_str).replace("T", " ").split(".")[0]
        dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
        now = get_wib_now()
        now_naive = now.replace(tzinfo=None) if hasattr(now, "tzinfo") and now.tzinfo else now
        dt_naive = dt.replace(tzinfo=None) if hasattr(dt, "tzinfo") and dt.tzinfo else dt

        diff = now_naive - dt_naive
        if dt_naive.date() == now_naive.date():
            secs = max(0, int(diff.total_seconds()))
            if secs < 60:
                return "Baru saja"
            elif secs < 3600:
                return f"{secs // 60}m lalu"
            return f"Hari ini, {dt_naive.strftime('%H:%M')} WIB"
        elif dt_naive.date() == (now_naive - timedelta(days=1)).date():
            return f"Kemarin, {dt_naive.strftime('%H:%M')} WIB"
        else:
            return dt_naive.strftime("%d/%m %H:%M WIB")
    except Exception:
        if len(str(created_at_str)) >= 16:
            return str(created_at_str)[5:16]
        return str(created_at_str) or "Baru saja"


def guess_product_emoji(name: str, category: str = "") -> str:
    """Smart heuristic mapping to assign authentic curated emojis."""
    n = (name or "").lower()
    c = (category or "").lower()
    if "chatgpt" in n or "gpt" in n or "openai" in n:
        return "🤖"
    elif "claude" in n or "anthropic" in n:
        return "🧠"
    elif "gemini" in n or "google one" in n:
        return "✨"
    elif "midjourney" in n or "dall-e" in n or "flux" in n:
        return "🎨"
    elif "lovable" in n or "bolt" in n or "v0" in n:
        return "💖"
    elif "replit" in n or "github" in n or "copilot" in n or "cursor" in n:
        return "💻"
    elif "youtube" in n:
        return "▶️"
    elif "spotify" in n:
        return "🎧"
    elif "netflix" in n or "disney" in n or "prime video" in n or "hbo" in n:
        return "🎬"
    elif "notion" in n:
        return "📓"
    elif "canva" in n:
        return "🎨"
    elif "figma" in n:
        return "📐"
    elif "adobe" in n or "photoshop" in n:
        return "🎨"
    elif "capcut" in n:
        return "🎬"
    elif "nordvpn" in n or "nord vpn" in n:
        return "🛡️"
    elif "hma" in n or "expressvpn" in n or "surfshark" in n:
        return "🛡️"
    elif "vpn" in n or "wireguard" in n:
        return "🔐"
    elif "v2ray" in n or "trojan" in n or "shadowsocks" in n:
        return "🚀"
    elif "duolingo" in n:
        return "🦉"
    elif "coursera" in n or "udemy" in n or "skillshare" in n:
        return "🎓"
    elif "elevenlabs" in n or "voice" in n or "tts" in n:
        return "🎙️"
    elif "apple" in n or "icloud" in n:
        return "🍏"
    elif "windows" in n or "office" in n or "microsoft" in n:
        return "🪟"
    elif "api" in n or "token" in n:
        return "⚡"
    elif "ai" in c:
        return "🤖"
    elif "streaming" in c:
        return "▶️"
    elif "vpn" in c:
        return "🛡️"
    elif "design" in c:
        return "🎨"
    elif "productivity" in c:
        return "📓"
    elif "education" in c:
        return "🦉"
    return "📦"


from core.currency import parse_smart_price



class Dashboard:
    """Web dashboard for admin management."""

    def __init__(self, db: Database, orchestrator: Orchestrator,
                 digitalcore_client: Optional[DigitalCoreClient] = None,
                 prime_client: Optional[PrimeDigitalClient] = None,
                 blaze_client: Optional[BlazeClient] = None,
                 nexvora_client: Optional[NexvoraClient] = None,
                 nanolaroma_client: Optional[NanolaromaClient] = None,
                 order_bot = None,
                 stock_bot = None,
                 engine = None):
        self.db = db
        self.orchestrator = orchestrator
        self.digitalcore_client = digitalcore_client
        self.prime_client = prime_client
        self.blaze_client = blaze_client
        self.nexvora_client = nexvora_client
        self.nanolaroma_client = nanolaroma_client
        self.order_bot = order_bot
        self.stock_bot = stock_bot
        self.engine = engine
        self.app = web.Application()
        self._setup_routes()
        self._setup_templates()

    def _setup_templates(self):
        aiohttp_jinja2.setup(
            self.app,
            loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)),
        )

    def _setup_routes(self):
        self.app.router.add_get("/", self.index)
        self.app.router.add_get("/api/stats", self.api_stats)
        self.app.router.add_get("/api/products", self.api_products)
        self.app.router.add_get("/api/product/{id}/detail", self.api_get_product_detail)
        self.app.router.add_post("/api/product/{id}/full", self.api_save_product_full)
        self.app.router.add_post("/api/product/{id}/reset-name", self.api_reset_product_name)
        self.app.router.add_post("/api/product/{id}/reset-description", self.api_reset_product_description)
        self.app.router.add_post("/api/product/{id}/autogen-description", self.api_autogen_product_description)
        self.app.router.add_post("/api/products/auto-refill-descriptions", self.api_auto_refill_descriptions)
        self.app.router.add_post("/api/products/reset-all-supplier-descriptions", self.api_reset_all_supplier_descriptions)
        self.app.router.add_post("/api/products/auto-fix-icons", self.api_auto_fix_icons)
        self.app.router.add_post("/api/products/auto-translate-names", self.api_auto_translate_names)
        self.app.router.add_post("/api/catalog/reorganize", self.api_reorganize_catalog)
        self.app.router.add_post("/api/products/custom/add", self.api_create_custom_product)
        self.app.router.add_post("/api/product/{id}/delete", self.api_delete_product)
        self.app.router.add_get("/api/suppliers", self.api_suppliers)
        self.app.router.add_post("/api/supplier/add", self.api_add_supplier)
        self.app.router.add_get("/api/orders", self.api_orders)
        self.app.router.add_get("/api/order/{id}/file", self.api_get_order_file)
        self.app.router.add_get("/api/order/{id}/download", self.api_download_order_file)
        self.app.router.add_post("/api/order/{id}/verify", self.api_verify_order)
        self.app.router.add_post("/api/order/{id}/reject", self.api_reject_order)
        self.app.router.add_get("/api/report", self.api_report)
        self.app.router.add_get("/api/balance-advice", self.api_balance_advice)
        self.app.router.add_get("/api/system/info", self.api_system_info)
        self.app.router.add_get("/api/system/summary", self.api_system_summary)
        self.app.router.add_get("/api/system/bot-tokens", self.api_get_bot_tokens)
        self.app.router.add_post("/api/system/bot-tokens", self.api_save_bot_tokens)
        self.app.router.add_get("/api/settings/payment", self.api_get_payment_settings)
        self.app.router.add_post("/api/settings/payment", self.api_save_payment_settings)
        self.app.router.add_post("/api/payment/tripay/callback", self.api_tripay_callback)
        self.app.router.add_post("/api/payment/midtrans/notification", self.api_midtrans_notification)
        self.app.router.add_post("/api/payment/dana/notification", self.api_dana_notification)
        self.app.router.add_post("/api/webhook/dana-notif", self.api_dana_notification)
        self.app.router.add_get("/api/payment/dana/notification", self.api_dana_notification_test)
        self.app.router.add_get("/api/webhook/dana-notif", self.api_dana_notification_test)
        self.app.router.add_get("/api/channel/config", self.api_get_channel_config)
        self.app.router.add_post("/api/channel/config", self.api_save_channel_config)
        self.app.router.add_get("/api/channel/health", self.api_check_channel_health)
        self.app.router.add_get("/api/broadcast/templates", self.api_get_broadcast_templates)
        self.app.router.add_post("/api/broadcast/auto-stock", self.api_broadcast_auto_stock)
        self.app.router.add_post("/api/broadcast/welcome-pin", self.api_broadcast_welcome_pin)
        self.app.router.add_post("/api/broadcast", self.api_broadcast_channel)
        self.app.router.add_post("/api/broadcast/test", self.api_test_broadcast_channel)
        self.app.router.add_post("/api/product/{id}/price", self.api_update_price)
        self.app.router.add_post("/api/product/{id}/adjust", self.api_adjust_product)
        self.app.router.add_post("/api/supplier/{id}/balance", self.api_supplier_balance)
        self.app.router.add_post("/api/sync/digitalcore", self.api_sync_digitalcore)
        self.app.router.add_post("/api/sync/prime", self.api_sync_prime)
        self.app.router.add_post("/api/sync/blaze", self.api_sync_blaze)
        self.app.router.add_post("/api/sync/all", self.api_sync_all)
        self.app.router.add_post("/api/settings/digitalcore_key", self.api_set_digitalcore_key)
        self.app.router.add_post("/api/settings/prime_key", self.api_set_prime_key)
        self.app.router.add_post("/api/settings/blaze_key", self.api_set_blaze_key)
        self.app.router.add_post("/api/settings/nexvora_key", self.api_set_nexvora_key)
        self.app.router.add_post("/api/sync/nexvora", self.api_sync_nexvora)
        self.app.router.add_post("/api/settings/nanolaroma_key", self.api_set_nanolaroma_key)
        self.app.router.add_post("/api/sync/nanolaroma", self.api_sync_nanolaroma)
        self.app.router.add_post("/api/webhook/nanolaroma", self.api_nanolaroma_webhook)
        self.app.router.add_get("/api/router/clusters", self.api_router_clusters)
        self.app.router.add_post("/api/router/optimize", self.api_router_optimize)
        self.app.router.add_post("/api/router/toggle", self.api_router_toggle)
        self.app.router.add_get("/api/reports/executive-briefing", self.api_executive_briefing)
        self.app.router.add_post("/api/notifications/mark-read", self.api_notifications_mark_read)
        self.app.router.add_get("/api/currency/rate", self.api_get_currency_rate)
        self.app.router.add_post("/api/currency/refresh", self.api_refresh_currency_rate)
        self.app.router.add_post("/api/currency/apply_margin", self.api_apply_margin_all)
        self.app.router.add_get("/api/settings/menu-icons", self.api_get_menu_icons)
        self.app.router.add_post("/api/settings/menu-icons", self.api_save_menu_icons)
        self.app.router.add_get("/api/settings/bot-panels", self.api_get_bot_panels)
        self.app.router.add_post("/api/settings/bot-panels", self.api_save_bot_panel)
        self.app.router.add_post("/api/settings/bot-panels/reset", self.api_reset_bot_panel)
        self.app.router.add_post("/api/products/apply-features-template", self.api_apply_features_template)
        self.app.router.add_get("/api/settings/default-product-desc", self.api_get_default_product_desc)
        self.app.router.add_post("/api/settings/default-product-desc", self.api_save_default_product_desc)
        self.app.router.add_post("/api/products/apply-default-desc", self.api_apply_default_desc_all)
        self.app.router.add_get("/api/catalog/layout", self.api_get_catalog_layout)
        self.app.router.add_post("/api/catalog/layout", self.api_save_catalog_layout)
        self.app.router.add_post("/api/order/{id}/fulfill-manual", self.api_fulfill_manual_order)
        self.app.router.add_post("/api/order/{id}/fulfill-test", self.api_fulfill_test_order)
        self.app.router.add_get("/api/settings/welcome-message", self.api_get_welcome_message)
        self.app.router.add_post("/api/settings/welcome-message", self.api_save_welcome_message)
        self.app.router.add_get("/api/settings/system-modes", self.api_get_system_modes)
        self.app.router.add_post("/api/settings/system-modes", self.api_save_system_modes)
        self.app.router.add_get("/api/settings/sync-interval", self.api_get_sync_interval)
        self.app.router.add_post("/api/settings/sync-interval", self.api_set_sync_interval)
        self.app.router.add_get("/api/promo/canva", self.api_get_canva_promo)
        self.app.router.add_post("/api/promo/canva", self.api_save_canva_promo)
        self.app.router.add_post("/api/promo/canva/reset", self.api_reset_canva_claim)
        self.app.router.add_get("/api/promo/capcut", self.api_get_capcut_promo)
        self.app.router.add_post("/api/promo/capcut", self.api_save_capcut_promo)
        self.app.router.add_post("/api/promo/capcut/reset", self.api_reset_capcut_claim)

        # ── Buyer Interaction Detection & Live Analytics Routes ──
        self.app.router.add_get("/api/interactions/summary", self.api_interactions_summary)
        self.app.router.add_get("/api/interactions/events", self.api_interactions_events)
        self.app.router.add_get("/api/interactions/stream", self.api_interactions_stream)
        self.app.router.add_get("/api/interactions/user/{id}", self.api_interactions_user)
        self.app.router.add_get("/api/interactions/export", self.api_interactions_export)
        self.app.router.add_post("/api/interactions/settings", self.api_interactions_settings)
        self.app.router.add_post("/api/interactions/reset", self.api_interactions_reset)

        self.app.router.add_static("/static", str(STATIC_DIR), name="static")

    def _check_auth(self, request):
        """Dashboard internal API access check."""
        return True

    @aiohttp_jinja2.template("index.html")
    async def index(self, request):
        stats = await self.db.get_revenue_stats(30)
        suppliers = await self.db.get_all_suppliers()
        products = await self.db.get_all_products(enabled_only=False)
        orders = await self.db.get_recent_orders(10)
        canva_promo = await self.db.get_canva_promo_settings()
        capcut_promo = await self.db.get_capcut_promo_settings()

        return {
            "stats": stats,
            "suppliers": suppliers,
            "products": products,
            "recent_orders": orders,
            "total_products": len(products),
            "in_stock": len([p for p in products if p.stock > 0]),
            "canva_promo": canva_promo,
            "capcut_promo": capcut_promo,
        }

    async def api_stats(self, request):
        days = int(request.query.get("days", "30"))
        stats = await self.db.get_revenue_stats(days)
        daily = await self.db.get_daily_stats(days)
        return web.json_response({
            "summary": stats,
            "daily": daily,
        })

    async def api_products(self, request):
        from core.currency import get_usd_to_idr_rate, format_idr
        import math
        rate = await get_usd_to_idr_rate(self.db)
        products = await self.db.get_all_products(enabled_only=False)

        res = []
        for p in products:
            cost_idr = int(math.ceil(p.supplier_price * rate / 1000.0) * 1000) if p.supplier_price > 0 else 0
            selling_idr = int(math.ceil(p.our_price * rate / 1000.0) * 1000) if p.our_price > 0 else 0
            profit_idr = max(0, selling_idr - cost_idr)
            res.append({
                "id": p.id,
                "name": p.name,
                "emoji": p.emoji,
                "duration": p.duration,
                "category": p.category,
                "supplier_id": p.supplier_id,
                "supplier_price": p.supplier_price,
                "our_price": p.our_price,
                "is_custom_price": bool(getattr(p, "is_custom_price", False)),
                "price_idr": selling_idr,
                "price_idr_formatted": format_idr(selling_idr),
                "cost_idr": cost_idr,
                "cost_idr_formatted": format_idr(cost_idr),
                "profit_idr": profit_idr,
                "profit_idr_formatted": format_idr(profit_idr),
                "usd_rate": rate,
                "stock": p.stock,
                "enabled": p.enabled,
                "auto_disabled_reason": getattr(p, "auto_disabled_reason", "") or "",
                "description": p.description or "",
                "supplier_description": p.supplier_description or "",
                "features": p.features or [],
                "wholesale_tiers": p.wholesale_tiers or [],
                "margin": p.profit_margin,
                "profit_per_unit": p.profit_per_unit,
                "last_update": str(p.last_stock_update) if p.last_stock_update else None,
            })
        return web.json_response(res)

    async def api_suppliers(self, request):
        suppliers = await self.db.get_all_suppliers()
        return web.json_response([
            {
                "id": s.id,
                "name": s.name,
                "bot_username": s.bot_username,
                "status": s.status.value,
                "balance": s.deposit_balance,
                "min_balance": s.min_balance_alert,
                "total_orders": s.total_orders,
                "total_spent": s.total_spent,
                "last_scan": str(s.last_scan) if s.last_scan else None,
                "needs_deposit": s.needs_deposit,
            }
            for s in suppliers
        ])

    async def api_orders(self, request):
        limit = int(request.query.get("limit", "50"))
        orders = await self.db.get_recent_orders(limit)
        res = []
        for o in orders:
            p = await self.db.get_product(o.product_id) if o.product_id else None
            is_topup = (o.product_id == 0 or getattr(o, "supplier_id", "") == "topup")
            if is_topup:
                approx_idr = int(round((o.our_price or 0.0) * 16300))
                prod_name = f"Top-Up Saldo Dompet (~Rp {approx_idr:,})".replace(",", ".") if o.our_price else "Top-Up Saldo Dompet"
                prod_emoji = "💳"
            elif p:
                prod_name = p.display_name()
                prod_emoji = p.emoji or "📦"
            else:
                prod_name = f"Produk #{o.product_id}"
                prod_emoji = "📦"

            res.append({
                "id": o.id,
                "customer_id": o.customer_id,
                "customer_username": o.customer_username,
                "product_id": o.product_id,
                "product_name": prod_name,
                "product_emoji": prod_emoji,
                "is_topup": is_topup,
                "supplier_id": o.supplier_id,
                "our_price": o.our_price,
                "supplier_price": o.supplier_price,
                "profit": o.profit,
                "status": o.status.value,
                "payment_method": o.payment_method,
                "delivery_data": o.delivery_data or "",
                "created_at": str(o.created_at) if o.created_at else None,
            })
        return web.json_response(res)

    async def api_verify_order(self, request):
        order_id = int(request.match_info["id"])
        if not self.engine:
            return web.json_response({"error": "Order engine not configured"}, status=500)
        res = await self.engine.process_verified_order(order_id)
        return web.json_response(res)

    async def api_reject_order(self, request):
        order_id = int(request.match_info["id"])
        order = await self.db.get_order(order_id)
        if not order:
            return web.json_response({"error": "Order not found"}, status=404)
        from core.models import OrderStatus
        await self.db.update_order_status(order_id, OrderStatus.CANCELLED)
        order.status = OrderStatus.CANCELLED
        if self.order_bot and order.customer_id:
            try:
                await self.order_bot.send_message(
                    order.customer_id,
                    f"❌ *PEMBAYARAN DITOLAK*\n"
                    f"Pesanan #{order.id:06d} dibatalkan oleh admin karena pembayaran belum terverifikasi."
                )
            except Exception:
                pass
        return web.json_response({"success": True})

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant's phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot & order_bot
            is_topup = getattr(order, "supplier_id", "") == "topup" or getattr(order, "product_id", 0) == 0
            order_label = f"#TOPUP-{order.id:06d}" if is_topup else f"#ORD-{order.id:06d}"
            buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"

            if is_topup:
                p_name = "Top-Up Saldo Dompet"
                desc_text = "🚀 <i>Saldo dompet otomatis bertambah & notifikasi telah dikirim ke pelanggan!</i>"
            else:
                prod = await self.db.get_product(order.product_id)
                p_name = prod.name if prod else f"Product #{order.product_id}"
                desc_text = "🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"

            alert_text = (
                f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🧾 <b>Order:</b> <code>{order_label}</code>\n"
                f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                f"{desc_text}"
            )
            for bot_inst in [self.stock_bot, getattr(self, "order_bot", None)]:
                if bot_inst and ADMIN_USER_ID:
                    try:
                        await bot_inst.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                    except Exception as e:
                        logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_get_order_file(self, request):
        try:
            order_id = int(request.match_info["id"])
        except (ValueError, KeyError):
            return web.json_response({"error": "ID Pesanan tidak valid"}, status=400)

        order = await self.db.get_order(order_id)
        if not order:
            return web.json_response({"error": "Pesanan tidak ditemukan"}, status=404)

        product = await self.db.get_product(order.product_id)
        from core.order_files import build_customer_order_file_text, build_admin_order_file_text
        from config.settings import get_wib_now

        wib_time_str = order.created_at.strftime("%d/%m/%Y %H:%M:%S WIB") if order.created_at else get_wib_now().strftime("%d/%m/%Y %H:%M:%S WIB")

        customer_file_text = build_customer_order_file_text(
            order=order,
            product=product,
            delivery_data=order.delivery_data or "",
            wib_time_str=wib_time_str
        )
        admin_file_text = build_admin_order_file_text(
            order=order,
            product=product,
            delivery_data=order.delivery_data or "",
            wib_time_str=wib_time_str
        )

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "order_code": f"#ORD-{order.id:06d}",
            "customer_id": order.customer_id,
            "customer_username": order.customer_username or f"ID:{order.customer_id}",
            "product_id": order.product_id,
            "product_name": product.display_name() if product else f"#{order.product_id}",
            "product_emoji": product.emoji if product else "📦",
            "category": product.category if product else "",
            "duration": product.duration if product else "",
            "supplier_id": order.supplier_id or (product.supplier_id if product else "-"),
            "supplier_description": product.description if product else "",
            "delivery_data": order.delivery_data or "",
            "status": order.status.value,
            "payment_method": order.payment_method,
            "our_price": order.our_price,
            "supplier_price": order.supplier_price,
            "profit": order.profit,
            "created_at": str(order.created_at) if order.created_at else None,
            "customer_file_text": customer_file_text,
            "customer_filename": f"HeyAlkStore_ORD-{order.id:06d}.txt",
            "admin_file_text": admin_file_text,
            "admin_filename": f"order_{order.id:06d}_admin_audit.txt",
        })

    async def api_download_order_file(self, request):
        try:
            order_id = int(request.match_info["id"])
        except (ValueError, KeyError):
            return web.Response(text="ID Pesanan tidak valid", status=400)

        order = await self.db.get_order(order_id)
        if not order:
            return web.Response(text="Pesanan tidak ditemukan", status=404)

        product = await self.db.get_product(order.product_id)
        from core.order_files import build_customer_order_file_text, build_admin_order_file_text
        from config.settings import get_wib_now

        file_type = request.query.get("type", "customer").lower()
        wib_time_str = order.created_at.strftime("%d/%m/%Y %H:%M:%S WIB") if order.created_at else get_wib_now().strftime("%d/%m/%Y %H:%M:%S WIB")

        if file_type == "admin":
            content = build_admin_order_file_text(order, product, order.delivery_data or "", wib_time_str)
            filename = f"order_{order.id:06d}_admin_audit.txt"
        else:
            content = build_customer_order_file_text(order, product, order.delivery_data or "", wib_time_str)
            filename = f"HeyAlkStore_ORD-{order.id:06d}.txt"

        return web.Response(
            text=content,
            content_type="text/plain",
            charset="utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'}
        )

    async def api_report(self, request):
        days = int(request.query.get("days", "30"))
        report = await self.orchestrator.generate_full_report(days)
        return web.json_response({
            "total_revenue": report.total_revenue,
            "total_cost": report.total_cost,
            "total_profit": report.total_profit,
            "top_products": report.top_products,
            "low_stock_alerts": report.low_stock_alerts,
            "low_balance_alerts": report.low_balance_alerts,
            "recommendations": report.recommendations,
            "demand_forecast": report.demand_forecast,
        })

    async def api_balance_advice(self, request):
        advice = await self.orchestrator.get_balance_distribution_advice()
        return web.json_response(advice)

    async def api_update_price(self, request):
        from core.currency import get_usd_to_idr_rate
        try:
            product_id = int(request.match_info["id"])
            data = await request.json()
            rate = await get_usd_to_idr_rate(self.db)
            new_price = parse_smart_price(data.get("price", 0), rate)

            if new_price is None or new_price <= 0:
                return web.json_response({"error": "Harga tidak valid"}, status=400)

            await self.db.update_product_price(product_id, new_price, is_custom_price=True)
            return web.json_response({"success": True, "new_price": new_price})
        except Exception as e:
            return web.json_response({"error": str(e)}, status=500)

    async def api_adjust_product(self, request):
        from core.currency import get_usd_to_idr_rate, format_idr
        import math

        try:
            product_id = int(request.match_info["id"])
        except (ValueError, KeyError):
            return web.json_response({"error": "ID produk tidak valid"}, status=400)

        product = await self.db.get_product(product_id)
        if not product:
            return web.json_response({"error": "Produk tidak ditemukan"}, status=404)

        data = None
        try:
            data = await request.json()
        except Exception:
            pass

        if not isinstance(data, dict):
            try:
                raw = await request.text()
                if raw:
                    data = json.loads(raw)
            except Exception:
                pass

        if not isinstance(data, dict):
            return web.json_response({"error": "Payload data tidak valid atau kosong"}, status=400)

        valid_keys = {"price", "price_delta", "price_percent", "reset_price", "stock", "stock_delta", "enabled", "toggle_status"}
        if not any(k in data for k in valid_keys):
            return web.json_response({"error": "Tidak ada parameter perubahan harga atau stok yang dikirim"}, status=400)

        try:
            rate = await get_usd_to_idr_rate(self.db)

            # Handle price adjustment
            if "price" in data:
                new_price = parse_smart_price(data["price"], rate)
                if new_price is None or new_price <= 0:
                    return web.json_response({
                        "error": "Format harga tidak valid. Masukkan angka USD (contoh: 6.52) atau Rupiah (contoh: 120000 / 120k)"
                    }, status=400)
                await self.db.update_product_price(product_id, new_price, is_custom_price=True)
                product.our_price = new_price
                product.is_custom_price = True
            elif "price_delta" in data:
                try:
                    delta = float(data["price_delta"])
                except (ValueError, TypeError):
                    return web.json_response({"error": "Format delta harga tidak valid"}, status=400)
                fresh = await self.db.get_product(product_id)
                if fresh:
                    product = fresh
                new_price = max(0.01, round(product.our_price + delta, 2))
                await self.db.update_product_price(product_id, new_price, is_custom_price=True)
                product.our_price = new_price
                product.is_custom_price = True
            elif "price_percent" in data:
                try:
                    pct = float(data["price_percent"])
                except (ValueError, TypeError):
                    return web.json_response({"error": "Format persentase tidak valid"}, status=400)
                fresh = await self.db.get_product(product_id)
                if fresh:
                    product = fresh
                new_price = max(0.01, round(product.our_price * (1 + pct / 100), 2))
                await self.db.update_product_price(product_id, new_price, is_custom_price=True)
                product.our_price = new_price
                product.is_custom_price = True
            elif data.get("reset_price"):
                new_price = round(product.supplier_price * 1.25 if product.supplier_price > 0 else product.our_price, 2)
                await self.db.update_product_price(product_id, new_price, is_custom_price=False)
                product.our_price = new_price
                product.is_custom_price = False

            # Handle stock adjustment
            if "stock" in data:
                try:
                    new_stock = max(0, int(data["stock"]))
                except (ValueError, TypeError):
                    return web.json_response({"error": "Format stok tidak valid"}, status=400)
                await self.db.update_product_stock_by_id(product_id, new_stock)
                product.stock = new_stock
            elif "stock_delta" in data:
                try:
                    delta_stock = int(data["stock_delta"])
                except (ValueError, TypeError):
                    return web.json_response({"error": "Format delta stok tidak valid"}, status=400)
                fresh = await self.db.get_product(product_id)
                if fresh:
                    product = fresh
                new_stock = max(0, product.stock + delta_stock)
                await self.db.update_product_stock_by_id(product_id, new_stock)
                product.stock = new_stock

            # Handle toggle enabled
            if "enabled" in data:
                enabled = bool(data["enabled"])
                await self.db.update_product_status(product_id, enabled, reason="" if enabled else "manual")
                product.enabled = enabled
            elif data.get("toggle_status"):
                enabled = not product.enabled
                await self.db.update_product_status(product_id, enabled, reason="" if enabled else "manual")
                product.enabled = enabled

            cost_idr = int(math.ceil(product.supplier_price * rate / 1000.0) * 1000) if product.supplier_price > 0 else 0
            selling_idr = int(math.ceil(product.our_price * rate / 1000.0) * 1000) if product.our_price > 0 else 0
            profit_idr = max(0, selling_idr - cost_idr)

            return web.json_response({
                "success": True,
                "product": {
                    "id": product.id,
                    "name": product.name,
                    "our_price": product.our_price,
                    "is_custom_price": bool(getattr(product, "is_custom_price", False)),
                    "supplier_price": product.supplier_price,
                    "stock": product.stock,
                    "enabled": product.enabled,
                    "margin": product.profit_margin,
                    "profit_per_unit": product.profit_per_unit,
                    "price_idr": selling_idr,
                    "price_idr_formatted": format_idr(selling_idr),
                    "cost_idr": cost_idr,
                    "cost_idr_formatted": format_idr(cost_idr),
                    "profit_idr": profit_idr,
                    "profit_idr_formatted": format_idr(profit_idr),
                    "usd_rate": rate,
                }
            })
        except Exception as e:
            logger.error(f"Error in api_adjust_product for product {product_id}: {e}", exc_info=True)
            return web.json_response({"error": f"Gagal memperbarui produk: {str(e)}"}, status=500)

    async def api_supplier_balance(self, request):
        supplier_id = request.match_info["id"]
        supplier = await self.db.get_supplier(supplier_id)
        if not supplier:
            return web.json_response({"error": "Supplier not found"}, status=404)

        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        action = data.get("action", "add")
        amount = float(data.get("amount", 0.0))

        if action == "add":
            new_balance = round(supplier.deposit_balance + amount, 2)
        elif action == "deduct":
            new_balance = max(0.0, round(supplier.deposit_balance - amount, 2))
        else:  # "set"
            new_balance = max(0.0, round(amount, 2))

        await self.db.update_supplier_balance(
            supplier_id=supplier_id,
            new_balance=new_balance,
            action=f"web_dashboard_{action}",
            amount=amount,
            notes=data.get("notes", "Updated from Web Dashboard")
        )

        return web.json_response({
            "success": True,
            "supplier_id": supplier_id,
            "balance": new_balance,
        })

    async def api_sync_digitalcore(self, request):
        if not self.digitalcore_client:
            return web.json_response({"error": "DigitalCore client not configured"}, status=500)
        try:
            count = await self.digitalcore_client.sync_to_database(self.db)
            me = await self.digitalcore_client.get_me()
            await run_smart_routing_optimization(self.db)
            return web.json_response({
                "success": True,
                "synced_products": count,
                "api_valid": me.get("success", False),
                "balance": me.get("balance", 0.0),
            })
        except Exception as e:
            logger.error(f"Manual DigitalCore sync failed: {e}")
            return web.json_response({"error": str(e)}, status=500)

    async def api_set_digitalcore_key(self, request):
        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        key = data.get("api_key", "").strip()
        if not key:
            return web.json_response({"error": "API Key cannot be empty"}, status=400)

        if self.digitalcore_client:
            self.digitalcore_client.api_key = key
            me = await self.digitalcore_client.get_me()
            valid = me.get("success", False)
            balance = me.get("balance", 0.0) if valid else 0.0

            # Save to config/.env
            try:
                env_path = Path(__file__).parent.parent / "config" / ".env"
                if env_path.exists():
                    content = env_path.read_text(encoding="utf-8")
                    lines = content.splitlines()
                    new_lines = []
                    found = False
                    for line in lines:
                        if line.startswith("DIGITALCORE_API_KEY="):
                            new_lines.append(f"DIGITALCORE_API_KEY={key}")
                            found = True
                        else:
                            new_lines.append(line)
                    if not found:
                        new_lines.append(f"DIGITALCORE_API_KEY={key}")
                    env_path.write_text("\n".join(new_lines), encoding="utf-8")
            except Exception as e:
                logger.warning(f"Could not write .env: {e}")

            # Re-sync if valid
            synced = 0
            if valid:
                synced = await self.digitalcore_client.sync_to_database(self.db)
                await run_smart_routing_optimization(self.db)

            return web.json_response({
                "success": True,
                "valid": valid,
                "balance": balance,
                "synced_products": synced,
                "msg": "API Key is valid and balance synchronized!" if valid else "Key saved. (DigitalCore returned 401: Invalid API Key. Using fallback catalog)."
            })
        return web.json_response({"error": "DigitalCore client unavailable"}, status=500)

    async def api_sync_prime(self, request):
        if not self.prime_client:
            return web.json_response({"error": "Prime Digital client not configured"}, status=500)
        try:
            count = await self.prime_client.sync_to_database(self.db)
            bal_res = await self.prime_client.get_balance()
            await run_smart_routing_optimization(self.db)
            return web.json_response({
                "success": True,
                "synced_products": count,
                "api_valid": bal_res.get("success", False),
                "balance": bal_res.get("balance", 0.0),
            })
        except Exception as e:
            logger.error(f"Manual Prime Digital sync failed: {e}")
            return web.json_response({"error": str(e)}, status=500)

    async def api_sync_blaze(self, request):
        if not self.blaze_client:
            return web.json_response({"error": "Blaze OTT client not configured"}, status=500)
        try:
            count = await self.blaze_client.sync_to_database(self.db)
            bal_res = await self.blaze_client.get_balance()
            await run_smart_routing_optimization(self.db)
            return web.json_response({
                "success": True,
                "synced_products": count,
                "api_valid": bal_res.get("success", False),
                "balance": bal_res.get("balance", 0.0),
            })
        except Exception as e:
            logger.error(f"Manual Blaze OTT sync failed: {e}")
            return web.json_response({"error": str(e)}, status=500)

    async def api_sync_all(self, request):
        from core.sync import perform_multi_supplier_sync
        from core.stock_batcher import stock_batch_manager

        async def _on_stock_change_web(changes: list[dict]):
            if changes:
                stock_batch_manager.add_changes(changes)
                await stock_batch_manager.dispatch_batch(force=True)

        async def _on_new_products_web(new_products: list[dict]):
            if new_products and (self.stock_bot or self.order_bot):
                try:
                    from core.channel_gate import broadcast_new_products_to_channel
                    await broadcast_new_products_to_channel(
                        self.db, new_products, order_bot=self.order_bot, stock_bot=self.stock_bot
                    )
                except Exception as np_err:
                    logger.warning(f"Web sync new products broadcast error: {np_err}")

        stats = await perform_multi_supplier_sync(
            self.db,
            self.digitalcore_client,
            self.prime_client,
            blaze_client=self.blaze_client,
            nexvora_client=getattr(self, "nexvora_client", None),
            nanolaroma_client=getattr(self, "nanolaroma_client", None),
            on_stock_change=_on_stock_change_web,
            on_new_products=_on_new_products_web,
        )
        try:
            from core.description_refill import auto_refill_missing_descriptions
            await auto_refill_missing_descriptions(self.db, stock_bot=self.stock_bot, admin_user_id=ADMIN_USER_ID)
        except Exception as dr_err:
            logger.warning(f"Description auto-refill error after web sync: {dr_err}")

        # Fallback balances from DB if API balance returned 0
        dc_bal = stats.get("dc_bal", 0.0)
        prime_bal = stats.get("prime_bal", 0.0)
        blaze_bal = stats.get("blaze_bal", 0.0)
        nexvora_bal = stats.get("nexvora_bal", 0.0)
        nanolaroma_bal = stats.get("nanolaroma_bal", 0.0)
        if dc_bal == 0.0:
            sup = await self.db.get_supplier("digitalcore")
            if sup: dc_bal = sup.deposit_balance
        if prime_bal == 0.0:
            sup = await self.db.get_supplier("prime_digital")
            if sup: prime_bal = sup.deposit_balance
        if blaze_bal == 0.0:
            sup = await self.db.get_supplier("blaze_ott")
            if sup: blaze_bal = sup.deposit_balance
        if nexvora_bal == 0.0:
            sup = await self.db.get_supplier("nexvora")
            if sup: nexvora_bal = sup.deposit_balance
        if nanolaroma_bal == 0.0:
            sup = await self.db.get_supplier("nanolaroma")
            if sup: nanolaroma_bal = sup.deposit_balance

        return web.json_response({
            "success": True,
            "total_synced": stats.get("total", 0),
            "changes": stats.get("changes", 0),
            "restocked": stats.get("restocked", 0),
            "new_products_count": stats.get("new_products_count", 0),
            "new_products": stats.get("new_products", []),
            "digitalcore": {"count": stats.get("dc", 0), "balance": dc_bal},
            "prime_digital": {"count": stats.get("prime", 0), "balance": prime_bal},
            "blaze_ott": {"count": stats.get("blaze", 0), "balance": blaze_bal},
            "nexvora": {"count": stats.get("nexvora", 0), "balance": nexvora_bal},
            "nanolaroma": {"count": stats.get("nanolaroma", 0), "balance": nanolaroma_bal},
        })

    async def api_set_blaze_key(self, request):
        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        key = data.get("api_key", "").strip()
        if not key:
            return web.json_response({"error": "API Key cannot be empty"}, status=400)

        if self.blaze_client:
            self.blaze_client.update_key(key)
            bal_res = await self.blaze_client.get_balance()
            valid = bal_res.get("success", False)
            balance = bal_res.get("balance", 0.0) if valid else 0.0

            # Save to config/.env
            try:
                env_path = Path(__file__).parent.parent / "config" / ".env"
                if env_path.exists():
                    content = env_path.read_text(encoding="utf-8")
                    lines = content.splitlines()
                    new_lines = []
                    found = False
                    for line in lines:
                        if line.startswith("BLAZE_API_KEY="):
                            new_lines.append(f"BLAZE_API_KEY={key}")
                            found = True
                        else:
                            new_lines.append(line)
                    if not found:
                        new_lines.append(f"BLAZE_API_KEY={key}")
                    env_path.write_text("\n".join(new_lines), encoding="utf-8")
            except Exception as e:
                logger.warning(f"Could not write .env: {e}")

            # Re-sync if valid
            synced = 0
            if valid:
                synced = await self.blaze_client.sync_to_database(self.db)
                await run_smart_routing_optimization(self.db)

            return web.json_response({
                "success": True,
                "valid": valid,
                "balance": balance,
                "synced_products": synced,
                "msg": "Blaze OTT API Key is valid and catalog synced!" if valid else "Key saved. (Blaze OTT API returned an error)."
            })
        return web.json_response({"error": "Blaze OTT client unavailable"}, status=500)

    async def api_sync_nexvora(self, request):
        """Manually trigger Nexvora Shop catalog synchronization."""
        if not self.nexvora_client:
            return web.json_response({"error": "Nexvora Shop client is not configured"}, status=500)
        try:
            count = await self.nexvora_client.sync_to_database(self.db)
            bal_res = await self.nexvora_client.get_balance()
            balance = bal_res.get("balance", 0.0) if bal_res.get("success") else 0.0
            from core.smart_router import run_smart_routing_optimization
            await run_smart_routing_optimization(self.db)
            return web.json_response({
                "success": True,
                "synced_products": count,
                "balance": balance,
                "is_valid": bal_res.get("success", False),
                "msg": f"Berhasil sinkronisasi {count} produk Nexvora Shop!"
            })
        except Exception as e:
            logger.error(f"Error syncing Nexvora Shop: {e}")
            return web.json_response({"error": str(e)}, status=500)

    async def api_set_nexvora_key(self, request):
        """Save and verify Nexvora Shop API Key."""
        try:
            data = await request.json()
        except Exception:
            data = {}

        key = data.get("api_key", "").strip()
        if not key:
            return web.json_response({"error": "API Key cannot be empty"}, status=400)

        if self.nexvora_client:
            self.nexvora_client.update_key(key)
            bal_res = await self.nexvora_client.get_balance()
            valid = bal_res.get("success", False)
            balance = bal_res.get("balance", 0.0) if valid else 0.0

            # Save to config/.env
            try:
                env_path = Path(__file__).parent.parent / "config" / ".env"
                if env_path.exists():
                    c = env_path.read_text(encoding="utf-8")
                    lines = c.splitlines()
                    new_lines = []
                    found = False
                    for line in lines:
                        if line.startswith("NEXVORA_API_KEY="):
                            new_lines.append(f"NEXVORA_API_KEY={key}")
                            found = True
                        else:
                            new_lines.append(line)
                    if not found:
                        new_lines.append(f"NEXVORA_API_KEY={key}")
                    env_path.write_text("\n".join(new_lines), encoding="utf-8")
            except Exception as e:
                logger.warning(f"Could not write .env: {e}")

            # Also save to app_settings
            await self.db.set_setting("nexvora_api_key", key)

            synced = 0
            if valid:
                synced = await self.nexvora_client.sync_to_database(self.db)
                from core.smart_router import run_smart_routing_optimization
                await run_smart_routing_optimization(self.db)

            return web.json_response({
                "success": True,
                "valid": valid,
                "balance": balance,
                "synced_products": synced,
                "msg": f"Nexvora API Key valid! Sisa Saldo: ${balance:.2f}, {synced} produk tersinkron." if valid else f"Key disimpan. Server Nexvora merespon: {bal_res.get('error', 'Invalid Key')}"
            })
        return web.json_response({"error": "Nexvora client unavailable"}, status=500)

    async def api_sync_nanolaroma(self, request):
        """Manually trigger Nanolaroma Store catalog synchronization."""
        if not self.nanolaroma_client:
            return web.json_response({"error": "Nanolaroma Store client is not configured"}, status=500)
        try:
            count = await self.nanolaroma_client.sync_to_database(self.db)
            bal_res = await self.nanolaroma_client.get_balance(db=self.db)
            balance = bal_res.get("balance", 0.0) if bal_res.get("success") else 0.0
            from core.smart_router import run_smart_routing_optimization
            await run_smart_routing_optimization(self.db)
            return web.json_response({
                "success": True,
                "synced_products": count,
                "balance": balance,
                "balance_vnd": bal_res.get("balance_vnd", 0),
                "is_valid": bal_res.get("success", False),
                "error_msg": bal_res.get("error", "") if not bal_res.get("success") else "",
                "msg": (
                    f"Berhasil sinkronisasi {count} produk Nanolaroma Store!"
                    if bal_res.get("success")
                    else f"Sinkron selesai ({count} produk). Respon API: {bal_res.get('error', 'Periksa API Key')}"
                ),
            })
        except Exception as e:
            logger.error(f"Error syncing Nanolaroma Store: {e}")
            return web.json_response({"error": str(e)}, status=500)

    async def api_set_nanolaroma_key(self, request):
        """Save and verify Nanolaroma Store API Key."""
        try:
            data = await request.json()
        except Exception:
            data = {}

        key = data.get("api_key", "").strip()
        if not key:
            return web.json_response({"error": "API Key cannot be empty"}, status=400)

        if self.nanolaroma_client:
            self.nanolaroma_client.update_key(key)
            bal_res = await self.nanolaroma_client.get_balance(db=self.db, force=True)
            valid = bal_res.get("success", False)
            balance = bal_res.get("balance", 0.0) if valid else 0.0
            balance_vnd = int(bal_res.get("balance_vnd", 0) or 0) if valid else 0

            # Save to config/.env
            try:
                env_path = Path(__file__).parent.parent / "config" / ".env"
                if env_path.exists():
                    c = env_path.read_text(encoding="utf-8")
                    lines = c.splitlines()
                    new_lines = []
                    found = False
                    for line in lines:
                        if line.startswith("NANOLAROMA_API_KEY="):
                            new_lines.append(f"NANOLAROMA_API_KEY={key}")
                            found = True
                        else:
                            new_lines.append(line)
                    if not found:
                        new_lines.append(f"NANOLAROMA_API_KEY={key}")
                    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
            except Exception as e:
                logger.warning(f"Could not write .env: {e}")

            await self.db.set_setting("nanolaroma_api_key", key)

            synced = 0
            if valid:
                synced = await self.nanolaroma_client.sync_to_database(self.db)
                from core.smart_router import run_smart_routing_optimization
                await run_smart_routing_optimization(self.db)

            return web.json_response({
                "success": True,
                "valid": valid,
                "balance": balance,
                "balance_vnd": balance_vnd,
                "synced_products": synced,
                "msg": (
                    f"Nanolaroma API Key valid! Saldo: {balance_vnd:,}đ (${balance:.2f}), {synced} produk tersinkron."
                    if valid
                    else f"Key disimpan. Server Nanolaroma merespon: {bal_res.get('error', 'Invalid Key')}"
                ),
            })
        return web.json_response({"error": "Nanolaroma client unavailable"}, status=500)

    async def api_nanolaroma_webhook(self, request):
        """Receive Nanolaroma async order.completed / order.failed webhooks."""
        raw_body = await request.read()
        sig = request.headers.get("X-Webhook-Signature", "")
        ts = request.headers.get("X-Webhook-Timestamp", "")
        secret = await self.db.get_setting("nanolaroma_webhook_secret", "")
        if secret and not NanolaromaClient.verify_webhook_signature(secret, ts, raw_body, sig):
            return web.json_response({"error": "Invalid signature"}, status=401)

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        event = str(payload.get("event", "")).lower()
        ref_id = str(payload.get("ref_id") or "")
        order_id = None
        if ref_id.startswith("heyalk_ord_"):
            try:
                order_id = int(ref_id.replace("heyalk_ord_", "").strip())
            except ValueError:
                order_id = None

        if order_id and self.engine:
            if event == "order.completed":
                raw_accounts = payload.get("raw_accounts") or []
                raw_text = (payload.get("raw_text") or "").strip()
                delivery_data = "\n".join([str(x).strip() for x in raw_accounts if str(x).strip()]) or raw_text or f"Order Completed: {payload.get('order_code', '')}"
                await self.engine.handle_supplier_delivery("nanolaroma", delivery_data=delivery_data, order_id=order_id)
            elif event == "order.failed":
                reason = payload.get("failure_reason") or payload.get("error_reason") or "Supplier failed"
                await self.db.update_order_status(order_id, OrderStatus.PENDING_SUPPLIER_BALANCE, notes=f"Nanolaroma failed: {reason}")
        return web.json_response({"ok": True})


    async def api_set_prime_key(self, request):
        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        key = data.get("api_key", "").strip()
        if not key:
            return web.json_response({"error": "API Key cannot be empty"}, status=400)

        if self.prime_client:
            self.prime_client.update_key(key)
            bal_res = await self.prime_client.get_balance()
            valid = bal_res.get("success", False)
            balance = bal_res.get("balance", 0.0) if valid else 0.0

            # Save to config/.env
            try:
                env_path = Path(__file__).parent.parent / "config" / ".env"
                if env_path.exists():
                    content = env_path.read_text(encoding="utf-8")
                    lines = content.splitlines()
                    new_lines = []
                    found = False
                    for line in lines:
                        if line.startswith("PRIME_DIGITAL_API_KEY="):
                            new_lines.append(f"PRIME_DIGITAL_API_KEY={key}")
                            found = True
                        else:
                            new_lines.append(line)
                    if not found:
                        new_lines.append(f"PRIME_DIGITAL_API_KEY={key}")
                    env_path.write_text("\n".join(new_lines), encoding="utf-8")
            except Exception as e:
                logger.warning(f"Could not write .env: {e}")

            # Re-sync if valid
            synced = 0
            if valid:
                synced = await self.prime_client.sync_to_database(self.db)

            return web.json_response({
                "success": True,
                "valid": valid,
                "balance": balance,
                "synced_products": synced,
                "msg": "Prime Digital API Key is valid and catalog synced!" if valid else "Key saved. (Prime Digital API returned an error)."
            })
        return web.json_response({"error": "Prime Digital client unavailable"}, status=500)

    async def api_get_payment_settings(self, request):
        settings = await self.db.get_payment_settings()
        return web.json_response(settings)

    async def api_save_payment_settings(self, request):
        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        allowed_keys = [
            "payment_qris_active", "payment_qris_name", "payment_qris_content",
            "payment_tripay_active", "payment_tripay_mode", "payment_tripay_merchant_code",
            "payment_tripay_api_key", "payment_tripay_private_key",
            "payment_midtrans_active", "payment_midtrans_mode", "payment_midtrans_server_key",
            "payment_midtrans_client_key", "payment_midtrans_merchant_id",
            "payment_dana_active", "payment_dana_number", "payment_dana_name",
            "payment_bank_active", "payment_bank_name", "payment_bank_account", "payment_bank_holder",
            "payment_usd_to_idr", "payment_store_channel"
        ]
        for k in allowed_keys:
            if k in data:
                val = str(data[k]).strip()
                if k == "payment_store_channel":
                    if not val or val.lower() in ("none", "off", "disable", "disabled", "false", "@none"):
                        val = "none"
                    from core.channel_gate import clear_verification_cache
                    clear_verification_cache()
                if k == "payment_bank_name" and val:
                    if not val.lower().startswith("bank ") and val.lower() in ("bca", "bri", "bni", "mandiri", "cimb", "bsi", "permata", "jago", "seabank"):
                        val = f"Bank {val.upper()}"
                await self.db.set_setting(k, val)

        logger.info(f"Payment settings successfully updated via dashboard: {data}")
        updated = await self.db.get_payment_settings()
        return web.json_response({"success": True, "settings": updated})

    async def api_midtrans_notification(self, request):
        """
        Midtrans HTTP Payment Notification Webhook handler.
        Endpoint: POST /api/payment/midtrans/notification
        Docs: https://docs.midtrans.com/reference/core-api-overview
        """
        raw_body = await request.read()
        try:
            data = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return web.json_response({"status": "error", "message": "Invalid JSON"}, status=400)

        order_id_raw = data.get("order_id", "")
        status_code = str(data.get("status_code", ""))
        gross_amount = str(data.get("gross_amount", ""))
        received_sig = data.get("signature_key", "")
        tx_status = data.get("transaction_status", "")
        fraud_status = data.get("fraud_status", "")
        transaction_id = data.get("transaction_id", "")
        payment_type = data.get("payment_type", "")

        settings = await self.db.get_payment_settings()
        server_key = settings.get("payment_midtrans_server_key", "").strip()

        from core.midtrans import MidtransClient
        client = MidtransClient(server_key=server_key)
        if server_key and not client.verify_notification_signature(order_id_raw, status_code, gross_amount, received_sig):
            logger.warning(f"Midtrans notification signature mismatch for order {order_id_raw}")
            return web.json_response({"status": "error", "message": "Invalid signature"}, status=400)

        logger.info(f"Midtrans notification received: order={order_id_raw}, tx_id={transaction_id}, type={payment_type}, status={tx_status}, fraud={fraud_status}")

        # Successful payment statuses in Midtrans: settlement or capture (accept)
        is_paid = (tx_status == "settlement") or (tx_status == "capture" and fraud_status in ("accept", ""))

        if is_paid:
            order_id = None
            if order_id_raw.startswith("HEYALK-"):
                try:
                    order_id = int(order_id_raw.replace("HEYALK-", ""))
                except ValueError:
                    pass
            elif order_id_raw.isdigit():
                order_id = int(order_id_raw)

            if order_id:
                order = await self.db.get_order(order_id)
                if order and order.status != OrderStatus.DELIVERED:
                    await self.engine.confirm_payment(order_id)
                    logger.info(f"Order #{order_id} marked as PAID and fulfilled via Midtrans webhook! TX: {transaction_id}")
                    if self.stock_bot and ADMIN_USER_ID:
                        try:
                            prod = await self.db.get_product(order.product_id)
                            p_name = prod.name if prod else f"Product #{order.product_id}"
                            amount_val = int(float(gross_amount)) if gross_amount else int(order.our_price)
                            alert_text = (
                                f"💰 <b>PEMBAYARAN QRIS MIDTRANS BERHASIL!</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━\n"
                                f"🧾 Order: <code>#ORD-{order_id}</code>\n"
                                f"📦 Produk: <b>{html.escape(p_name)}</b>\n"
                                f"💵 Nominal: <b>Rp {amount_val:,}</b>\n"
                                f"🆔 Midtrans TX: <code>{transaction_id}</code>\n\n"
                                f"⚡ <i>Pesanan telah diproses dan dikirim ke pembeli secara otomatis.</i>"
                            )
                            await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                        except Exception:
                            pass

        return web.json_response({"status": "OK"})

    async def api_tripay_callback(self, request):
        """
        Tripay Payment Notification Webhook / Callback handler.
        Endpoint: POST /api/payment/tripay/callback
        Docs: https://tripay.co.id/developer
        """
        raw_body = await request.read()
        sig = request.headers.get("X-Callback-Signature", "")
        event = request.headers.get("X-Callback-Event", "")

        settings = await self.db.get_payment_settings()
        tripay_privkey = settings.get("payment_tripay_private_key", "").strip()

        from core.tripay import TripayClient
        client = TripayClient(private_key=tripay_privkey)
        if not client.verify_callback_signature(raw_body, sig):
            logger.warning(f"Tripay callback signature mismatch! Event={event}")
            return web.json_response({"success": False, "message": "Invalid signature"}, status=400)

        try:
            data = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return web.json_response({"success": False, "message": "Invalid JSON"}, status=400)

        status = data.get("status")
        merchant_ref = data.get("merchant_ref", "")
        reference = data.get("reference", "")
        total_amount = data.get("total_amount", 0)

        logger.info(f"Tripay callback received: event={event}, ref={reference}, merchant_ref={merchant_ref}, status={status}")

        if status == "PAID":
            # Extract order_id from merchant_ref (e.g. HEYALK-123)
            order_id = None
            if merchant_ref.startswith("HEYALK-"):
                try:
                    order_id = int(merchant_ref.replace("HEYALK-", ""))
                except ValueError:
                    pass

            if order_id:
                order = await self.db.get_order(order_id)
                if order and order.status != OrderStatus.DELIVERED:
                    # Confirm payment and trigger automated fulfillment
                    await self.engine.confirm_payment(order_id)
                    logger.info(f"Order #{order_id} marked as PAID and fulfilled via Tripay callback! Ref: {reference}")
                    # Notify admin
                    if self.stock_bot and ADMIN_USER_ID:
                        try:
                            prod = await self.db.get_product(order.product_id)
                            p_name = prod.name if prod else f"Product #{order.product_id}"
                            alert_text = (
                                f"💰 <b>PEMBAYARAN QRIS TRIPAY BERHASIL!</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━\n"
                                f"🧾 Order: <code>#ORD-{order_id}</code>\n"
                                f"📦 Produk: <b>{html.escape(p_name)}</b>\n"
                                f"💵 Nominal: <b>Rp {int(total_amount):,}</b>\n"
                                f"🆔 Ref Tripay: <code>{reference}</code>\n\n"
                                f"⚡ <i>Pesanan telah diproses dan dikirim ke pembeli secara otomatis.</i>"
                            )
                            await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                        except Exception:
                            pass

        return web.json_response({"success": True})

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot
            if self.stock_bot and ADMIN_USER_ID:
                try:
                    prod = await self.db.get_product(order.product_id)
                    p_name = prod.name if prod else f"Product #{order.product_id}"
                    buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
                    alert_text = (
                        f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"🧾 <b>Order:</b> <code>#ORD-{order.id}</code>\n"
                        f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                        f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                        f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                        f"🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"
                    )
                    await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant's phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot
            if self.stock_bot and ADMIN_USER_ID:
                try:
                    prod = await self.db.get_product(order.product_id)
                    p_name = prod.name if prod else f"Product #{order.product_id}"
                    buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
                    alert_text = (
                        f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"🧾 <b>Order:</b> <code>#ORD-{order.id}</code>\n"
                        f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                        f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                        f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                        f"🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"
                    )
                    await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_get_product_detail(self, request):
        product_id = int(request.match_info["id"])
        p = await self.db.get_product(product_id)
        if not p:
            return web.json_response({"error": "Product not found"}, status=404)
        return web.json_response({
            "id": p.id,
            "name": p.name,
            "is_custom_name": bool(getattr(p, "is_custom_name", False)),
            "emoji": p.emoji,
            "duration": p.duration,
            "category": p.category,
            "supplier_id": p.supplier_id,
            "supplier_price": p.supplier_price,
            "our_price": p.our_price,
            "is_custom_price": bool(getattr(p, "is_custom_price", False)),
            "stock": p.stock,
            "enabled": p.enabled,
            "description": p.description or "",
            "supplier_description": p.supplier_description or "",
            "features": p.features or [],
            "terms": p.terms or [],
            "margin": p.profit_margin,
            "profit_per_unit": p.profit_per_unit,
        })

    async def api_save_product_full(self, request):
        product_id = int(request.match_info["id"])
        p = await self.db.get_product(product_id)
        if not p:
            return web.json_response({"error": "Product not found"}, status=404)

        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        if "name" in data and data["name"].strip():
            new_name = data["name"].strip()
            if new_name != p.name:
                p.name = new_name
                p.is_custom_name = True
                await self.db.update_product_name(product_id, new_name, is_custom_name=True)
            elif "is_custom_name" in data:
                p.is_custom_name = bool(data["is_custom_name"])
        if "duration" in data:
            p.duration = data["duration"].strip()
        if "emoji" in data and data["emoji"].strip():
            p.emoji = data["emoji"].strip()
            await self.db.update_product_emoji(product_id, p.emoji)
        if "category" in data and data["category"].strip():
            p.category = data["category"].strip()
        if "features" in data:
            raw_f = data["features"]
            if isinstance(raw_f, str):
                p.features = [f.strip() for f in raw_f.split("\n") if f.strip()]
            elif isinstance(raw_f, list):
                p.features = [str(f).strip() for f in raw_f if str(f).strip()]
            await self.db.update_product_features(product_id, p.features)
        if "description" in data:
            p.description = data["description"].strip()
            await self.db.update_product_description(product_id, p.description)
        if "supplier_price" in data:
            p.supplier_price = max(0.0, float(data["supplier_price"]))
            await self.db.update_product_supplier_price(product_id, p.supplier_price)
        if "our_price" in data:
            p.our_price = max(0.01, float(data["our_price"]))
            p.is_custom_price = True
            await self.db.update_product_price(product_id, p.our_price, is_custom_price=True)
        if "stock" in data:
            p.stock = max(0, int(data["stock"]))
            await self.db.update_product_stock_by_id(product_id, p.stock)
        if "enabled" in data:
            p.enabled = bool(data["enabled"])
            await self.db.update_product_status(product_id, p.enabled, reason="" if p.enabled else "manual")

        # Upsert specifically for this product
        await self.db.upsert_product(p)
        return web.json_response({
            "success": True,
            "product": {
                "id": p.id,
                "name": p.name,
                "is_custom_name": bool(getattr(p, "is_custom_name", False)),
                "category": p.category,
                "our_price": p.our_price,
                "is_custom_price": bool(getattr(p, "is_custom_price", False)),
                "stock": p.stock,
                "features": p.features,
                "description": p.description,
                "supplier_description": p.supplier_description,
                "enabled": p.enabled,
            }
        })

    async def api_create_custom_product(self, request):
        """Create a custom/manual product with comprehensive detail configuration."""
        import time, re
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Payload JSON tidak valid"}, status=400)

        name = (data.get("name") or "").strip()
        if not name:
            return web.json_response({"error": "Nama produk wajib diisi"}, status=400)

        # Exchange rate
        rate = 16300.0
        try:
            if hasattr(self, "currency_manager") and self.currency_manager:
                rate = float(self.currency_manager.get_rate() or 16300.0)
        except Exception:
            pass

        # Our selling price
        our_price = float(data.get("our_price") or 0.0)
        if our_price <= 0 and "price_idr" in data and float(data["price_idr"]) > 0:
            our_price = round(float(data["price_idr"]) / rate, 2)

        if our_price <= 0:
            return web.json_response({"error": "Harga jual produk wajib lebih dari 0"}, status=400)

        # Modal / Supplier Price
        supplier_price = float(data.get("supplier_price") or 0.0)
        if supplier_price <= 0 and "cost_idr" in data and float(data["cost_idr"]) > 0:
            supplier_price = round(float(data["cost_idr"]) / rate, 2)

        duration = (data.get("duration") or "").strip()
        emoji = (data.get("emoji") or "").strip()
        if not emoji or emoji == "📦":
            from core.product_utils import auto_detect_product_emoji
            detected = auto_detect_product_emoji(name)
            emoji = detected if detected else "📦"

        category = (data.get("category") or "Akun AI & Tools").strip()
        stock = max(0, int(data.get("stock") or 10))
        enabled = bool(data.get("enabled", True))
        description = (data.get("description") or "").strip()
        delivery_text = (data.get("delivery_text") or "").strip()

        # Features
        raw_f = data.get("features", [])
        if isinstance(raw_f, str):
            features = [f.strip() for f in raw_f.split("\n") if f.strip()]
        elif isinstance(raw_f, list):
            features = [str(f).strip() for f in raw_f if str(f).strip()]
        else:
            features = []

        if not features:
            features = [
                "💎 100% Legal & Private: Bergaransi resmi selama masa aktif",
                "⚡ Pengiriman Kilat: Data akun langsung dikirim otomatis",
                "🌐 Akses Global Bebas IP: Tanpa VPN & support multi-device",
                "🛡️ Amanah & Terpercaya: Layanan bantuan support 24/7",
            ]

        supplier_id = (data.get("supplier_id") or "manual").strip().lower()
        slug = re.sub(r'[^a-zA-Z0-9_]', '', name.lower().replace(' ', '_'))[:18]
        supplier_product_id = data.get("supplier_product_id") or f"custom_{slug}_{int(time.time())}"

        # Ensure supplier record exists
        supp_check = await self.db.get_supplier(supplier_id)
        if not supp_check:
            from core.models import Supplier, SupplierStatus
            manual_sup = Supplier(
                id=supplier_id,
                name="📦 Stok Mandiri / Custom (Heyalk)",
                bot_username="heyalkstore_bot",
                enabled=True,
                status=SupplierStatus.ACTIVE,
                notes="Produk custom / manual yang dibuat mandiri oleh owner"
            )
            await self.db.upsert_supplier(manual_sup)

        from core.models import Product
        new_prod = Product(
            supplier_id=supplier_id,
            supplier_product_id=supplier_product_id,
            name=name,
            duration=duration,
            emoji=emoji,
            category=category,
            supplier_price=supplier_price,
            our_price=our_price,
            stock=stock,
            price_from=our_price,
            description=description or f"{name} ({duration})".strip(),
            supplier_description=delivery_text,
            features=features,
            terms=[delivery_text] if delivery_text else [],
            enabled=enabled,
            is_custom_price=True,
            is_custom_name=True,
            last_stock_update=datetime.now()
        )

        prod_id = await self.db.upsert_product(new_prod)
        new_prod.id = prod_id

        # Auto-pin to top of custom catalog layout so user sees it right away on Canvas and Catalog
        try:
            layout_data = await self.db.get_catalog_layout() or {}
            custom_pins = layout_data.get("custom_pins", [])
            if prod_id not in custom_pins:
                custom_pins.insert(0, prod_id)
                layout_data["custom_pins"] = custom_pins
                layout_data["preset"] = "custom"
                await self.db.save_catalog_layout(layout_data)
        except Exception as err:
            logger.warning(f"Could not auto-pin new custom product: {err}")

        logger.info(f"Custom product #{prod_id} '{name}' created successfully by owner!")
        return web.json_response({
            "success": True,
            "product_id": prod_id,
            "product": {
                "id": prod_id,
                "name": new_prod.name,
                "emoji": new_prod.emoji,
                "category": new_prod.category,
                "duration": new_prod.duration,
                "our_price": new_prod.our_price,
                "supplier_price": new_prod.supplier_price,
                "stock": new_prod.stock,
                "enabled": new_prod.enabled,
            },
            "message": f"Produk custom '{name}' berhasil dibuat dan dimasukkan ke katalog!"
        })

    async def api_delete_product(self, request):
        """Delete a product from the database catalog."""
        product_id = int(request.match_info["id"])
        p = await self.db.get_product(product_id)
        if not p:
            return web.json_response({"error": "Produk tidak ditemukan"}, status=404)

        prod_name = p.name
        await self.db.delete_product(product_id)

        # Remove from catalog layout pins if present
        try:
            layout_data = await self.db.get_catalog_layout() or {}
            custom_pins = layout_data.get("custom_pins", [])
            if product_id in custom_pins:
                custom_pins = [pid for pid in custom_pins if pid != product_id]
                layout_data["custom_pins"] = custom_pins
                await self.db.save_catalog_layout(layout_data)
        except Exception as err:
            logger.warning(f"Could not update layout after deleting product: {err}")

        logger.info(f"Product #{product_id} '{prod_name}' deleted from database.")
        return web.json_response({
            "success": True,
            "message": f"Produk '{prod_name}' berhasil dihapus dari katalog."
        })

    async def api_reset_product_name(self, request):
        product_id = int(request.match_info["id"])
        p = await self.db.get_product(product_id)
        if not p:
            return web.json_response({"error": "Product not found"}, status=404)

        from core.digitalcore_client import PRODUCT_METADATA
        orig_name = ""
        if p.supplier_id == "digitalcore":
            meta = PRODUCT_METADATA.get(p.supplier_product_id, {})
            orig_name = meta.get("name") or p.supplier_product_id.replace("_", " ").title()
        elif p.supplier_id in ("prime_digital", "nanolaroma"):
            orig_name = p.supplier_product_id.replace("_", " ").title()
        if not orig_name:
            orig_name = p.supplier_product_id.replace("_", " ").title()

        await self.db.update_product_name(product_id, orig_name, is_custom_name=False)
        return web.json_response({
            "success": True,
            "product_id": product_id,
            "name": orig_name,
            "message": f"Nama produk berhasil direset ke nama asli supplier: {orig_name}"
        })

    async def api_reset_product_description(self, request):
        product_id = int(request.match_info["id"])
        from core.product_utils import reset_product_to_supplier_description
        ok, desc = await reset_product_to_supplier_description(
            db=self.db,
            product_id=product_id,
            dc_client=self.digitalcore_client,
            prime_client=self.prime_client,
        )
        if not ok:
            return web.json_response({"error": desc}, status=404)
        return web.json_response({
            "success": True,
            "product_id": product_id,
            "description": desc,
            "supplier_description": desc,
            "message": "Deskripsi produk berhasil direset ke deskripsi asli supplier!"
        })

    async def api_reset_all_supplier_descriptions(self, request):
        from core.product_utils import reset_all_products_to_supplier_descriptions
        updated, total = await reset_all_products_to_supplier_descriptions(
            db=self.db,
            dc_client=self.digitalcore_client,
            prime_client=self.prime_client,
        )
        return web.json_response({
            "success": True,
            "updated": updated,
            "total": total,
            "message": f"Berhasil me-restore deskripsi {updated} dari {total} produk ke deskripsi asli supplier!"
        })

    async def api_auto_fix_icons(self, request):
        """Auto-detect and assign clean authentic emojis to all products based on their brand/name."""
        products = await self.db.get_all_products(enabled_only=False)
        updated_count = 0
        for p in products:
            new_emoji = guess_product_emoji(p.name, p.category)
            if new_emoji and new_emoji != p.emoji:
                p.emoji = new_emoji
                await self.db.upsert_product(p)
                updated_count += 1
        return web.json_response({"success": True, "updated": updated_count, "total": len(products)})

    async def api_auto_translate_names(self, request):
        """Normalize and translate foreign-language (Vietnamese/Thai) product names to English."""
        from bots.common.translator import async_normalize_foreign_product_name
        products = await self.db.get_all_products(enabled_only=False)
        updated_count = 0
        for p in products:
            if getattr(p, "is_custom_name", False):
                continue
            new_name = await async_normalize_foreign_product_name(p.name, use_web_fallback=True)
            if new_name and new_name != p.name:
                await self.db.update_product_name(p.id, new_name, is_custom_name=False)
                updated_count += 1
        return web.json_response({"success": True, "updated": updated_count, "total": len(products)})

    async def api_reorganize_catalog(self, request):
        """Preserve Pages 1-2 (top 20) untouched and neatly group Page 3+ by brand & AI-first flow."""
        res = await self.db.reorganize_catalog_preserving_top(fixed_top_slots=20)
        return web.json_response({"success": True, **res})

    async def api_get_menu_icons(self, request):
        """Retrieve all configurable Telegram bot menu & navigation icons."""
        icons = await load_menu_icons(self.db)
        return web.json_response(icons)

    async def api_save_menu_icons(self, request):
        """Save customized menu & navigation icons to app_settings."""
        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        for k in DEFAULT_ICONS.keys():
            if k in data:
                val = str(data[k]).strip()
                await self.db.set_setting(k, val)

        invalidate_icons_cache()
        updated = await load_menu_icons(self.db)
        logger.info(f"Custom menu icons updated successfully: {updated}")
        return web.json_response({"success": True, "icons": updated})

    async def api_get_bot_panels(self, request):
        """Retrieve all configurable store bot panels, menu icons, button labels, and descriptions."""
        panels = await load_bot_panels(self.db)
        return web.json_response({"success": True, "panels": panels})

    async def api_save_bot_panel(self, request):
        """Save customized icon, button label, and description for store bot panels."""
        try:
            data = await request.json()
        except Exception:
            try:
                raw = await request.text()
                data = json.loads(raw) if raw else {}
            except Exception:
                data = {}

        if not data:
            return web.json_response({"error": "Invalid or empty JSON body"}, status=400)

        # Handle batch update if data contains "panels" dictionary
        if "panels" in data and isinstance(data["panels"], dict):
            for pkey, pvals in data["panels"].items():
                if isinstance(pvals, dict):
                    await save_bot_panel(
                        self.db,
                        pkey,
                        pvals.get("icon"),
                        pvals.get("btn_text"),
                        pvals.get("description"),
                    )
            updated = await load_bot_panels(self.db)
            return web.json_response({"success": True, "panels": updated})

        pkey = data.get("key")
        if not pkey:
            return web.json_response({"error": "Missing 'key' parameter"}, status=400)

        icon = data.get("icon")
        btn_text = data.get("btn_text")
        description = data.get("description")

        ok = await save_bot_panel(self.db, pkey, icon, btn_text, description)
        updated = await load_bot_panels(self.db)
        logger.info(f"Custom bot panel '{pkey}' updated: success={ok}")
        return web.json_response({"success": ok, "panel": updated.get(pkey), "panels": updated})

    async def api_reset_bot_panel(self, request):
        """Reset a specific panel or all panels to default factory settings."""
        try:
            data = await request.json()
        except Exception:
            data = {}

        pkey = data.get("key", "all")
        ok = await reset_bot_panel(self.db, pkey)
        updated = await load_bot_panels(self.db)
        logger.info(f"Bot panel reset ('{pkey}'): success={ok}")
        return web.json_response({"success": ok, "panels": updated})

    async def api_apply_features_template(self, request):
        """
        Duplicate / apply features (icon badges) from one product to ALL other products.
        CRITICAL: Leaves each product's specific description completely intact!
        """
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        source_id = int(data.get("source_product_id", 0))
        raw_feats = data.get("features", [])

        if isinstance(raw_feats, str):
            features_list = [f.strip() for f in raw_feats.split("\n") if f.strip()]
        elif isinstance(raw_feats, list):
            features_list = [str(f).strip() for f in raw_feats if str(f).strip()]
        else:
            features_list = []

        if not features_list and source_id > 0:
            p = await self.db.get_product(source_id)
            if p and p.features:
                features_list = p.features

        if not features_list:
            features_list = ["☑️ Activation Link", "⚡ Instant Delivery", "🌐 Global"]

        # Also update the source product if source_id > 0
        if source_id > 0:
            await self.db.update_product_features(source_id, features_list)

        # Apply to all other products (WITHOUT touching descriptions!)
        updated_count = await self.db.apply_features_to_all_products(source_id, features_list)

        logger.info(f"Features template applied from #{source_id} to {updated_count} products: {features_list}")
        return web.json_response({
            "success": True,
            "updated_count": updated_count,
            "features": features_list,
            "message": f"Template ikon & fitur berhasil diterapkan ke {updated_count} produk! Deskripsi khusus masing-masing produk tetap aman & terjaga."
        })

    async def api_add_supplier(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        raw_user = data.get("bot_username", "").strip()
        name = data.get("name", "").strip()
        balance = float(data.get("balance", 0.0))
        min_alert = float(data.get("min_balance", 10.0))

        if not raw_user:
            return web.json_response({"error": "Username bot tidak boleh kosong"}, status=400)

        clean_user = "@" + raw_user.lstrip("@").strip()
        sup_id = "sup_" + re.sub(r'[^a-zA-Z0-9_]', '', clean_user.lstrip("@")).lower()

        existing = await self.db.get_supplier(sup_id)
        if existing:
            return web.json_response({"error": f"Supplier {clean_user} sudah terdaftar"}, status=400)

        supplier = Supplier(
            id=sup_id,
            name=name or clean_user.lstrip("@").replace("_", " ").title(),
            bot_username=clean_user,
            deposit_balance=balance,
            min_balance_alert=min_alert,
            currency="USD",
            status=SupplierStatus.ACTIVE,
        )
        await self.db.upsert_supplier(supplier)
        return web.json_response({
            "success": True,
            "supplier": {
                "id": supplier.id,
                "name": supplier.name,
                "bot_username": supplier.bot_username,
                "balance": supplier.deposit_balance,
            }
        })

    async def api_get_channel_config(self, request):
        cfg = await get_channel_gate_config(self.db)
        history = await get_broadcast_history(self.db)
        order_uname = await get_bot_username(self.order_bot, "heyalkstore_bot")
        stock_uname = await get_bot_username(self.stock_bot, "heyalk_bot")
        return web.json_response({
            "config": cfg,
            "history": history,
            "bots": {
                "order_username": f"@{order_uname}",
                "stock_username": f"@{stock_uname}",
                "order_admin_url": build_admin_deep_link(order_uname),
                "stock_admin_url": build_admin_deep_link(stock_uname),
                "order_online": self.order_bot is not None,
                "stock_online": self.stock_bot is not None,
            },
        })

    @staticmethod
    def _mask_bot_token(tok: str) -> str:
        s = (tok or "").strip()
        if not s or ":" not in s:
            return "Belum diisi / placeholder"
        bot_id, secret = s.split(":", 1)
        return f"{bot_id}:••••{secret[-4:]}" if len(secret) >= 4 else f"{bot_id}:••••"

    @staticmethod
    def _read_env_tokens() -> dict[str, str]:
        from config.settings import ENV_PATH, ORDER_BOT_TOKEN, STOCK_BOT_TOKEN
        vals = {"ORDER_BOT_TOKEN": ORDER_BOT_TOKEN, "STOCK_BOT_TOKEN": STOCK_BOT_TOKEN}
        try:
            if ENV_PATH.exists():
                for line in ENV_PATH.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    k = k.strip()
                    if k in vals:
                        vals[k] = v.strip().strip('"').strip("'")
        except Exception:
            pass
        return vals

    async def api_get_bot_tokens(self, request):
        vals = self._read_env_tokens()
        order_tok = vals["ORDER_BOT_TOKEN"]
        stock_tok = vals["STOCK_BOT_TOKEN"]
        order_uname = await get_bot_username(self.order_bot, "heyalkstore_bot")
        stock_uname = await get_bot_username(self.stock_bot, "heyalk_bot")
        return web.json_response({
            "stock_bot": {
                "configured": bool(stock_tok and ":" in stock_tok and not stock_tok.startswith("STORED")),
                "masked": self._mask_bot_token(stock_tok),
                "online": self.stock_bot is not None,
                "username": f"@{stock_uname}",
            },
            "order_bot": {
                "configured": bool(order_tok and ":" in order_tok and not order_tok.startswith("STORED")),
                "masked": self._mask_bot_token(order_tok),
                "online": self.order_bot is not None,
                "username": f"@{order_uname}",
            },
        })

    async def _validate_telegram_token_live(self, token: str, label: str) -> tuple[bool, str, str]:
        tok = (token or "").strip()
        if not re.match(r"^\d{6,14}:[A-Za-z0-9_-]{25,60}$", tok):
            return False, "", f"Format token {label} tidak valid (harus berbentuk 123456789:ABC... dari @BotFather)."
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as sess:
                async with sess.get(f"https://api.telegram.org/bot{tok}/getMe") as resp:
                    payload = await resp.json()
                    if resp.status == 200 and payload.get("ok"):
                        uname = payload.get("result", {}).get("username", "")
                        return True, f"@{uname}" if uname else "OK", ""
                    return False, "", f"Token {label} ditolak Telegram: {payload.get('description', resp.status)}"
        except Exception as e:
            return False, "", f"Gagal menghubungi API Telegram untuk {label}: {e}"

    async def api_save_bot_tokens(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        new_stock = (data.get("stock_bot_token") or "").strip()
        new_order = (data.get("order_bot_token") or "").strip()
        if not new_stock and not new_order:
            return web.json_response({"error": "Masukkan minimal 1 token bot baru untuk diperbarui."}, status=400)

        verified = {}
        if new_stock:
            ok, uname, err = await self._validate_telegram_token_live(new_stock, "Bot Utama (STOCK_BOT_TOKEN)")
            if not ok:
                return web.json_response({"error": err}, status=400)
            verified["STOCK_BOT_TOKEN"] = new_stock
            verified["stock_username"] = uname

        if new_order:
            ok, uname, err = await self._validate_telegram_token_live(new_order, "Bot Store (ORDER_BOT_TOKEN)")
            if not ok:
                return web.json_response({"error": err}, status=400)
            verified["ORDER_BOT_TOKEN"] = new_order
            verified["order_username"] = uname

        from config.settings import ENV_PATH
        try:
            existing = ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines() if ENV_PATH.exists() else []
            updated_lines = []
            seen_keys = set()
            for line in existing:
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    k = stripped.split("=", 1)[0].strip()
                    if k in verified:
                        updated_lines.append(f"{k}={verified[k]}")
                        seen_keys.add(k)
                        continue
                updated_lines.append(line)
            for k in ("ORDER_BOT_TOKEN", "STOCK_BOT_TOKEN"):
                if k in verified and k not in seen_keys:
                    updated_lines.append(f"{k}={verified[k]}")
            ENV_PATH.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
        except Exception as e:
            return web.json_response({"error": f"Gagal menulis config/.env: {e}"}, status=500)

        # Schedule clean process restart so PM2 immediately reloads both bots online
        async def _delayed_restart():
            await asyncio.sleep(1.2)
            os._exit(0)

        asyncio.create_task(_delayed_restart())

        return web.json_response({
            "success": True,
            "restarting": True,
            "stock_username": verified.get("stock_username", ""),
            "order_username": verified.get("order_username", ""),
            "message": "Token tervalidasi & tersimpan! Server sedang restart otomatis (3 detik) agar bot langsung online...",
        })

    async def api_save_channel_config(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        try:
            cfg = await save_channel_gate_config(self.db, data or {})
        except ValueError as ve:
            return web.json_response({"error": str(ve)}, status=400)
        return web.json_response({"success": True, "config": cfg})

    async def api_check_channel_health(self, request):
        report = await probe_channel_bot_health(
            self.db, order_bot=self.order_bot, stock_bot=self.stock_bot
        )
        return web.json_response(report)

    async def api_get_broadcast_templates(self, request):
        store_uname = await resolve_store_bot_username(self.db, order_bot=self.order_bot, stock_bot=self.stock_bot)
        cfg = await get_channel_gate_config(self.db)
        pf = await get_promo_cta_flags(self.db)
        stock_text, _ = await build_auto_stock_promo_broadcast(self.db, store_bot_username=store_uname)
        welcome_text, _ = await build_welcome_pin_broadcast(cfg, store_bot_username=store_uname, promo_flags=pf)

        active_promos_lines = []
        if pf["canva_enabled"]:
            active_promos_lines.append("🎨 <b>Canva Pro Official Team</b> — GRATIS!")
        if pf["capcut_enabled"]:
            active_promos_lines.append(
                f"🎁 <b>{html.escape(pf['capcut_title'])}</b> — GRATIS! ({html.escape(pf['capcut_subtitle'])})"
            )
        promo_bullets = "\n".join(f"• {x}" for x in active_promos_lines) if active_promos_lines else "• 🎁 Event Voucher &amp; Giveaway Member Channel!"
        claim_summary_line = (
            f"• 🎁 Klaim Gratis {' &amp; '.join(filter(None, ['Canva Pro' if pf['canva_enabled'] else '', pf['capcut_title'] if pf['capcut_enabled'] else '']))} langsung di @{html.escape(store_uname)}!\n\n"
            if active_promos_lines
            else f"• ⚡ Akses cepat ke @{html.escape(store_uname)}!\n\n"
        )

        return web.json_response({
            "templates": {
                "stock_live": stock_text,
                "welcome_pin": welcome_text,
                "promo": (
                    "🔥 <b>PROMO SPESIAL MEMBER CHANNEL!</b>\n\n"
                    "Nikmati harga termurah &amp; stok resmi bergaransi penuh:\n"
                    "• ✨ Gemini Pro / ChatGPT Plus\n"
                    "• ▶️ YouTube &amp; Spotify Premium\n"
                    f"{claim_summary_line}"
                    "⚡ <i>Order 24/7 otomatis via QRIS &amp; DANA tanpa antri admin!</i>"
                ),
                "restock": (
                    "📦 <b>RESTOCK BESAR-BESARAN HARI INI!</b>\n\n"
                    "Akun favorit Anda baru saja diisi ulang stoknya dan siap kirim instan:\n"
                    "• ✅ Proses otomatis 3–5 detik setelah bayar\n"
                    "• 🛡️ Garansi penuh sesuai durasi paket\n\n"
                    "Klik tombol di bawah untuk langsung cek stok di bot ⚡"
                ),
                "free_claims": (
                    f"🎁 <b>EVENT KLAIM GRATIS MEMBER CHANNEL!</b>\n\n"
                    f"Khusus kamu yang sudah bergabung di <b>{html.escape(cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE)}</b>:\n"
                    f"{promo_bullets}\n\n"
                    "👉 Tekan tombol klaim di bawah sebelum kuota batch hari ini penuh!"
                ),
                "info": (
                    "📢 <b>PENGUMUMAN LAYANAN HEYALK STORE</b>\n\n"
                    "Pembayaran QRIS Dinamis, DANA, &amp; Saldo Dompet aktif 24/7 otomatis.\n"
                    "Pastikan tetap berada di channel ini untuk info harga turun &amp; restock tercepat! 🌟"
                ),
            }
        })

    async def api_broadcast_auto_stock(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        channel_input = (data.get("channel") or "").strip()
        pin_message = bool(data.get("pin_message", False))
        preferred_bot = (data.get("preferred_bot") or "").strip()
        store_uname = await resolve_store_bot_username(self.db, order_bot=self.order_bot, stock_bot=self.stock_bot)
        stock_text, stock_kb = await build_auto_stock_promo_broadcast(self.db, store_bot_username=store_uname)
        res = await send_rich_channel_broadcast(
            self.db,
            text=stock_text,
            order_bot=self.order_bot,
            stock_bot=self.stock_bot,
            channel_override=channel_input,
            cta_mode="favorites",
            pin_message=pin_message,
            preferred_bot=preferred_bot,
            wrap_header=False,
            content_is_html=True,
            reply_markup_override=stock_kb,
        )
        if not res.get("success"):
            return web.json_response({"error": res.get("error", "Gagal broadcast")}, status=400)
        res["history"] = await get_broadcast_history(self.db)
        return web.json_response(res)

    async def api_broadcast_welcome_pin(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        channel_input = (data.get("channel") or "").strip()
        preferred_bot = (data.get("preferred_bot") or "").strip()
        cfg = await get_channel_gate_config(self.db)
        pf = await get_promo_cta_flags(self.db)
        store_uname = await resolve_store_bot_username(self.db, order_bot=self.order_bot, stock_bot=self.stock_bot)
        welcome_text, _ = await build_welcome_pin_broadcast(cfg, store_bot_username=store_uname, promo_flags=pf)
        res = await send_rich_channel_broadcast(
            self.db,
            text=welcome_text,
            order_bot=self.order_bot,
            stock_bot=self.stock_bot,
            channel_override=channel_input,
            cta_mode="favorites",
            pin_message=True,
            preferred_bot=preferred_bot,
            wrap_header=False,
            content_is_html=True,
        )
        if not res.get("success"):
            return web.json_response({"error": res.get("error", "Gagal memposting sambutan")}, status=400)
        res["history"] = await get_broadcast_history(self.db)
        return web.json_response(res)

    async def api_broadcast_channel(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        message_text = (data.get("message") or "").strip()
        image_url = (data.get("image_url") or "").strip()
        if not message_text and not image_url:
            return web.json_response({"error": "Isi pesan siaran atau URL gambar terlebih dahulu"}, status=400)

        channel_input = (data.get("channel") or "").strip()
        if channel_input:
            await save_channel_gate_config(self.db, {"channel": channel_input})

        cta_mode = (data.get("cta_mode") or "none").strip()
        pin_message = bool(data.get("pin_message", False))
        preferred_bot = (data.get("preferred_bot") or "").strip()
        wrap_header = bool(data.get("wrap_header", False))
        content_is_html = bool(data.get("is_html", False)) or ("<b>" in message_text or "<i>" in message_text or "<code>" in message_text)

        product_id = None
        if data.get("product_id"):
            try:
                product_id = int(data["product_id"])
            except Exception:
                product_id = None

        res = await send_rich_channel_broadcast(
            self.db,
            text=message_text,
            order_bot=self.order_bot,
            stock_bot=self.stock_bot,
            channel_override=channel_input,
            image_url=image_url,
            cta_mode=cta_mode,
            product_id=product_id,
            pin_message=pin_message,
            preferred_bot=preferred_bot,
            wrap_header=wrap_header,
            content_is_html=content_is_html,
        )
        if not res.get("success"):
            return web.json_response({"error": res.get("error", "Gagal mengirim siaran")}, status=400)
        res["history"] = await get_broadcast_history(self.db)
        return web.json_response(res)

    async def api_test_broadcast_channel(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}

        channel_input = (data.get("channel") or "").strip()
        preferred_bot = (data.get("preferred_bot") or "").strip()
        if channel_input:
            await save_channel_gate_config(self.db, {"channel": channel_input})

        cfg = await get_channel_gate_config(self.db)
        store_uname = await resolve_store_bot_username(self.db, order_bot=self.order_bot, stock_bot=self.stock_bot)
        test_msg = (
            f"⚡ <b>TES KONEKSI CHANNEL — {html.escape(cfg.get('channel_title') or DEFAULT_CHANNEL_TITLE)}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✅ <b>Koneksi Bot Utama &amp; Channel Berhasil!</b>\n"
            f"Siaran promo, daftar stok otomatis, dan Gate Wajib Join siap digunakan.\n\n"
            f"🛍️ <b>Toko Resmi:</b> @{html.escape(store_uname)}"
        )
        res = await send_rich_channel_broadcast(
            self.db,
            text=test_msg,
            order_bot=self.order_bot,
            stock_bot=self.stock_bot,
            channel_override=channel_input,
            cta_mode="favorites",
            pin_message=False,
            preferred_bot=preferred_bot,
            wrap_header=False,
            content_is_html=True,
        )
        if not res.get("success"):
            return web.json_response({"error": res.get("error", "Gagal mengirim tes")}, status=400)
        res["history"] = await get_broadcast_history(self.db)
        return web.json_response(res)


    async def api_get_currency_rate(self, request):
        from core.currency import get_usd_to_idr_rate, format_idr
        rate = await get_usd_to_idr_rate(self.db)
        return web.json_response({
            "rate": rate,
            "rate_formatted": format_idr(rate),
            "currency": "IDR",
            "base": "USD",
        })

    async def api_refresh_currency_rate(self, request):
        from core.currency import get_usd_to_idr_rate, format_idr
        rate = await get_usd_to_idr_rate(self.db, force_refresh=True)
        return web.json_response({
            "success": True,
            "rate": rate,
            "rate_formatted": format_idr(rate),
            "message": f"Kurs real-time diperbarui: $1 USD = {format_idr(rate)}",
        })

    async def api_apply_margin_all(self, request):
        from core.currency import apply_50percent_margin_all_products
        margin = 50.0
        try:
            body = await request.json()
            if "margin" in body:
                margin = float(body["margin"])
        except Exception:
            pass

        res = await apply_50percent_margin_all_products(self.db, margin_percent=margin)
        return web.json_response(res)

    async def api_system_summary(self, request):
        dc_me = await self.digitalcore_client.get_me() if self.digitalcore_client else {}
        prime_bal = await self.prime_client.get_balance() if self.prime_client else {}
        blaze_bal = await self.blaze_client.get_balance() if self.blaze_client else {}
        nexvora_bal = await self.nexvora_client.get_balance() if self.nexvora_client else {}
        nanolaroma_bal = await self.nanolaroma_client.get_balance(db=self.db) if self.nanolaroma_client else {}
        products = await self.db.get_all_products(enabled_only=False)

        dc_count = len([p for p in products if p.supplier_id == 'digitalcore'])
        prime_count = len([p for p in products if p.supplier_id == 'prime_digital'])
        blaze_count = len([p for p in products if p.supplier_id == 'blaze_ott'])
        nexvora_count = len([p for p in products if p.supplier_id == 'nexvora'])
        nanolaroma_count = len([p for p in products if p.supplier_id == 'nanolaroma'])

        dc_sup = await self.db.get_supplier("digitalcore")
        prime_sup = await self.db.get_supplier("prime_digital")
        blaze_sup = await self.db.get_supplier("blaze_ott")
        nexvora_sup = await self.db.get_supplier("nexvora")
        nanolaroma_sup = await self.db.get_supplier("nanolaroma")

        dc_balance = float(dc_me["balance"]) if (dc_me.get("success") and "balance" in dc_me) else (dc_sup.deposit_balance if dc_sup else 0.0)
        prime_balance = float(prime_bal["balance"]) if (prime_bal.get("success") and "balance" in prime_bal) else (prime_sup.deposit_balance if prime_sup else 0.0)
        blaze_balance = float(blaze_bal["balance"]) if (blaze_bal.get("success") and "balance" in blaze_bal) else (blaze_sup.deposit_balance if blaze_sup else 0.0)
        nexvora_balance = float(nexvora_bal["balance"]) if (nexvora_bal.get("success") and "balance" in nexvora_bal) else (nexvora_sup.deposit_balance if nexvora_sup else 0.0)
        nanolaroma_balance = float(nanolaroma_bal["balance"]) if (nanolaroma_bal.get("success") and "balance" in nanolaroma_bal) else (nanolaroma_sup.deposit_balance if nanolaroma_sup else 0.0)

        sync_interval_sec = int(await self.db.get_setting("auto_sync_interval", "300"))
        sync_interval_min = max(1, sync_interval_sec // 60)
        smart_router_enabled = (await self.db.get_setting("smart_routing_enabled", "1")) != "0"

        return web.json_response({
            "digitalcore": {
                "name": "DigitalCore Store",
                "bot": "@DCoreStoreBot",
                "connected": dc_me.get("success", False),
                "balance": dc_balance,
                "product_count": dc_count,
            },
            "prime_digital": {
                "name": "Prime Digital AI",
                "bot": "@PrimeDigitalAI",
                "connected": prime_bal.get("success", False),
                "balance": prime_balance,
                "product_count": prime_count,
            },
            "nexvora": {
                "name": "Nexvora Digital Shop",
                "bot": "@NexvoraShop_bot",
                "connected": nexvora_bal.get("success", False),
                "balance": nexvora_balance,
                "product_count": nexvora_count,
            },
            "blaze_ott": {
                "name": "Blaze OTT Shop",
                "bot": "@blazeott_bot",
                "connected": blaze_bal.get("success", False),
                "balance": blaze_balance,
                "product_count": blaze_count,
            },
            "nanolaroma": {
                "name": "Nanolaroma Store",
                "bot": "@HoaStore_bot",
                "connected": nanolaroma_bal.get("success", False),
                "balance": nanolaroma_balance,
                "balance_vnd": nanolaroma_bal.get("balance_vnd", 0),
                "currency": "VND",
                "error": nanolaroma_bal.get("error") if not nanolaroma_bal.get("success") else None,
                "product_count": nanolaroma_count,
            },
            "smart_router": {
                "enabled": smart_router_enabled,
                "recent_failovers": RECENT_FAILOVERS[:5],
            },
            "autosync": {
                "enabled": True,
                "interval_seconds": sync_interval_sec,
                "interval_minutes": sync_interval_min,
                "last_sync": get_last_sync_time_str(),
            },
            "catalog": {
                "total": len(products),
                "in_stock": len([p for p in products if p.stock > 0 and p.enabled]),
            }
        })

    async def api_get_sync_interval(self, request):
        sec = int(await self.db.get_setting("auto_sync_interval", "300"))
        return web.json_response({
            "success": True,
            "interval_seconds": sec,
            "interval_minutes": max(1, sec // 60),
            "last_sync": get_last_sync_time_str(),
        })

    async def api_set_sync_interval(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        try:
            sec = int(data.get("interval_seconds") or (int(data.get("interval_minutes", 5)) * 60))
        except (ValueError, TypeError):
            sec = 300
        sec = max(60, sec)
        await self.db.set_setting("auto_sync_interval", str(sec))

        from core.sync import get_global_auto_sync
        timer = get_global_auto_sync()
        if timer:
            timer.set_interval(sec)

        from core.stock_batcher import stock_batch_manager
        stock_batch_manager.set_interval(sec)

        return web.json_response({
            "success": True,
            "interval_seconds": sec,
            "interval_minutes": max(1, sec // 60),
        })


    async def api_fulfill_manual_order(self, request):
        order_id = int(request.match_info["id"])
        try:
            data = await request.json()
        except Exception:
            data = {}
        delivery_data = (data.get("delivery_data", "") or data.get("credentials", "") or "").strip()
        if not delivery_data:
            return web.json_response({"error": "Kredensial / data lisensi tidak boleh kosong"}, status=400)

        order = await self.db.get_order(order_id)
        if not order:
            return web.json_response({"error": "Pesanan tidak ditemukan"}, status=404)

        is_replacement = data.get("is_replacement", None)
        admin_note = data.get("admin_note", "Web Dashboard")

        from core.order_files import deliver_manual_credentials
        ok, msg = await deliver_manual_credentials(
            db=self.db,
            order=order,
            new_delivery_data=delivery_data,
            order_bot=self.order_bot,
            is_replacement=is_replacement,
            admin_note=admin_note
        )
        return web.json_response({"success": ok, "message": msg, "reason": "delivered" if ok else "failed"})

    async def api_fulfill_test_order(self, request):
        order_id = int(request.match_info["id"])
        order = await self.db.get_order(order_id)
        if not order:
            return web.json_response({"error": "Order not found"}, status=404)

        product = await self.db.get_product(order.product_id)
        if not self.engine:
            return web.json_response({"error": "Order engine not configured"}, status=500)

        sample = self.engine.generate_sample_credentials(product)
        res = await self.engine.fulfill_order_manually(order_id, sample)
        return web.json_response(res)

    async def api_get_welcome_message(self, request):
        from core.menu_icons import get_welcome_text
        from bots.common.i18n import STRINGS
        custom = get_welcome_text()
        default_text = STRINGS.get("id", {}).get("welcome", "")
        return web.json_response({
            "text": custom if custom else default_text,
            "is_default": custom is None,
            "default_text": default_text,
        })

    async def api_save_welcome_message(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        text = (data.get("text", "") or "").strip()
        from core.menu_icons import set_welcome_text, invalidate_icons_cache, load_menu_icons
        await set_welcome_text(self.db, text)
        invalidate_icons_cache()
        await load_menu_icons(self.db)
        return web.json_response({"success": True})

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant's phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot
            if self.stock_bot and ADMIN_USER_ID:
                try:
                    prod = await self.db.get_product(order.product_id)
                    p_name = prod.name if prod else f"Product #{order.product_id}"
                    buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
                    alert_text = (
                        f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"🧾 <b>Order:</b> <code>#ORD-{order.id}</code>\n"
                        f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                        f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                        f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                        f"🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"
                    )
                    await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_get_system_modes(self, request):
        from core.menu_icons import get_test_mode, get_auto_confirm_payment
        return web.json_response({
            "test_mode": get_test_mode(),
            "auto_confirm_payment": get_auto_confirm_payment(),
        })

    async def api_save_system_modes(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        test_mode = bool(data.get("test_mode", False))
        auto_confirm = bool(data.get("auto_confirm_payment", False))

        from core.menu_icons import set_test_mode, set_auto_confirm_payment
        await set_test_mode(self.db, test_mode)
        await set_auto_confirm_payment(self.db, auto_confirm)
        return web.json_response({
            "success": True,
            "test_mode": test_mode,
            "auto_confirm_payment": auto_confirm,
        })

    async def api_get_default_product_desc(self, request):
        """Get the stored default product description template."""
        desc = await self.db.get_setting("default_product_description", "")
        default_template = (
            "☑️ Activation Link\n"
            "⚡ Instant Delivery\n"
            "🌐 Global Access\n"
            "🛡️ Official & Guaranteed\n"
            "📩 24/7 Customer Support"
        )
        return web.json_response({
            "description": desc if desc.strip() else default_template,
            "is_default": not bool(desc.strip()),
            "default_template": default_template,
        })

    async def api_save_default_product_desc(self, request):
        """Save the default product description template to app_settings."""
        try:
            data = await request.json()
        except Exception:
            data = {}
        desc = (data.get("description", "") or "").strip()
        await self.db.set_setting("default_product_description", desc)
        logger.info(f"Default product description template saved: {desc[:80]}...")
        return web.json_response({"success": True})

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant's phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot
            if self.stock_bot and ADMIN_USER_ID:
                try:
                    prod = await self.db.get_product(order.product_id)
                    p_name = prod.name if prod else f"Product #{order.product_id}"
                    buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
                    alert_text = (
                        f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"🧾 <b>Order:</b> <code>#ORD-{order.id}</code>\n"
                        f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                        f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                        f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                        f"🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"
                    )
                    await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_get_catalog_layout(self, request):
        """Fetch current catalog layout preset and custom pinned products."""
        preset = await self.db.get_setting("catalog_order_preset", "stock_popular")
        custom_pins_raw = await self.db.get_setting("catalog_custom_pins", "[]")
        in_stock_first = (await self.db.get_setting("catalog_in_stock_first", "1")) != "0"
        try:
            custom_pins = json.loads(custom_pins_raw) if custom_pins_raw else []
        except Exception:
            custom_pins = []
        return web.json_response({
            "success": True,
            "preset": preset,
            "custom_pins": custom_pins,
            "in_stock_first": in_stock_first,
        })

    async def api_save_catalog_layout(self, request):
        """Save catalog layout preset, custom pin orders, and stock prioritization."""
        try:
            data = await request.json()
        except Exception:
            data = {}
        preset = data.get("preset", "stock_popular")
        custom_pins = data.get("custom_pins", [])
        in_stock_first = bool(data.get("in_stock_first", True))

        await self.db.set_setting("catalog_order_preset", preset)
        await self.db.set_setting("catalog_custom_pins", json.dumps(custom_pins))
        await self.db.set_setting("catalog_in_stock_first", "1" if in_stock_first else "0")
        self.db.clear_products_cache()

        return web.json_response({
            "success": True,
            "msg": "Tata letak katalog berhasil disimpan dan langsung aktif di bot store!",
            "preset": preset,
            "custom_pins": custom_pins,
            "in_stock_first": in_stock_first,
        })

    async def api_auto_refill_descriptions(self, request):
        """Scan and auto-refill missing/generic product descriptions from matching sibling products."""
        from core.description_refill import auto_refill_missing_descriptions
        updated = await auto_refill_missing_descriptions(
            self.db, stock_bot=self.stock_bot, admin_user_id=ADMIN_USER_ID
        )
        return web.json_response({
            "success": True,
            "updated_count": len(updated),
            "updated": updated,
            "message": (
                f"Berhasil melengkapi {len(updated)} deskripsi produk otomatis!"
                if updated else "Semua produk aktif sudah memiliki deskripsi yang rapi."
            ),
        })

    async def api_autogen_product_description(self, request):
        """On-demand regenerate description for a specific product from matching siblings."""
        prod_id = int(request.match_info["id"])
        from core.description_refill import regenerate_product_description_from_siblings
        res = await regenerate_product_description_from_siblings(self.db, prod_id)
        if not res.get("success"):
            return web.json_response({"error": res.get("error", "Gagal auto-generate")}, status=400)
        return web.json_response({
            "success": True,
            "product_id": prod_id,
            "description": res["new_desc"],
            "source": res["source"],
            "message": f"Deskripsi berhasil di-generate dari {res['source']}!",
        })

    async def api_apply_default_desc_all(self, request):
        """
        Apply the saved default product description template to ALL products.
        This REPLACES each product's description with the template.
        """
        try:
            data = await request.json()
        except Exception:
            data = {}
        desc = (data.get("description", "") or "").strip()
        if not desc:
            desc = await self.db.get_setting("default_product_description", "")
        if not desc.strip():
            return web.json_response({"error": "Deskripsi default belum diatur"}, status=400)

        # Save template to settings for future use
        await self.db.set_setting("default_product_description", desc)

        # Apply to all products
        products = await self.db.get_all_products(enabled_only=False)
        updated = 0
        for p in products:
            await self.db.update_product_description(p.id, desc)
            updated += 1

        logger.info(f"Default description applied to {updated} products")
        return web.json_response({
            "success": True,
            "updated_count": updated,
            "message": f"Deskripsi default berhasil diterapkan ke {updated} produk!"
        })

    async def api_system_info(self, request):
        return web.json_response({
            "vps_ip": "101.32.245.240",
            "public_domain": "https://heyalk-bot.101.32.245.240.nip.io",
            "store_domain": "http://heyalkstore.101.32.245.240.nip.io",
            "stock_bot": "@heyalk_bot",
            "store_bot": "@heyalkstore_bot",
            "suppliers": ["digitalcore", "prime_digital", "blaze_ott", "nexvora", "nanolaroma"],
            "version": "v1.4.0-interactive",
        })

    # ── Buyer Interaction Detection & Live Analytics Handlers ──

    async def api_interactions_summary(self, request):
        """Aggregate buyer analytics over specified range presets or custom dates."""
        range_key = request.query.get("range", "today")
        start = request.query.get("start")
        end = request.query.get("end")
        data = await interaction_tracker.get_summary(range_key=range_key, start=start, end=end)
        return web.json_response(data)

    async def api_interactions_events(self, request):
        """Polling fallback for realtime buyer events stream."""
        try:
            since = float(request.query.get("since", "0") or 0)
        except ValueError:
            since = 0.0
        try:
            limit = min(100, int(request.query.get("limit", "50") or 50))
        except ValueError:
            limit = 50
        events = await interaction_tracker.get_events_since(since_ts=since, limit=limit)
        live = interaction_tracker.live_counts()
        online = interaction_tracker.online_users(300)
        return web.json_response({
            "events": events,
            "live": live,
            "online": online,
        })

    async def api_interactions_stream(self, request):
        """Server-Sent Events (SSE) streaming live buyer interactions to dashboard."""
        response = web.StreamResponse(
            status=200,
            reason="OK",
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "Access-Control-Allow-Origin": "*",
            }
        )
        await response.prepare(request)

        q = interaction_tracker.subscribe()
        try:
            # 1. Send initial snapshot upon connection
            init_payload = {
                "type": "init",
                "live": interaction_tracker.live_counts(),
                "recent": interaction_tracker.recent_events(limit=40),
                "online": interaction_tracker.online_users(300),
            }
            await response.write(f"data: {json.dumps(init_payload)}\n\n".encode("utf-8"))

            # 2. Event loop: stream live actions or ping heartbeat
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=12.0)
                    await response.write(f"data: {json.dumps(msg)}\n\n".encode("utf-8"))
                except asyncio.TimeoutError:
                    hb = {
                        "type": "heartbeat",
                        "live": interaction_tracker.live_counts(),
                        "online": interaction_tracker.online_users(300),
                    }
                    await response.write(f"data: {json.dumps(hb)}\n\n".encode("utf-8"))
        except (asyncio.CancelledError, ConnectionResetError, Exception) as e:
            logger.debug(f"SSE client disconnected: {e}")
        finally:
            interaction_tracker.unsubscribe(q)

        return response

    async def api_interactions_user(self, request):
        """Retrieve full clickstream journey of a single buyer."""
        try:
            user_id = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "Invalid user_id"}, status=400)
        limit = min(300, int(request.query.get("limit", "150")))
        data = await interaction_tracker.get_user_journey(user_id=user_id, limit=limit)
        return web.json_response(data)

    async def api_interactions_export(self, request):
        """Download interaction events as CSV for offline analysis."""
        range_key = request.query.get("range", "7d")
        start = request.query.get("start")
        end = request.query.get("end")
        csv_text = await interaction_tracker.export_csv(range_key=range_key, start=start, end=end)
        ts_slug = get_wib_now().strftime("%Y%m%d_%H%M%S")
        filename = f"interaksi_pembeli_{range_key}_{ts_slug}.csv"
        return web.Response(
            text=csv_text,
            content_type="text/csv",
            charset="utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            }
        )

    async def api_interactions_settings(self, request):
        """Update tracker settings (e.g. ignore admin's own bot testing)."""
        try:
            body = await request.json()
        except Exception:
            body = {}
        if "exclude_admin" in body:
            await interaction_tracker.set_exclude_admin(bool(body["exclude_admin"]))
        return web.json_response({
            "success": True,
            "exclude_admin": interaction_tracker.exclude_admin,
            "retention_days": interaction_tracker.retention_days,
        })

    async def api_interactions_reset(self, request):
        """Reset / clear interaction tracking logs."""
        deleted = await interaction_tracker.reset_all()
        return web.json_response({"success": True, "deleted": deleted})

    async def api_get_canva_promo(self, request):
        """Get Canva promo settings and statistics."""
        if not self._check_auth(request):
            return web.json_response({"error": "Unauthorized"}, status=401)
        cfg = await self.db.get_canva_promo_settings()
        stats = await self.db.get_promo_stats("canva_pro")
        return web.json_response({
            "success": True,
            "settings": cfg,
            "stats": stats,
        })

    async def api_save_canva_promo(self, request):
        """Save Canva promo settings."""
        if not self._check_auth(request):
            return web.json_response({"error": "Unauthorized"}, status=401)
        try:
            data = await request.json()
        except Exception:
            data = dict(await request.post())

        await self.db.set_canva_promo_settings(
            enabled=data.get("enabled"),
            link=data.get("link"),
            guide=data.get("guide"),
            hide_after_claim=data.get("hide_after_claim"),
            btn_text=data.get("btn_text"),
        )
        return web.json_response({"success": True})

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant's phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot
            if self.stock_bot and ADMIN_USER_ID:
                try:
                    prod = await self.db.get_product(order.product_id)
                    p_name = prod.name if prod else f"Product #{order.product_id}"
                    buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
                    alert_text = (
                        f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"🧾 <b>Order:</b> <code>#ORD-{order.id}</code>\n"
                        f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                        f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                        f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                        f"🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"
                    )
                    await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_reset_canva_claim(self, request):
        """Reset Canva promo claim for a specific user ID."""
        if not self._check_auth(request):
            return web.json_response({"error": "Unauthorized"}, status=401)
        try:
            data = await request.json()
        except Exception:
            data = dict(await request.post())

        user_id = data.get("user_id")
        if not user_id:
            return web.json_response({"error": "user_id is required"}, status=400)
        ok = await self.db.reset_promo_claim(int(user_id), "canva_pro")
        return web.json_response({"success": ok})

    async def api_get_capcut_promo(self, request):
        """Get CapCut promo settings and statistics."""
        if not self._check_auth(request):
            return web.json_response({"error": "Unauthorized"}, status=401)
        cfg = await self.db.get_capcut_promo_settings()
        stats = await self.db.get_promo_stats("capcut_pro")
        return web.json_response({
            "success": True,
            "settings": cfg,
            "stats": stats,
        })

    async def api_save_capcut_promo(self, request):
        """Save CapCut promo settings."""
        if not self._check_auth(request):
            return web.json_response({"error": "Unauthorized"}, status=401)
        try:
            data = await request.json()
        except Exception:
            data = dict(await request.post())

        creds = (data.get("credentials") or data.get("link") or "").strip()
        await self.db.set_capcut_promo_settings(
            enabled=data.get("enabled"),
            title=data.get("title"),
            subtitle=data.get("subtitle"),
            action_url=data.get("action_url"),
            channel_btn_text=data.get("channel_btn_text"),
            link=creds,
            credentials=creds,
            guide=data.get("guide"),
            hide_after_claim=data.get("hide_after_claim"),
            btn_text=data.get("btn_text"),
        )
        return web.json_response({"success": True})

    async def api_dana_notification_test(self, request):
        """Health check endpoint to test if DANA webhook is reachable."""
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"
        token = request.query.get("token") or request.headers.get("X-Dana-Token")
        auth_ok = (token == secret) if token else False
        return web.json_response({
            "status": "online",
            "service": "Heyalk DANA Bisnis QRIS Webhook",
            "auth_valid": auth_ok,
            "instructions": "Send POST with JSON or text containing notification from DANA Bisnis",
            "sample_json": {"title": "DANA Bisnis", "text": "Pembayaran diterima sebesar Rp 25.147 dari heyalkstore, Konter"}
        })

    async def api_dana_notification(self, request):
        """
        DANA Bisnis Notification Webhook handler.
        Endpoint: POST /api/payment/dana/notification or /api/webhook/dana-notif
        Triggered by MacroDroid / Notification Forwarder / Tasker on merchant's phone
        when a push notification from DANA arrives.
        """
        from core.payment import extract_payment_amount_from_text
        token = request.query.get("token") or request.headers.get("X-Dana-Token") or request.headers.get("Authorization", "").replace("Bearer ", "")
        secret = await self.db.get_setting("payment_dana_webhook_secret") or "heyalk_dana_sec_2026"

        if token and token != secret:
            logger.warning(f"DANA webhook received with invalid token: {token}")
            return web.json_response({"success": False, "error": "Invalid token"}, status=403)

        raw_bytes = await request.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore")
        data = {}
        try:
            data = json.loads(raw_text)
        except Exception:
            try:
                data = dict(await request.post())
            except Exception:
                pass

        logger.info(f"DANA Bisnis Webhook payload received: {raw_text[:200]}")

        # Extract amount from payload
        amount = None
        if isinstance(data, dict):
            if data.get("amount") and str(data["amount"]).replace(".", "").isdigit():
                amount = int(float(str(data["amount"]).replace(".", "")))
            elif data.get("text"):
                amount = extract_payment_amount_from_text(str(data["text"]))
            elif data.get("body"):
                amount = extract_payment_amount_from_text(str(data["body"]))
            elif data.get("message"):
                amount = extract_payment_amount_from_text(str(data["message"]))
            elif data.get("notification"):
                amount = extract_payment_amount_from_text(str(data["notification"]))
            elif data.get("ticker"):
                amount = extract_payment_amount_from_text(str(data["ticker"]))
            elif data.get("title"):
                amount = extract_payment_amount_from_text(str(data["title"]))

        if not amount:
            amount = extract_payment_amount_from_text(raw_text)

        if not amount:
            logger.warning(f"Could not extract payment amount from DANA webhook: {raw_text[:150]}")
            return web.json_response({
                "success": False,
                "error": "No valid amount found in notification text",
                "received_text": raw_text[:100]
            }, status=400)

        logger.info(f"DANA Webhook extracted amount: Rp {amount:,}")

        # Look up pending order with this unique amount
        order = await self.db.find_pending_order_by_qris_amount(amount, max_age_minutes=60)
        if not order:
            logger.warning(f"No matching pending order found for DANA payment of Rp {amount:,}")
            return web.json_response({
                "success": False,
                "amount": amount,
                "message": f"Payment Rp {amount:,} received, but no matching pending order found."
            }, status=200)

        # Fulfill order if not already delivered
        if order.status != OrderStatus.DELIVERED:
            await self.engine.confirm_payment(order.id)
            logger.info(f"Order #{order.id} verified and fulfilled via DANA Webhook! Amount: Rp {amount:,}")

            # Notify admin on Telegram stock_bot
            if self.stock_bot and ADMIN_USER_ID:
                try:
                    prod = await self.db.get_product(order.product_id)
                    p_name = prod.name if prod else f"Product #{order.product_id}"
                    buyer_str = f"@{html.escape(order.customer_username)}" if order.customer_username else f"ID: <code>{order.customer_id}</code>"
                    alert_text = (
                        f"⚡ <b>PEMBAYARAN QRIS DANA BERHASIL (AUTO-VERIFIED)!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"🧾 <b>Order:</b> <code>#ORD-{order.id}</code>\n"
                        f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b>\n"
                        f"💵 <b>Nominal Masuk:</b> <b>Rp {amount:,}</b>\n"
                        f"👤 <b>Pembeli:</b> {buyer_str}\n\n"
                        f"🚀 <i>Pesanan telah diproses dan akun langsung dikirimkan otomatis ke pembeli!</i>"
                    )
                    await self.stock_bot.send_message(ADMIN_USER_ID, alert_text, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Failed to send admin DANA notification: {e}")

            return web.json_response({
                "success": True,
                "order_id": order.id,
                "amount": amount,
                "message": f"Order #{order.id} automatically confirmed & fulfilled."
            })

        return web.json_response({
            "success": True,
            "order_id": order.id,
            "amount": amount,
            "message": f"Order #{order.id} was already completed."
        })

    async def api_reset_capcut_claim(self, request):
        """Reset CapCut promo claim for a specific user ID."""
        if not self._check_auth(request):
            return web.json_response({"error": "Unauthorized"}, status=401)
        try:
            data = await request.json()
        except Exception:
            data = dict(await request.post())

        user_id = data.get("user_id")
        if not user_id:
            return web.json_response({"error": "user_id is required"}, status=400)
        ok = await self.db.reset_promo_claim(int(user_id), "capcut_pro")
        return web.json_response({"success": ok})

    # ── Smart Multi-Supplier Router & Failover Endpoints ───────────

    async def api_router_clusters(self, request):
        """Get all clustered products across suppliers with pricing comparisons and active winner."""
        clusters = await get_clustered_products(self.db)
        enabled_setting = await self.db.get_setting("smart_routing_enabled", "1")
        return web.json_response({
            "success": True,
            "smart_routing_enabled": enabled_setting != "0",
            "total_clusters": len(clusters),
            "multi_supplier_count": len([c for c in clusters if c["is_multi_supplier"]]),
            "clusters": clusters,
            "recent_failovers": RECENT_FAILOVERS[:15],
        })

    async def api_router_optimize(self, request):
        """Trigger immediate smart routing optimization and auto-failover."""
        res = await run_smart_routing_optimization(self.db)
        return web.json_response(res)

    async def api_router_toggle(self, request):
        """Toggle smart routing ON/OFF."""
        current = await self.db.get_setting("smart_routing_enabled", "1")
        new_val = "0" if current == "1" else "1"
        await self.db.set_setting("smart_routing_enabled", new_val)
        if new_val == "1":
            await run_smart_routing_optimization(self.db)
        return web.json_response({
            "success": True,
            "smart_routing_enabled": new_val == "1",
            "message": "Smart routing diaktifkan!" if new_val == "1" else "Smart routing dinonaktifkan."
        })

    # ── Executive Briefing & Notification Pop-up Endpoint ───────────

    async def api_executive_briefing(self, request):
        """
        Executive Briefing & Smart Notification report:
        - Revenue & profit this week + percentage growth vs previous week
        - Customer interaction volume, % growth, & unique buyers
        - Detail of products most browsed/viewed/scrolled by customers
        - Multi-supplier status & active failover substitutions
        """
        from core.currency import get_usd_to_idr_rate, format_idr
        import math
        rate = await get_usd_to_idr_rate(self.db)

        # 1. Revenue & profit this week (7 days)
        stats_7d = await self.db.get_revenue_stats(7)
        rev_usd = float(stats_7d.get("total_revenue", 0.0))
        profit_usd = float(stats_7d.get("total_profit", 0.0))
        orders_count = int(stats_7d.get("delivered_count", 0))

        rev_idr = int(math.ceil(rev_usd * rate / 1000.0) * 1000) if rev_usd > 0 else 0
        profit_idr = int(math.ceil(profit_usd * rate / 1000.0) * 1000) if profit_usd > 0 else 0

        # Query previous week (days 8–14) for revenue growth delta
        cursor_prev = await self.db.db.execute("""
            SELECT 
                COALESCE(SUM(CASE WHEN status='delivered' THEN our_price ELSE 0 END), 0) as prev_rev,
                COALESCE(SUM(CASE WHEN status='delivered' THEN profit ELSE 0 END), 0) as prev_profit,
                COALESCE(SUM(CASE WHEN status='delivered' THEN 1 ELSE 0 END), 0) as prev_orders
            FROM orders
            WHERE created_at >= datetime('now', '-14 days') AND created_at < datetime('now', '-7 days')
        """)
        row_prev = await cursor_prev.fetchone()
        prev_rev = float(row_prev["prev_rev"]) if row_prev else 0.0

        if prev_rev > 0:
            rev_growth_pct = round(((rev_usd - prev_rev) / prev_rev) * 100, 1)
        elif rev_usd > 0:
            rev_growth_pct = 100.0
        else:
            rev_growth_pct = 0.0

        # 2. Customer Interaction Analytics (last 7 days)
        interactions_summary = {}
        top_scrolled_products = []
        interaction_growth_pct = 0.0
        total_interactions = 0
        unique_users = 0

        try:
            interactions_summary = await interaction_tracker.get_summary("7d")
            total_interactions = interactions_summary.get("total", 0)
            unique_users = interactions_summary.get("unique", 0)
            prev_data = interactions_summary.get("prev", {})
            interaction_growth_pct = prev_data.get("total_delta") or 0.0

            # Products most scrolled / viewed in catalog
            top_raw = interactions_summary.get("top_products", [])
            for tp in top_raw[:8]:
                top_scrolled_products.append({
                    "id": tp.get("product_id"),
                    "name": tp.get("name"),
                    "emoji": tp.get("emoji") or "📦",
                    "views": tp.get("views", 0),
                    "checkouts": tp.get("checkouts", 0),
                    "conversion": tp.get("conversion", 0),
                })
        except Exception as it_err:
            logger.warning(f"Error gathering interactions for briefing: {it_err}")

        # If interaction tracker has few/no rows yet, extract top from orders
        if not top_scrolled_products:
            top_orders = await self.db.get_top_products(limit=6, days=7)
            for top in top_orders:
                top_scrolled_products.append({
                    "id": 0,
                    "name": top.get("name"),
                    "emoji": top.get("emoji") or "📦",
                    "views": top.get("order_count", 0) * 3 + 2,
                    "checkouts": top.get("order_count", 0),
                    "conversion": 100,
                })

        # 3. Multi-Supplier Balances & Status
        dc_me = await self.digitalcore_client.get_me() if self.digitalcore_client else {}
        prime_bal = await self.prime_client.get_balance() if self.prime_client else {}
        blaze_bal = await self.blaze_client.get_balance() if self.blaze_client else {}
        nexvora_bal = await self.nexvora_client.get_balance() if self.nexvora_client else {}
        nanolaroma_bal = await self.nanolaroma_client.get_balance(db=self.db) if self.nanolaroma_client else {}

        dc_sup = await self.db.get_supplier("digitalcore")
        prime_sup = await self.db.get_supplier("prime_digital")
        blaze_sup = await self.db.get_supplier("blaze_ott")
        nexvora_sup = await self.db.get_supplier("nexvora")
        nanolaroma_sup = await self.db.get_supplier("nanolaroma")

        dc_val = float(dc_me.get("balance", 0.0)) if dc_me.get("success") else (dc_sup.deposit_balance if dc_sup else 0.0)
        prime_val = float(prime_bal.get("balance", 0.0)) if prime_bal.get("success") else (prime_sup.deposit_balance if prime_sup else 0.0)
        blaze_val = float(blaze_bal.get("balance", 0.0)) if blaze_bal.get("success") else (blaze_sup.deposit_balance if blaze_sup else 0.0)
        nexvora_val = float(nexvora_bal.get("balance", 0.0)) if nexvora_bal.get("success") else (nexvora_sup.deposit_balance if nexvora_sup else 0.0)
        nanolaroma_val = float(nanolaroma_bal.get("balance", 0.0)) if nanolaroma_bal.get("success") else (nanolaroma_sup.deposit_balance if nanolaroma_sup else 0.0)

        # Retrieve last read timestamp for notification badge calculation
        last_read_str = await self.db.get_setting("notifications_last_read_at", "")
        now_wib = get_wib_now()

        # 4. Actionable Real-Time Notification Feed
        notif_items = []

        # A0. Recent Delivered / Verified Payments (Top-up & Product Orders)
        try:
            cursor_delivered = await self.db.db.execute("""
                SELECT o.id, o.customer_id, o.customer_username, o.product_id, o.our_price, o.notes, o.supplier_id, o.payment_method, o.created_at,
                       p.name as product_name
                FROM orders o
                LEFT JOIN products p ON o.product_id = p.id
                WHERE o.status = 'delivered'
                ORDER BY o.id DESC LIMIT 5
            """)
            delivered_orders = await cursor_delivered.fetchall()
            for do in delivered_orders:
                c_user = f"@{do['customer_username']}" if do['customer_username'] else f"ID {do['customer_id']}"
                is_topup = do['supplier_id'] == 'topup' or do['product_id'] == 0
                if is_topup:
                    tag = f"#TOPUP-{do['id']:06d}"
                    p_name = "Top-Up Saldo Dompet"
                    price_val = 0
                    if do['notes']:
                        m = re.search(r"topup_idr:(\d+)", do['notes'])
                        if m:
                            price_val = int(m.group(1))
                    if not price_val:
                        price_val = int(round(float(do['our_price'] or 0) * rate / 1000.0)) * 1000
                    price_str = f"Rp {price_val:,}".replace(",", ".")
                else:
                    tag = f"#ORD-{do['id']:06d}"
                    p_name = do['product_name'] or f"Produk #{do['product_id']}"
                    price_val = int(round(float(do['our_price'] or 0) * rate))
                    price_str = f"Rp {price_val:,}".replace(",", ".")
                
                method_txt = f" ({do['payment_method'].upper()})" if do['payment_method'] else ""
                item_created = str(do['created_at'] or '')
                notif_items.append({
                    "id": f"paid_order_{do['id']}",
                    "type": "paid_order",
                    "badge": "Lunas Otomatis" if do['payment_method'] == 'qris' else "Selesai",
                    "badge_class": "badge-success",
                    "icon": "⚡" if do['payment_method'] == 'qris' else "✅",
                    "title": f"Pembayaran {tag} Berhasil ({c_user})",
                    "desc": f"{p_name} senilai {price_str}{method_txt} telah sukses terverifikasi.",
                    "time": format_notif_time_indonesia(item_created),
                    "created_at": item_created,
                    "action_section": "orders",
                    "action_label": "Lihat Order",
                })
        except Exception as de_err:
            logger.warning(f"Error gathering delivered orders for notification feed: {de_err}")

        # A. Failed / Cancelled Orders (Gagal Bayar / Batal)
        try:
            cursor_failed = await self.db.db.execute("""
                SELECT o.id, o.customer_id, o.customer_username, o.product_id, o.supplier_id, o.our_price, o.status, o.payment_method, o.created_at,
                       p.name as product_name
                FROM orders o
                LEFT JOIN products p ON o.product_id = p.id
                WHERE o.status IN ('failed', 'cancelled')
                ORDER BY o.created_at DESC LIMIT 4
            """)
            failed_orders = await cursor_failed.fetchall()
            for fo in failed_orders:
                c_user = f"@{fo['customer_username']}" if fo['customer_username'] else f"ID {fo['customer_id']}"
                if str(fo['supplier_id'] or '').lower() == 'topup' or int(fo['product_id'] or 0) == 0:
                    p_name = "Top-Up Saldo Dompet"
                else:
                    p_name = fo['product_name'] or f"Produk #{fo['product_id']}"
                method_txt = f" ({fo['payment_method'].upper()})" if fo['payment_method'] else ""
                item_created = str(fo['created_at'] or '')
                notif_items.append({
                    "id": f"failed_order_{fo['id']}",
                    "type": "failed_order",
                    "badge": "Gagal Bayar" if fo['status'] == 'failed' else "Dibatalkan",
                    "badge_class": "badge-danger",
                    "icon": "❌",
                    "title": f"Pesanan #{fo['id']} Gagal Bayar ({c_user})",
                    "desc": f"Pelanggan gagal menyelesaikan checkout {p_name}{method_txt}.",
                    "time": format_notif_time_indonesia(item_created),
                    "created_at": item_created,
                    "action_section": "orders",
                    "action_label": "Cek Order",
                })
        except Exception as fe_err:
            logger.warning(f"Error gathering failed orders: {fe_err}")

        # B. Pending & Awaiting Verification Orders
        try:
            cursor_pending = await self.db.db.execute("""
                SELECT o.id, o.customer_id, o.customer_username, o.product_id, o.supplier_id, o.our_price, o.status, o.payment_method, o.created_at,
                       p.name as product_name
                FROM orders o
                LEFT JOIN products p ON o.product_id = p.id
                WHERE o.status IN ('awaiting_verification', 'pending')
                ORDER BY o.created_at DESC LIMIT 4
            """)
            pending_orders = await cursor_pending.fetchall()
            for po in pending_orders:
                c_user = f"@{po['customer_username']}" if po['customer_username'] else f"ID {po['customer_id']}"
                if str(po['supplier_id'] or '').lower() == 'topup' or int(po['product_id'] or 0) == 0:
                    p_name = "Top-Up Saldo Dompet"
                else:
                    p_name = po['product_name'] or f"Produk #{po['product_id']}"
                is_awaiting = po['status'] == 'awaiting_verification'
                price_idr_str = f"Rp {int(math.ceil(float(po['our_price'] or 0) * rate)):,}"
                item_created = str(po['created_at'] or '')
                notif_items.append({
                    "id": f"pending_order_{po['id']}",
                    "type": "pending_order",
                    "badge": "Perlu Konfirmasi" if is_awaiting else "Menunggu Bayar",
                    "badge_class": "badge-warning" if is_awaiting else "badge-pending",
                    "icon": "⏳",
                    "title": f"Pesanan Masuk #{po['id']} ({c_user})",
                    "desc": f"Checkout {p_name} ({price_idr_str}) siap diproses.",
                    "time": format_notif_time_indonesia(item_created),
                    "created_at": item_created,
                    "action_section": "orders",
                    "action_label": "Proses Pesanan",
                })
        except Exception as pe_err:
            logger.warning(f"Error gathering pending orders: {pe_err}")

        # C. Trending Scrolled / Browsed Products
        if top_scrolled_products:
            for top_item in top_scrolled_products[:2]:
                views_cnt = top_item.get("views", 0)
                if views_cnt >= 2:
                    notif_items.append({
                        "id": f"trend_prod_{top_item.get('id', 0)}",
                        "type": "trend_product",
                        "badge": "Interaksi Tinggi",
                        "badge_class": "badge-info",
                        "icon": "🔥",
                        "title": f"Banyak Digulir: {top_item.get('name')}",
                        "desc": f"Produk ini dilihat & digulir {views_cnt} kali oleh calon pembeli di etalase bot!",
                        "time": "Pekan Ini",
                        "created_at": "",
                        "action_section": "interactions",
                        "action_label": "Radar Interaksi",
                    })

        # D. Smart Multi-Supplier Failover Event
        if RECENT_FAILOVERS:
            for fo_item in RECENT_FAILOVERS[:2]:
                notif_items.append({
                    "id": f"failover_{fo_item.get('cluster', 'evt')}",
                    "type": "failover",
                    "badge": "Auto-Failover Stok",
                    "badge_class": "badge-success",
                    "icon": "🔄",
                    "title": f"Subsidi Stok: {fo_item.get('product_name', 'Produk')}",
                    "desc": fo_item.get('reason', 'Stok dialihkan ke supplier cadangan agar toko tidak kosong'),
                    "time": fo_item.get('time', 'Terkini'),
                    "created_at": "",
                    "action_section": "smart-router",
                    "action_label": "Cek Router",
                })

        # E. Low Balance Alert on Suppliers
        now_ts = now_wib.strftime("%Y-%m-%d %H:%M:%S")
        if blaze_val < 3.0:
            notif_items.append({
                "id": "blaze_bal_low",
                "type": "low_balance",
                "badge": "Saldo Menipis",
                "badge_class": "badge-danger",
                "icon": "⚠️",
                "title": "Saldo Blaze OTT Shop Menipis",
                "desc": f"Sisa saldo ${blaze_val:.2f}. Segera deposit agar pesanan otomatis terproses.",
                "time": "Live",
                "created_at": now_ts,
                "action_section": "suppliers",
                "action_label": "Atur Saldo",
            })
        if prime_val < 5.0:
            notif_items.append({
                "id": "prime_bal_low",
                "type": "low_balance",
                "badge": "Saldo Menipis",
                "badge_class": "badge-danger",
                "icon": "⚠️",
                "title": "Saldo Prime Digital AI Menipis",
                "desc": f"Sisa saldo ${prime_val:.2f}. Di bawah ambang batas minimal.",
                "time": "Live",
                "created_at": now_ts,
                "action_section": "suppliers",
                "action_label": "Atur Saldo",
            })
        if dc_val < 3.0:
            notif_items.append({
                "id": "dc_bal_low",
                "type": "low_balance",
                "badge": "Saldo Menipis",
                "badge_class": "badge-danger",
                "icon": "⚠️",
                "title": "Saldo DigitalCore Menipis",
                "desc": f"Sisa saldo ${dc_val:.2f}.",
                "time": "Live",
                "created_at": now_ts,
                "action_section": "suppliers",
                "action_label": "Atur Saldo",
            })
        if nexvora_val < 3.0:
            notif_items.append({
                "id": "nexvora_bal_low",
                "type": "low_balance",
                "badge": "Saldo Menipis",
                "badge_class": "badge-danger",
                "icon": "⚠️",
                "title": "Saldo Nexvora Shop Menipis",
                "desc": f"Sisa saldo ${nexvora_val:.2f}.",
                "time": "Live",
                "created_at": now_ts,
                "action_section": "suppliers",
                "action_label": "Atur Saldo",
            })
        if nanolaroma_val < 2.0:
            notif_items.append({
                "id": "nanolaroma_bal_low",
                "type": "low_balance",
                "badge": "Saldo Menipis",
                "badge_class": "badge-danger",
                "icon": "⚠️",
                "title": "Saldo Nanolaroma Store Menipis",
                "desc": f"Sisa saldo ${nanolaroma_val:.2f} (VND wallet < 50.000đ).",
                "time": "Live",
                "created_at": now_ts,
                "action_section": "suppliers",
                "action_label": "Atur Saldo",
            })

        # Calculate unread status per notification item
        unread_count = 0
        for item in notif_items:
            c_at = item.get("created_at", "")
            if not last_read_str or (c_at and c_at > last_read_str):
                item["is_unread"] = True
                unread_count += 1
            else:
                item["is_unread"] = False

        clusters = await get_clustered_products(self.db)
        multi_sup_clusters = [c for c in clusters if c["is_multi_supplier"]]

        return web.json_response({
            "success": True,
            "period": "7 Hari Terakhir (Minggu Ini)",
            "revenue": {
                "usd": round(rev_usd, 2),
                "idr": rev_idr,
                "idr_formatted": format_idr(rev_idr),
                "profit_usd": round(profit_usd, 2),
                "profit_idr": profit_idr,
                "profit_idr_formatted": format_idr(profit_idr),
                "delivered_orders": orders_count,
                "growth_pct": rev_growth_pct,
            },
            "interactions": {
                "total_events": total_interactions,
                "unique_visitors": unique_users,
                "growth_pct": interaction_growth_pct,
            },
            "top_products": top_scrolled_products,
            "suppliers": {
                "digitalcore": {"balance": dc_val, "ok": dc_me.get("success", True)},
                "prime_digital": {"balance": prime_val, "ok": prime_bal.get("success", True)},
                "blaze_ott": {"balance": blaze_val, "ok": blaze_bal.get("success", True)},
                "nexvora": {"balance": nexvora_val, "ok": nexvora_bal.get("success", True)},
                "nanolaroma": {"balance": nanolaroma_val, "ok": nanolaroma_bal.get("success", False)},
            },
            "smart_router": {
                "overlapping_products": len(multi_sup_clusters),
                "recent_failovers": RECENT_FAILOVERS[:5],
            },
            "notifications": notif_items,
            "alerts_count": unread_count,
            "total_notifications": len(notif_items),
            "last_read_at": last_read_str,
        })

    async def api_notifications_mark_read(self, request):
        """Persistent mark all notifications as read in app settings."""
        now_str = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")
        await self.db.set_setting("notifications_last_read_at", now_str)
        return web.json_response({"success": True, "marked_at": now_str})

    async def start(self):
        """Start the dashboard web server."""
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, DASHBOARD_HOST, DASHBOARD_PORT)
        await site.start()
        logger.info(f"Dashboard running at http://{DASHBOARD_HOST}:{DASHBOARD_PORT}")
