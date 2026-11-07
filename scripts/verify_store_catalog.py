import asyncio
import sys
import os

sys.path.insert(0, '/home/ubuntu/dropship-bot')
from core.database import Database
from bots.common.formatters import format_product_button

async def main():
    db = Database('/home/ubuntu/dropship-bot/data/dropship.db')
    await db.connect()

    products = await db.get_all_products(enabled_only=True)
    print(f"Total enabled products returned for bot store: {len(products)}")

    per_page = 10
    total_pages = (len(products) + per_page - 1) // per_page
    print(f"Total pages: {total_pages}\n")

    print("=== PAGE 1 OF STORE (WHAT CUSTOMER SEES IMMEDIATELY): ===")
    for idx, p in enumerate(products[:10], start=1):
        btn_label = format_product_button(p, lang="id")
        print(f"  {idx:>2}. [ID {p.id:<4}] {btn_label}")

    print("\n=== PAGE 2 OF STORE: ===")
    for idx, p in enumerate(products[10:20], start=11):
        btn_label = format_product_button(p, lang="id")
        print(f"  {idx:>2}. [ID {p.id:<4}] {btn_label}")

    print("\n=== TESTING CATEGORY 'VPN': ===")
    vpn_products = await db.get_products_by_category("VPN")
    for p in vpn_products:
        print(f"  {p.emoji} {p.name} - Stock: {p.stock}")

    print("\n=== TESTING CATEGORY 'Streaming': ===")
    stream_products = await db.get_products_by_category("Streaming")
    for p in stream_products:
        print(f"  {p.emoji} {p.name} - Stock: {p.stock}")

asyncio.run(main())
