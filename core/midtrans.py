"""
Midtrans Payment Gateway Integration Client
Handles Dynamic QRIS generation, transaction inquiry, and webhook signature verification.
Docs: https://docs.midtrans.com/reference/core-api-overview
"""
import base64
import hashlib
import hmac
import json
import logging
from typing import Optional, Dict, Any
import aiohttp

logger = logging.getLogger("dropship.midtrans")


class MidtransClient:
    def __init__(
        self,
        server_key: str = "",
        client_key: str = "",
        merchant_id: str = "",
        is_sandbox: bool = True,
        notification_url: str = "https://heyalk-bot.101.32.245.240.nip.io/api/payment/midtrans/notification",
    ):
        self.server_key = server_key.strip()
        self.client_key = client_key.strip()
        self.merchant_id = merchant_id.strip()
        self.notification_url = notification_url.strip()

        # Intelligent environment detection:
        # Midtrans keys starting with 'Mid-server-' are LIVE PRODUCTION keys.
        # Midtrans keys starting with 'SB-Mid-server-' are SANDBOX keys.
        if self.server_key.startswith("Mid-server-"):
            self.is_sandbox = False
        elif self.server_key.startswith("SB-Mid-server-"):
            self.is_sandbox = True
        else:
            self.is_sandbox = is_sandbox

    @property
    def base_url(self) -> str:
        if self.is_sandbox:
            return "https://api.sandbox.midtrans.com/v2"
        return "https://api.midtrans.com/v2"

    def is_configured(self) -> bool:
        """Check if required Server Key is set."""
        return bool(self.server_key)

    def _get_headers(self) -> Dict[str, str]:
        """Generate HTTP Basic Auth header for Midtrans using server_key:."""
        auth_str = f"{self.server_key}:"
        encoded = base64.b64encode(auth_str.encode("utf-8")).decode("utf-8")
        headers = {
            "Authorization": f"Basic {encoded}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.notification_url:
            headers["X-Override-Notification"] = self.notification_url
        return headers

    def verify_notification_signature(
        self,
        order_id: str,
        status_code: str,
        gross_amount: str,
        received_signature: str,
    ) -> bool:
        """
        Verify incoming Midtrans webhook signature:
        Signature = SHA512(order_id + status_code + gross_amount + ServerKey)
        """
        if not self.server_key or not received_signature:
            return False

        # Midtrans requires exact concatenation
        raw_str = f"{order_id}{status_code}{gross_amount}{self.server_key}"
        expected = hashlib.sha512(raw_str.encode("utf-8")).hexdigest()
        return hmac.compare_digest(expected.lower(), received_signature.strip().lower())

    async def create_qris_transaction(
        self,
        order_id: int,
        amount_idr: int,
        product_name: str,
        customer_name: str = "Pelanggan Heyalk",
        customer_username: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Create dynamic QRIS transaction via Midtrans Core API (/v2/charge).
        Returns dict containing qr_url, qr_string, transaction_id, order_id, expiry_time.
        """
        if not self.is_configured():
            logger.warning("Midtrans is not configured with server_key.")
            return None

        merchant_ref = f"HEYALK-{order_id}"
        clean_name = (customer_name.strip() or "Pelanggan Heyalk")[:50]
        user_identifier = customer_username.lstrip("@") if customer_username else str(order_id)
        customer_email = f"user_{user_identifier}@heyalkstore.com"

        payload = {
            "payment_type": "qris",
            "transaction_details": {
                "order_id": merchant_ref,
                "gross_amount": int(amount_idr),
            },
            "qris": {
                "acquirer": "gopay",
            },
            "item_details": [
                {
                    "id": f"ORD-{order_id}",
                    "price": int(amount_idr),
                    "quantity": 1,
                    "name": (product_name or f"Order #{order_id}")[:50],
                }
            ],
            "customer_details": {
                "first_name": clean_name,
                "email": customer_email,
            },
        }

        url = f"{self.base_url}/charge"
        headers = self._get_headers()

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    resp_data = await resp.json()
                    status_code = str(resp_data.get("status_code", ""))

                    if resp.status not in (200, 201) or status_code not in ("200", "201"):
                        logger.error(f"Midtrans QRIS create failed: HTTP {resp.status}, response: {resp_data}")
                        return None

                    # Extract QR code image URL and raw QR string
                    actions = resp_data.get("actions", [])
                    qr_url = ""
                    for act in actions:
                        if act.get("name") == "generate-qr-code":
                            qr_url = act.get("url", "")
                            break

                    qr_string = resp_data.get("qr_string", "")
                    if not qr_url and qr_string:
                        # Fallback to public QR image generator
                        import urllib.parse
                        qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=450x450&data={urllib.parse.quote(qr_string)}"

                    return {
                        "reference": resp_data.get("transaction_id", ""),
                        "order_id": merchant_ref,
                        "qr_url": qr_url,
                        "qr_string": qr_string,
                        "amount": int(amount_idr),
                        "expiry_time": resp_data.get("expiry_time", ""),
                        "raw_response": resp_data,
                    }
        except Exception as e:
            logger.error(f"Midtrans request exception: {e}")
            return None

    async def get_transaction_status(self, order_id_or_ref: str) -> Optional[Dict[str, Any]]:
        """
        Check transaction status directly from Midtrans API (/v2/{order_id}/status).
        """
        if not self.is_configured():
            return None

        # Accept either pure order_id (int/str) or HEYALK-{order_id}
        order_key = str(order_id_or_ref)
        if order_key.isdigit():
            order_key = f"HEYALK-{order_key}"

        url = f"{self.base_url}/{order_key}/status"
        headers = self._get_headers()

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        logger.warning(f"Midtrans status check HTTP {resp.status} for {order_key}")
                        return None
                    return await resp.json()
        except Exception as e:
            logger.error(f"Midtrans get_transaction_status error: {e}")
            return None
