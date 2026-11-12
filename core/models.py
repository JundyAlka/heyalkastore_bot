"""
Data models for the dropship bot system.
Uses dataclasses for clean, typed data structures.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class OrderStatus(str, Enum):
    PENDING = "pending"
    AWAITING_VERIFICATION = "awaiting_verification"  # Customer clicked paid, admin needs to verify
    PAID = "paid"                                   # Verified by admin
    PROCESSING = "processing"                       # Buying from supplier
    PENDING_SUPPLIER_BALANCE = "pending_supplier_balance" # Modal at supplier empty, order held
    DELIVERED = "delivered"                        # Delivered to customer
    FAILED = "failed"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"



class SupplierStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    ERROR = "error"
    LOW_BALANCE = "low_balance"


@dataclass
class Product:
    id: int = 0
    supplier_id: str = ""
    supplier_product_id: str = ""
    name: str = ""
    duration: str = ""
    emoji: str = ""
    category: str = ""
    supplier_price: float = 0.0
    our_price: float = 0.0
    stock: int = 0
    price_from: float = 0.0
    description: str = ""
    supplier_description: str = ""
    wholesale_tiers: list[dict] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    buy_button_text: str = ""
    buy_command: Optional[str] = None
    enabled: bool = True
    last_stock_update: Optional[datetime] = None
    is_custom_price: bool = False
    is_custom_name: bool = False
    auto_disabled_reason: str = ""

    @property
    def profit_margin(self) -> float:
        if self.supplier_price == 0:
            return 0
        return ((self.our_price - self.supplier_price) / self.supplier_price) * 100

    @property
    def profit_per_unit(self) -> float:
        return self.our_price - self.supplier_price

    def display_name(self) -> str:
        dur = f" • {self.duration}" if self.duration else ""
        return f"{self.emoji} {self.name}{dur}".strip()

    def display_price(self) -> str:
        return f"${self.our_price:.2f}"

    def display_stock(self) -> str:
        if self.stock <= 0:
            return "❌ 0"
        return f"📦 {self.stock}"


@dataclass
class Supplier:
    id: str = ""
    name: str = ""
    bot_username: str = ""
    chat_id: Optional[int] = None
    enabled: bool = True
    scan_interval: int = 300
    deposit_balance: float = 0.0
    min_balance_alert: float = 5.0
    currency: str = "USD"
    menu_command: str = "/start"
    balance_command: str = "/balance"
    status: SupplierStatus = SupplierStatus.ACTIVE
    last_scan: Optional[datetime] = None
    total_orders: int = 0
    total_spent: float = 0.0
    notes: str = ""
    products: list[Product] = field(default_factory=list)

    @property
    def needs_deposit(self) -> bool:
        return self.deposit_balance <= self.min_balance_alert

    def recommended_deposit(self) -> float:
        """Calculate recommended deposit based on product prices and order history."""
        if not self.products:
            return self.min_balance_alert * 2

        avg_price = sum(p.supplier_price for p in self.products if p.enabled) / max(
            len([p for p in self.products if p.enabled]), 1
        )
        # Recommend enough for at least 10 orders + 30% buffer
        base = avg_price * 10
        return round(base * 1.3, 2)


@dataclass
class Order:
    id: int = 0
    customer_id: int = 0
    customer_username: str = ""
    product_id: int = 0
    supplier_id: str = ""
    supplier_product_id: str = ""
    quantity: int = 1
    our_price: float = 0.0
    supplier_price: float = 0.0
    profit: float = 0.0
    status: OrderStatus = OrderStatus.PENDING
    delivery_data: str = ""          # The actual product data (account, key, etc)
    payment_method: str = ""
    payment_proof: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    notes: str = ""

    @property
    def is_complete(self) -> bool:
        return self.status in (OrderStatus.DELIVERED, OrderStatus.REFUNDED, OrderStatus.CANCELLED)


@dataclass
class Customer:
    id: int = 0                      # Telegram user ID
    username: str = ""
    first_name: str = ""
    total_orders: int = 0
    total_spent: float = 0.0
    joined_at: Optional[datetime] = None
    last_order: Optional[datetime] = None
    is_banned: bool = False
    lang: str = "en"
    balance: float = 0.0
    api_key: str = ""



@dataclass
class BalanceLog:
    id: int = 0
    supplier_id: str = ""
    action: str = ""                 # deposit, purchase, refund
    amount: float = 0.0
    balance_before: float = 0.0
    balance_after: float = 0.0
    related_order_id: Optional[int] = None
    timestamp: Optional[datetime] = None
    notes: str = ""


@dataclass
class StockSnapshot:
    id: int = 0
    supplier_id: str = ""
    supplier_product_id: str = ""
    stock_count: int = 0
    price: float = 0.0
    scanned_at: Optional[datetime] = None


@dataclass
class OrchestratorReport:
    """Analysis report generated by the orchestrator."""
    timestamp: datetime = field(default_factory=datetime.now)
    total_revenue: float = 0.0
    total_cost: float = 0.0
    total_profit: float = 0.0
    top_products: list[dict] = field(default_factory=list)
    low_stock_alerts: list[dict] = field(default_factory=list)
    low_balance_alerts: list[dict] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    demand_forecast: dict = field(default_factory=dict)
