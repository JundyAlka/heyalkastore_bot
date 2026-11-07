"""
Tripay Payment Gateway Integration Client
Handles Dynamic QRIS generation, transaction inquiry, and webhook signature verification.
Docs: https://tripay.co.id/developer
"""
import hmac
import hashlib
import json
import logging
import time
from typing import Optional, Dict, Any
import aiohttp

logger = logging.getLogger("dropship.tripay")


class TripayClient:
    def __init__(
        self,
        api_key: str = "",
        private_key: str = "",
        merchant_code: str = "",
        is_sandbox: bool = False,
    ):
        self.api_key = api_key.strip()
        self.private_key = private_key.strip()
        self.merchant_code = merchant_code.strip()
        self.is_sandbox = is_sandbox

    @property
    def base_url(self) -> str:
        if self.is_sandbox:
            return "https://tripay.co.id/api-sandbox"
        return "https://tripay.co.id/api"

    def is_configured(self) -> bool:
        """Check if all required credentials are set."""
        return bool(self.api_key and self.private_key and self.merchant_code)

    def generate_signature(self, merchant_ref: str, amount: int) -> str:
        """
        Generate HMAC-SHA256 signature for creating transaction:
        Signature = HMAC-SHA256(merchant_code + merchant_ref + amount, private_key)
        """
        payload = f"{self.merchant_code}{merchant_ref}{amount}"
        return hmac.new(
            self.private_key.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def verify_callback_signature(self, raw_body: bytes, received_signature: str) -> bool:
        """
        Verify incoming webhook signature:
        Signature = HMAC-SHA256(raw_body, private_key)
        """
        if not self.private_key or not received_signature:
            return False
        expected = hmac.new(
            self.private_key.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected.lower(), received_signature.strip().lower())

    async def create_qris_transaction(
        self,
        order_id: int,
        amount_idr: int,
        product_name: str,
        customer_name: str = "Pelanggan Heyalk",
        customer_username: str = "",
        expired_hours: int = 3,
    ) -> Optional[Dict[str, Any]]:
        """
        Create closed QRIS transaction on Tripay.
        Returns dict containing qr_url, qr_string, reference, checkout_url, expired_time.
        """
        if not self.is_configured():
            logger.warning("Tripay is not configured with api_key/private_key/merchant_code.")
            return None

        merchant_ref = f"HEYALK-{order_id}"
        signature = self.generate_signature(merchant_ref, amount_idr)
        expired_time = int(time.time()) + (expired_hours * 3600)

        clean_customer_name = customer_name.strip() or "Pelanggan Heyalk"
        user_identifier = customer_username.lstrip("@") if customer_username else str(order_id)
        customer_email = f"user_{user_identifier}@heyalkstore.com"

        payload = {
            "method": "QRIS",
            "merchant_ref": merchant_ref,
            "amount": amount_idr,
            "customer_name": clean_customer_name[:50],
            "customer_email": customer_email,
            "customer_phone": "081234567890",
            "order_items": [
                {
                    "sku": f"ORD-{order_id}",
                    "name": product_name[:50],
                    "price": amount_idr,
                    "quantity": 1,
                }
            ],
            "expired_time": expired_time,
            "signature": signature,
        }

        url = f"{self.base_url}/transaction/create"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "HeyAlkStore-TelegramBot/1.5",
        }

        try:
            timeout = aiohttp.ClientTimeout(total=10.0)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload, headers=headers) as resp:
                    res_json = await resp.json()
                    if resp.status in (200, 201) and res_json.get("success"):
                        data = res_json.get("data", {})
                        logger.info(
                            f"Tripay QRIS created for order #{order_id}: ref={data.get('reference')}, amount=Rp {amount_idr:,}"
                        )
                        return {
                            "reference": data.get("reference"),
                            "merchant_ref": merchant_ref,
                            "qr_url": data.get("qr_url"),
                            "qr_string": data.get("qr_string"),
                            "checkout_url": data.get("checkout_url"),
                            "amount": amount_idr,
                            "expired_time": data.get("expired_time"),
                            "status": data.get("status", "UNPAID"),
                        }
                    else:
                        logger.warning(
                            f"Tripay create transaction failed (status {resp.status}): {res_json.get('message', res_json)}"
                        )
                        return None
        except Exception as e:
            logger.error(f"Error calling Tripay create transaction: {e}", exc_info=True)
            return None

    async def get_transaction_detail(self, reference: str) -> Optional[Dict[str, Any]]:
        """Query status of a transaction by Tripay reference."""
        if not self.is_configured():
            return None

        url = f"{self.base_url}/transaction/detail?reference={reference}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "HeyAlkStore-TelegramBot/1.5",
        }

        try:
            timeout = aiohttp.ClientTimeout(total=8.0)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url, headers=headers) as resp:
                    res_json = await resp.json()
                    if resp.status == 200 and res_json.get("success"):
                        return res_json.get("data")
        except Exception as e:
            logger.debug(f"Error fetching Tripay detail for {reference}: {e}")
        return None
