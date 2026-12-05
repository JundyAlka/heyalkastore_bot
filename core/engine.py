"""
Core Engine — Handles order processing, payment verification,
and coordinates between customer bot, userbot worker, and database.
"""
import asyncio
import re
import html
import logging
from datetime import datetime
from typing import Optional, Callable, Awaitable

from core.database import Database
from core.models import Order, OrderStatus, Product, Customer

logger = logging.getLogger("dropship.engine")


class OrderEngine:
    """Central order processing engine."""

    def __init__(self, db: Database):
        self.db = db
        # Callbacks for inter-component communication
        self._on_buy_from_supplier: Optional[Callable] = None
        self._on_order_delivered: Optional[Callable] = None
        self._on_order_notification: Optional[Callable] = None
        self._on_stock_alert: Optional[Callable] = None
        self._on_balance_alert: Optional[Callable] = None
        self._pending_deliveries: dict[str, int] = {}  # Maps supplier message context → order_id
        self.digitalcore_client = None
        self.prime_client = None
        self.blaze_client = None
        self.nexvora_client = None
        self.nanolaroma_client = None
        self._order_bot = None

    def set_order_bot(self, bot):
        """Register customer-facing order bot for dispatching deliveries."""
        self._order_bot = bot

    def set_digitalcore_client(self, client):
        """Register DigitalCore REST API client for direct automated fulfillment."""
        self.digitalcore_client = client

    def set_prime_client(self, client):
        """Register Prime Digital AI REST API client for direct automated fulfillment."""
        self.prime_client = client

    def set_blaze_client(self, client):
        """Register Blaze OTT Shop REST API client for direct automated fulfillment."""
        self.blaze_client = client

    def set_nexvora_client(self, client):
        """Register Nexvora Digital Shop REST API client for direct automated fulfillment."""
        self.nexvora_client = client

    def set_nanolaroma_client(self, client):
        """Register Nanolaroma Store REST API v1 client for direct automated fulfillment."""
        self.nanolaroma_client = client

    def set_buy_callback(self, callback: Callable[..., Awaitable]):
        """Set callback for buying from supplier (called by userbot)."""
        self._on_buy_from_supplier = callback


    def set_delivery_callback(self, callback: Callable[..., Awaitable]):
        """Set callback when order is delivered to customer."""
        self._on_order_delivered = callback

    def set_order_notification_callback(self, callback: Callable[..., Awaitable]):
        """Set callback to notify admin for manual/PO order dispatches."""
        self._on_order_notification = callback

    def set_stock_alert_callback(self, callback: Callable[..., Awaitable]):
        """Set callback for stock alerts."""
        self._on_stock_alert = callback

    def set_balance_alert_callback(self, callback: Callable[..., Awaitable]):
        """Set callback for balance alerts."""
        self._on_balance_alert = callback

    async def create_order(self, customer_id: int, customer_username: str,
                           product_id: int, quantity: int = 1,
                           payment_method: str = "manual") -> Optional[Order]:
        """Create a new order with quantity and initiate the purchase flow."""
        product = await self.db.get_product(product_id)
        if not product:
            logger.error(f"Product {product_id} not found")
            return None

        qty = max(1, quantity)
        if product.stock < qty:
            logger.warning(f"Product {product_id} out of stock or insufficient ({product.stock} < {qty})")
            return None

        # Ensure customer exists
        customer = await self.db.get_customer(customer_id)
        if not customer:
            await self.db.upsert_customer(Customer(
                id=customer_id,
                username=customer_username,
            ))

        from bots.common.formatters import calc_quantity_pricing
        pricing = calc_quantity_pricing(product, qty)

        # Create order
        order = Order(
            customer_id=customer_id,
            customer_username=customer_username,
            product_id=product.id,
            supplier_id=product.supplier_id,
            supplier_product_id=product.supplier_product_id,
            quantity=qty,
            our_price=pricing["total_our_price_usd"],
            supplier_price=pricing["total_supp_price_usd"],
            profit=pricing["profit_usd"],
            status=OrderStatus.PENDING,
            payment_method=payment_method,
        )
        order.id = await self.db.create_order(order)
        logger.info(f"Order #{order.id} (Qty ×{qty}) created for customer {customer_id}")
        return order

    async def check_supplier_balance(self, supplier_id: str, needed_amount: float) -> tuple[bool, float, str]:
        """
        Check real upstream supplier balance before attempting automated purchase.
        Returns (is_sufficient, current_balance, supplier_name).
        """
        if supplier_id in ("manual", "custom", "self"):
            return (True, 999999.0, "Stok Mandiri / Pre-Order (Heyalk Store)")

        if supplier_id == "digitalcore" and self.digitalcore_client:
            try:
                me = await self.digitalcore_client.get_me()
                if me.get("success"):
                    bal = float(me.get("balance", 0.0))
                    await self.db.update_supplier_balance("digitalcore", bal, "api_sync", 0, notes="Auto sync on balance check")
                    return (bal >= needed_amount, bal, "DigitalCore Store (@DCoreStoreBot)")
            except Exception as e:
                logger.error(f"Error checking DigitalCore balance: {e}")

        elif supplier_id == "prime_digital" and self.prime_client:
            try:
                res = await self.prime_client.get_balance()
                if res.get("success"):
                    bal = float(res.get("balance", 0.0))
                    await self.db.update_supplier_balance("prime_digital", bal, "api_sync", 0, notes="Auto sync on balance check")
                    return (bal >= needed_amount, bal, "Prime Digital AI (@PrimeDigitalAI)")
            except Exception as e:
                logger.error(f"Error checking Prime Digital balance: {e}")

        elif supplier_id == "blaze_ott" and self.blaze_client:
            try:
                res = await self.blaze_client.get_balance()
                if res.get("success"):
                    bal = float(res.get("balance", 0.0))
                    await self.db.update_supplier_balance("blaze_ott", bal, "api_sync", 0, notes="Auto sync on balance check")
                    return (bal >= needed_amount, bal, "Blaze OTT Shop (@blazeott_bot)")
            except Exception as e:
                logger.error(f"Error checking Blaze OTT balance: {e}")

        elif supplier_id == "nexvora" and self.nexvora_client:
            try:
                res = await self.nexvora_client.get_balance()
                if res.get("success"):
                    bal = float(res.get("balance", 0.0))
                    await self.db.update_supplier_balance("nexvora", bal, "api_sync", 0, notes="Auto sync on balance check")
                    return (bal >= needed_amount, bal, "Nexvora Digital Shop (@NexvoraShop_bot)")
            except Exception as e:
                logger.error(f"Error checking Nexvora balance: {e}")

        elif supplier_id == "nanolaroma" and self.nanolaroma_client:
            try:
                res = await self.nanolaroma_client.get_balance(db=self.db, force=True)
                if res.get("success"):
                    bal = float(res.get("balance", 0.0))
                    await self.db.update_supplier_balance("nanolaroma", bal, "api_sync", 0, notes="Auto sync on balance check")
                    return (bal >= needed_amount, bal, "Nanolaroma Store (@HoaStore_bot)")
            except Exception as e:
                logger.error(f"Error checking Nanolaroma balance: {e}")

        supplier = await self.db.get_supplier(supplier_id)
        if supplier:
            return (supplier.deposit_balance >= needed_amount, supplier.deposit_balance, supplier.name)
        return (False, 0.0, supplier_id)

    async def confirm_payment(self, order_id: int, proof: str = "") -> bool:
        """Confirm payment and trigger auto-buy from supplier (wrapper)."""
        res = await self.process_verified_order(order_id)
        return res.get("success", False)

    async def process_verified_order(self, order_id: int) -> dict:
        """
        Core order fulfillment engine:
        1. Pre-checks supplier balance/modal.
        2. If modal insufficient, HOLDS order in PENDING_SUPPLIER_BALANCE and notifies admin.
        3. Never dispatches fake mock credentials.
        4. If balance sufficient, buys from supplier and dispatches real credentials.
        """
        order = await self.db.get_order(order_id)
        if not order:
            return {"success": False, "reason": "order_not_found"}

        if order.status in (OrderStatus.DELIVERED, OrderStatus.REFUNDED, OrderStatus.CANCELLED):
            return {"success": False, "reason": "already_completed", "status": order.status.value}

        # ── 0. Handle Top-Up Orders ──────────────────────────────
        if order.supplier_id == "topup" or order.product_id == 0:
            new_bal = await self.db.add_customer_balance(order.customer_id, order.our_price)
            cur_n = order.notes or ""
            await self.db.update_order_status(order.id, OrderStatus.DELIVERED, notes=f"{cur_n}|topup_success:ok".strip("|"))
            logger.info(f"Top-up #{order.id} processed: added ${order.our_price:.2f} to customer {order.customer_id}. New balance: ${new_bal:.2f}")

            # Delete previous QRIS message in Telegram if exists
            if order.notes and "qris_msg_id:" in order.notes and self._order_bot:
                try:
                    m_q = re.search(r"qris_msg_id:(\d+)", order.notes)
                    if m_q:
                        await self._order_bot.delete_message(chat_id=order.customer_id, message_id=int(m_q.group(1)))
                except Exception as e:
                    logger.debug(f"Could not delete old QRIS photo message: {e}")

            # Notify customer via Order Bot
            if self._order_bot:
                try:
                    from core.currency import get_usd_to_idr_rate
                    usd_rate = await get_usd_to_idr_rate(self.db)
                    idr_val = int(round(order.our_price * usd_rate))
                    if order.notes:
                        m = re.search(r"topup_idr:(\d+)", order.notes)
                        if m:
                            idr_val = int(m.group(1))
                    idr_str = f"Rp {idr_val:,}".replace(",", ".")
                    import math
                    total_idr = int(math.ceil(new_bal * usd_rate / 1000.0) * 1000)
                    total_str = f"Rp {total_idr:,}".replace(",", ".")

                    cust_lang = await self.db.get_customer_language(order.customer_id)
                    if cust_lang == "id":
                        msg = (
                            f"🎉 <b>TOP-UP SALDO BERHASIL!</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━\n"
                            f"🧾 <b>ID Transaksi:</b> <code>#TOPUP-{order.id:06d}</code>\n"
                            f"➕ <b>Nominal Masuk:</b> <b>+{idr_str}</b>\n"
                            f"💰 <b>Total Saldo Anda Sekarang:</b> <b>{total_str}</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━\n\n"
                            f"⚡ <i>Saldo Anda sudah aktif dan dapat langsung digunakan untuk berbelanja produk di Heyalk Store tanpa perlu transfer manual lagi!</i>"
                        )
                        btn_shop, btn_bal = "🛍️ Buka Katalog Toko", "💳 Cek Dompet Saldo"
                    else:
                        msg = (
                            f"🎉 <b>BALANCE TOP-UP SUCCESSFUL!</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━\n"
                            f"🧾 <b>Transaction ID:</b> <code>#TOPUP-{order.id:06d}</code>\n"
                            f"➕ <b>Amount Added:</b> <b>+{idr_str}</b>\n"
                            f"💰 <b>Your Current Balance:</b> <b>{total_str}</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━\n\n"
                            f"⚡ <i>Your balance is now active and ready for instant 1-click checkout at Heyalk Store!</i>"
                        )
                        btn_shop, btn_bal = "🛍️ Browse Catalog", "💳 Check Wallet Balance"
                    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                    kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=btn_shop, callback_data="menu:browse")],
                        [InlineKeyboardButton(text=btn_bal, callback_data="menu:balance")],
                    ])
                    await self._order_bot.send_message(order.customer_id, msg, reply_markup=kb, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Could not send topup confirmation to customer {order.customer_id}: {e}")

            return {
                "success": True,
                "reason": "topup_completed",
                "new_balance": new_bal,
            }

        # ── 1. Check Supplier Real Modal / Balance ───────────────
        is_sufficient, current_bal, sup_name = await self.check_supplier_balance(
            order.supplier_id, order.supplier_price
        )

        if not is_sufficient:
            logger.warning(
                f"[Modal Hold] Insufficient balance for order #{order.id} on supplier '{order.supplier_id}': "
                f"need ${order.supplier_price:.2f}, current real balance is ${current_bal:.2f}. "
                f"Holding order in PENDING_SUPPLIER_BALANCE."
            )
            await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
            order.status = OrderStatus.PENDING_SUPPLIER_BALANCE

            # Reassure customer that their payment was received and order is queued for processing
            await self.notify_customer_order_queued(order)

            if self._on_balance_alert:
                supplier = await self.db.get_supplier(order.supplier_id)
                if not supplier:
                    supplier = Supplier(id=order.supplier_id, name=sup_name, deposit_balance=current_bal)
                await self._on_balance_alert(supplier, order)

            return {
                "success": False,
                "reason": "insufficient_balance",
                "current_balance": current_bal,
                "needed_balance": order.supplier_price,
                "supplier_name": sup_name,
            }

        # ── 2. Supplier Balance is Sufficient — Proceed ──────────
        try:
            await self.db.update_order_status(order.id, OrderStatus.PROCESSING)
            order.status = OrderStatus.PROCESSING

            # Decrement local stock for real product order
            if order.product_id > 0:
                p_item = await self.db.get_product(order.product_id)
                if p_item and p_item.stock > 0:
                    new_stk = max(0, p_item.stock - order.quantity)
                    await self.db.update_product_stock_by_id(p_item.id, new_stk)
                    logger.info(f"Product #{p_item.id} stock decremented: {p_item.stock} -> {new_stk} (Order #{order.id})")

            # ── 2x. Manual / Custom Stock / Pre-Order Supplier ─────
            if order.supplier_id in ("manual", "custom", "self"):
                logger.info(f"Handling manual/PO order #{order.id} for product {order.supplier_product_id}")
                p_item = await self.db.get_product(order.product_id)
                is_po_item = bool(
                    p_item and (
                        "po" in (p_item.name or "").lower().split()
                        or (p_item.description or "").strip().lower().startswith("po ")
                    )
                )
                delivery_note = ""
                if p_item and p_item.terms and isinstance(p_item.terms, list) and len(p_item.terms) > 0:
                    joined = "\n".join(p_item.terms).strip()
                    if joined.startswith("AUTO_DELIVER:"):
                        delivery_note = joined[len("AUTO_DELIVER:"):].strip()
                    elif not is_po_item and len(joined) > 3:
                        delivery_note = joined

                if delivery_note:
                    await self.handle_supplier_delivery(order.supplier_id, delivery_data=delivery_note, order_id=order.id)
                    return {"success": True, "reason": "delivered", "data": delivery_note}

                await self.db.update_order_status(
                    order.id,
                    OrderStatus.PROCESSING,
                    notes=f"Pre-Order / Manual dispatch pending for {order.supplier_product_id}",
                )
                order.status = OrderStatus.PROCESSING
                await self.notify_customer_order_queued(order, product=p_item, is_preorder=True)
                if self._on_order_notification:
                    p_name = p_item.display_name() if p_item else order.supplier_product_id
                    cust_disp = (
                        f"@{html.escape(order.customer_username)}"
                        if order.customer_username
                        else f"ID: <code>{order.customer_id}</code>"
                    )
                    try:
                        await self._on_order_notification(
                            order,
                            f"⏳ <b>PESANAN PRE-ORDER (PO) / MANUAL BARU #ORD-{order.id:06d}</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━\n"
                            f"📦 <b>Produk:</b> <b>{html.escape(p_name)}</b> (Qty: {order.quantity})\n"
                            f"👤 <b>Pembeli:</b> {cust_disp}\n"
                            f"💰 <b>Total Bayar:</b> <code>${order.our_price:.2f} USD</code>\n"
                            f"━━━━━━━━━━━━━━━━━━━━\n"
                            f"⚡ Pembayaran telah lunas. Klik <b>Kirim Akun ke Pembeli</b> begitu akun siap dikirim (estimasi PO 1–3 hari).",
                        )
                    except Exception as notif_err:
                        logger.warning(f"Failed sending manual PO alert to admin for order #{order.id}: {notif_err}")
                return {"success": True, "reason": "awaiting_manual_dispatch"}

            # ── 2a. DigitalCore REST API Supplier ────────────────
            if order.supplier_id == "digitalcore" and self.digitalcore_client:
                logger.info(f"Fulfilling order #{order.id} via DigitalCore API for {order.supplier_product_id}")
                res = await self.digitalcore_client.buy_product(order.supplier_product_id, count=order.quantity)
                if res.get("success"):
                    items = res.get("items", [])
                    delivery_key = "\n".join(items) if items else f"Order: {res.get('order_id')}\nView: {res.get('view_url')}"
                    await self.handle_supplier_delivery("digitalcore", delivery_data=delivery_key, order_id=order.id)
                    # Refresh balance after purchase
                    await self.check_supplier_balance("digitalcore", 0)
                    return {"success": True, "reason": "delivered", "data": delivery_key}
                else:
                    msg = res.get("msg", "DigitalCore API Error")
                    logger.error(f"DigitalCore buy failed for order #{order.id}: {msg}. Holding order.")
                    await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                    await self.notify_customer_order_queued(order)
                    return {"success": False, "reason": "supplier_api_error", "error": msg}

            # ── 2b. Prime Digital AI REST API Supplier ───────────
            if order.supplier_id == "prime_digital" and self.prime_client:
                logger.info(f"Fulfilling order #{order.id} via Prime Digital AI API for {order.supplier_product_id}")
                res = await self.prime_client.create_order(
                    product_id=order.supplier_product_id,
                    quantity=order.quantity,
                    customer_reference=f"order_{order.id}",
                )
                if res.get("success"):
                    order_data = res.get("data") or {}
                    if isinstance(order_data, list) and len(order_data) > 0:
                        order_data = order_data[0]
                    elif not isinstance(order_data, dict):
                        order_data = {}

                    p_order_id = (
                        order_data.get("id") or
                        order_data.get("orderId") or
                        order_data.get("order_id") or
                        res.get("order_id") or
                        res.get("id")
                    )

                    delivered_keys = (
                        order_data.get("deliveredKeys") or
                        order_data.get("delivered_keys") or
                        order_data.get("keys") or
                        order_data.get("items") or
                        []
                    )

                    # If keys or order ID missing from immediate POST response, fetch via GET /orders
                    if not delivered_keys or not p_order_id:
                        if not p_order_id:
                            latest = await self.prime_client.get_latest_order()
                            if latest and latest.get("id"):
                                p_order_id = latest.get("id")

                        if p_order_id:
                            await asyncio.sleep(0.5)
                            order_details = await self.prime_client.get_order(p_order_id)
                            if order_details:
                                detailed_keys = order_details.get("deliveredKeys") or order_details.get("keys") or []
                                if detailed_keys:
                                    delivered_keys = detailed_keys

                    # Deliver exact raw keys/credentials from supplier without adding extra warranty/status text
                    raw_keys = [str(k).strip() for k in (delivered_keys or []) if str(k).strip()]
                    if raw_keys:
                        delivery_key = "\n".join(raw_keys)
                    else:
                        delivery_key = f"Order ID: #{p_order_id or 'N/A'}\nStatus: {order_data.get('status', 'Completed')}"

                    await self.handle_supplier_delivery("prime_digital", delivery_data=delivery_key, order_id=order.id)
                    # Refresh balance after purchase
                    await self.check_supplier_balance("prime_digital", 0)
                    return {"success": True, "reason": "delivered", "data": delivery_key}
                else:
                    err_msg = res.get("error", {}).get("message", "Prime Digital API Error")
                    logger.error(f"Prime Digital buy failed for order #{order.id}: {err_msg}. Holding order.")
                    await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                    await self.notify_customer_order_queued(order)
                    return {"success": False, "reason": "supplier_api_error", "error": err_msg}

            # ── 2c. Blaze OTT Shop REST API Supplier ─────────────
            if order.supplier_id == "blaze_ott" and self.blaze_client:
                logger.info(f"Fulfilling order #{order.id} via Blaze OTT API for {order.supplier_product_id}")
                res = await self.blaze_client.create_order(
                    product_id=order.supplier_product_id,
                    quantity=order.quantity,
                    request_id=f"order_{order.id}",
                )
                if res.get("success"):
                    items = res.get("items", [])
                    raw_lines = []
                    for it in items:
                        if isinstance(it, dict):
                            raw_lines.append(it.get("content", str(it)))
                        else:
                            raw_lines.append(str(it))
                    
                    raw_clean = [line.strip() for line in raw_lines if line.strip()]
                    delivery_key = "\n".join(raw_clean) if raw_clean else f"Order ID: #{res.get('order_id', 'N/A')}\nStatus: Delivered"
                    await self.handle_supplier_delivery("blaze_ott", delivery_data=delivery_key, order_id=order.id)
                    await self.check_supplier_balance("blaze_ott", 0)
                    return {"success": True, "reason": "delivered", "data": delivery_key}
                else:
                    err_msg = res.get("error", "Blaze OTT API Error")
                    logger.error(f"Blaze OTT buy failed for order #{order.id}: {err_msg}. Holding order.")
                    await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                    await self.notify_customer_order_queued(order)
                    return {"success": False, "reason": "supplier_api_error", "error": err_msg}

            # ── 2d. Nexvora Digital Shop REST API Supplier ───────
            if order.supplier_id == "nexvora" and self.nexvora_client:
                logger.info(f"Fulfilling order #{order.id} via Nexvora API for {order.supplier_product_id}")
                res = await self.nexvora_client.create_order(
                    product_id=order.supplier_product_id,
                    quantity=order.quantity,
                )
                if res.get("success"):
                    delivered_keys = res.get("delivered_keys") or []
                    raw_keys = [str(k).strip() for k in delivered_keys if str(k).strip()]
                    delivery_key = "\n".join(raw_keys) if raw_keys else f"Order ID: #{res.get('order_id', 'N/A')}\nStatus: Delivered"
                    await self.handle_supplier_delivery("nexvora", delivery_data=delivery_key, order_id=order.id)
                    await self.check_supplier_balance("nexvora", 0)
                    return {"success": True, "reason": "delivered", "data": delivery_key}
                else:
                    err_msg = res.get("error", "Nexvora API Error")
                    logger.error(f"Nexvora buy failed for order #{order.id}: {err_msg}. Holding order.")
                    await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                    await self.notify_customer_order_queued(order)
                    return {"success": False, "reason": "supplier_api_error", "error": err_msg}

            # ── 2e. Nanolaroma Store REST API v1 Supplier ────────
            if order.supplier_id == "nanolaroma" and self.nanolaroma_client:
                logger.info(f"Fulfilling order #{order.id} via Nanolaroma API for {order.supplier_product_id}")
                ref_id = f"heyalk_ord_{order.id}"
                res = await self.nanolaroma_client.create_order(
                    product_id=order.supplier_product_id,
                    quantity=order.quantity,
                    ref_id=ref_id,
                    webhook_url="https://heyalk-bot.101.32.245.240.nip.io/api/webhook/nanolaroma",
                )
                if res.get("success"):
                    order_status = str(res.get("order_status", "COMPLETED")).upper()
                    raw_keys = [str(k).strip() for k in (res.get("raw_accounts") or []) if str(k).strip()]
                    if order_status == "COMPLETED" and raw_keys:
                        delivery_key = "\n".join(raw_keys)
                        await self.handle_supplier_delivery("nanolaroma", delivery_data=delivery_key, order_id=order.id)
                        await self.check_supplier_balance("nanolaroma", 0)
                        return {"success": True, "reason": "delivered", "data": delivery_key}
                    elif order_status == "PROCESSING":
                        ext_code = res.get("order_code") or res.get("order_id") or ""
                        cur_n = order.notes or ""
                        new_n = f"{cur_n}|nano_code:{ext_code}".strip("|") if ext_code else cur_n
                        await self.db.update_order_status(order.id, OrderStatus.PROCESSING, notes=new_n)
                        await self.notify_customer_order_queued(order)
                        await self.check_supplier_balance("nanolaroma", 0)
                        return {"success": True, "reason": "processing_queued", "order_code": ext_code}
                    else:
                        delivery_key = res.get("raw_text") or f"Order Code: {res.get('order_code', 'N/A')}\nStatus: {order_status}"
                        await self.handle_supplier_delivery("nanolaroma", delivery_data=delivery_key, order_id=order.id)
                        await self.check_supplier_balance("nanolaroma", 0)
                        return {"success": True, "reason": "delivered", "data": delivery_key}
                else:
                    err_msg = res.get("error", "Nanolaroma API Error")
                    logger.error(f"Nanolaroma buy failed for order #{order.id}: {err_msg}. Holding order.")
                    await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                    await self.notify_customer_order_queued(order)
                    return {"success": False, "reason": "supplier_api_error", "error": err_msg}

            # ── 2e. Telethon Userbot Worker Supplier ─────────────
            if self._on_buy_from_supplier:
                key = f"{order.supplier_id}:{order.supplier_product_id}:{order.id}"
                self._pending_deliveries[key] = order.id

                success = await self._on_buy_from_supplier(
                    supplier_id=order.supplier_id,
                    product_id=order.supplier_product_id,
                    buy_button_text=None,
                    order_id=order.id,
                )

                if success:
                    supplier = await self.db.get_supplier(order.supplier_id)
                    if supplier:
                        new_balance = max(0.0, supplier.deposit_balance - order.supplier_price)
                        await self.db.update_supplier_balance(
                            order.supplier_id, new_balance,
                            "purchase", order.supplier_price,
                            order.id, f"Auto-buy for order #{order.id}"
                        )
                        await self.db.increment_supplier_orders(
                            order.supplier_id, order.supplier_price
                        )
                    return {"success": True, "reason": "dispatched_to_userbot"}
                else:
                    logger.error(f"Userbot purchase failed for order #{order.id}")
                    await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                    await self.notify_customer_order_queued(order)
                    return {"success": False, "reason": "userbot_failed"}
            else:
                logger.error("No fulfillment provider registered for supplier")
                await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
                await self.notify_customer_order_queued(order)
                return {"success": False, "reason": "no_provider"}

        except Exception as e:
            logger.error(f"Unexpected error processing order #{order.id}: {e}")
            await self.db.update_order_status(order.id, OrderStatus.PENDING_SUPPLIER_BALANCE)
            await self.notify_customer_order_queued(order)
            return {"success": False, "reason": "exception", "error": str(e)}

    async def notify_customer_order_queued(
        self,
        order: Order,
        product: Optional[Product] = None,
        is_preorder: bool = False,
    ):
        """
        Notify customer that payment has been successfully received, and the order is in queue
        (or awaiting Pre-Order manual fulfillment by Admin in 1-3 days).
        """
        if not self._order_bot:
            return

        try:
            if not product:
                product = await self.db.get_product(order.product_id)
            prod_name = product.display_name() if product else f"Produk #{order.product_id}"

            from core.currency import get_usd_to_idr_rate
            import math
            usd_rate = await get_usd_to_idr_rate(self.db)
            amount_idr = int(math.ceil(order.our_price * usd_rate / 1000.0) * 1000) if order.our_price > 0 else 0
            amt_str = f"Rp {amount_idr:,}".replace(",", ".")

            settings = await self.db.get_payment_settings()
            admin_username = settings.get("admin_contact_username", "heyalkaaaa").lstrip("@")
            cust_lang = await self.db.get_customer_language(order.customer_id)

            if cust_lang == "id":
                if is_preorder:
                    title_banner = "⏳ <b>PEMBAYARAN DITERIMA — PRE-ORDER (PO 1–3 HARI)</b>"
                    box_body = (
                        f"<blockquote>⏳ <b>INFORMASI PRE-ORDER (PO):</b>\n"
                        f"Pembayaran Anda telah berhasil kami terima. Pesanan Pre-Order Anda saat ini sedang diproses secara manual oleh Admin.\n\n"
                        f"📦 <i>Estimasi pengiriman <b>1–3 hari kerja</b> (Format: Email—Pass—2FA). Data akun akan langsung dikirimkan otomatis ke chat Telegram ini segera setelah siap!</i></blockquote>\n\n"
                    )
                else:
                    title_banner = "⏳ <b>PEMBAYARAN DITERIMA — PESANAN DALAM ANTRIAN</b>"
                    box_body = (
                        f"<blockquote>📲 <b>INFORMASI PEMROSESAN AKUN / LISENSI:</b>\n"
                        f"Pembayaran Anda telah berhasil kami terima. Saat ini pesanan Anda telah <b>masuk ke dalam antrian sistem</b> dan sedang disiapkan oleh server kami.\n\n"
                        f"⏳ <i>Mohon menunggu sebentar (estimasi 5–15 menit). Data lisensi / akun resmi akan otomatis langsung dikirimkan ke chat Telegram ini segera setelah sistem selesai memproses antrian Anda!</i></blockquote>\n\n"
                    )
                msg = (
                    f"{title_banner}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"🧾 <b>ID Pesanan:</b> <code>#ORD-{order.id:06d}</code>\n"
                    f"📦 <b>Produk:</b> <b>{html.escape(prod_name)}</b>\n"
                    f"💰 <b>Total Pembayaran:</b> <b>{amt_str}</b> (<code>${order.our_price:.2f} USD</code>)\n"
                    f"⚡ <b>Status:</b> <b>✅ Pembayaran Berhasil &amp; Terverifikasi</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"{box_body}"
                    f"ℹ <i>Butuh bantuan atau info lebih lanjut? Silakan hubungi admin kami.</i>"
                )
                btn_admin, btn_home = "💬 Hubungi Admin", "🏠 Menu Utama"
            else:
                if is_preorder:
                    title_banner = "⏳ <b>PAYMENT RECEIVED — PRE-ORDER (PO 1–3 DAYS)</b>"
                    box_body = (
                        f"<blockquote>⏳ <b>PRE-ORDER (PO) INFORMATION:</b>\n"
                        f"Your payment has been received. Your Pre-Order is currently being processed manually by our Admin.\n\n"
                        f"📦 <i>Estimated delivery: <b>1–3 business days</b> (Format: Email—Pass—2FA). Account credentials will be sent automatically to this Telegram chat as soon as ready!</i></blockquote>\n\n"
                    )
                else:
                    title_banner = "⏳ <b>PAYMENT RECEIVED — ORDER IN QUEUE</b>"
                    box_body = (
                        f"<blockquote>📲 <b>ACCOUNT / LICENSE PROCESSING:</b>\n"
                        f"Your payment has been received. Your order is currently <b>queued in our system</b> and being prepared.\n\n"
                        f"⏳ <i>Please wait briefly (estimated 5–15 minutes). Your official license / account credentials will be sent directly to this chat once ready!</i></blockquote>\n\n"
                    )
                msg = (
                    f"{title_banner}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"🧾 <b>Order ID:</b> <code>#ORD-{order.id:06d}</code>\n"
                    f"📦 <b>Product:</b> <b>{html.escape(prod_name)}</b>\n"
                    f"💰 <b>Total Paid:</b> <b>{amt_str}</b> (<code>${order.our_price:.2f} USD</code>)\n"
                    f"⚡ <b>Status:</b> <b>✅ Payment Verified</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"{box_body}"
                    f"ℹ <i>Need assistance or updates? Feel free to contact our admin.</i>"
                )
                btn_admin, btn_home = "💬 Contact Admin", "🏠 Main Menu"

            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text=btn_admin, url=f"https://t.me/{admin_username}"),
                ],
                [
                    InlineKeyboardButton(text=btn_home, callback_data="menu:home"),
                ]
            ])

            await self._order_bot.send_message(
                order.customer_id,
                msg,
                reply_markup=kb,
                parse_mode="HTML"
            )
            logger.info(f"Order #{order.id} queue notification sent to customer {order.customer_id}")
        except Exception as e:
            logger.warning(f"Could not send queue notification to customer for order #{order.id}: {e}")

    async def handle_supplier_delivery(self, supplier_id: str,
                                        delivery_data: str,
                                        order_id: int = None) -> bool:
        """Handle delivery response from supplier bot (caught by userbot)."""
        if order_id:
            order = await self.db.get_order(order_id)
        else:
            # Try to find matching pending order
            pending = await self.db.get_orders_by_status(OrderStatus.PROCESSING)
            order = next(
                (o for o in pending if o.supplier_id == supplier_id),
                None
            )

        if not order:
            logger.warning(f"No matching order for delivery from {supplier_id}")
            return False

        # Update order as delivered
        await self.db.update_order_status(
            order.id, OrderStatus.DELIVERED, delivery_data
        )
        await self.db.increment_customer_stats(order.customer_id, order.our_price)

        logger.info(f"Order #{order.id} delivered to customer {order.customer_id}")

        # Notify customer via callback
        if self._on_order_delivered:
            await self._on_order_delivered(order, delivery_data)

        # Clean up pending
        for key in list(self._pending_deliveries.keys()):
            if self._pending_deliveries[key] == order.id:
                del self._pending_deliveries[key]
                break

        return True

    async def fulfill_order_manually(self, order_id: int, delivery_data: str,
                                     is_replacement: Optional[bool] = None,
                                     admin_note: str = "") -> dict:
        """Admin manually fulfills an order or delivers warranty replacement with custom credentials."""
        order = await self.db.get_order(order_id)
        if not order:
            return {"success": False, "reason": "order_not_found"}

        cred_text = (delivery_data or "").strip()
        if not cred_text:
            return {"success": False, "reason": "empty_credentials"}

        from core.order_files import deliver_manual_credentials
        ok, msg = await deliver_manual_credentials(
            db=self.db,
            order=order,
            new_delivery_data=cred_text,
            order_bot=self._order_bot,
            is_replacement=is_replacement,
            admin_note=admin_note
        )

        # Clean up pending deliveries if any
        for key in list(self._pending_deliveries.keys()):
            if self._pending_deliveries[key] == order.id:
                del self._pending_deliveries[key]
                break

        return {"success": ok, "reason": "delivered" if ok else "failed", "data": cred_text, "message": msg}

    def generate_sample_credentials(self, product: Product) -> str:
        """Generate sandbox test credentials ONLY when test_mode is enabled (never claims fake warranty)."""
        p_id = product.id if product else 99
        return f"TEST-SANDBOX-KEY-{p_id:04d}-2026"

    async def cancel_order(self, order_id: int, reason: str = "") -> bool:
        """Cancel an order (admin action)."""
        order = await self.db.get_order(order_id)
        if not order or order.is_complete:
            return False

        await self.db.update_order_status(order_id, OrderStatus.CANCELLED)
        logger.info(f"Order #{order_id} cancelled: {reason}")
        return True

    async def get_pending_orders_count(self) -> int:
        orders = await self.db.get_orders_by_status(OrderStatus.PROCESSING)
        return len(orders)
