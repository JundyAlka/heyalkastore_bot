import asyncio
import sys
import os

sys.path.insert(0, '/home/ubuntu/dropship-bot')
from core.database import Database
from bots.common.formatters import format_product_detail
from bots.order_bot.keyboards import product_detail_keyboard

async def main():
    db = Database('/home/ubuntu/dropship-bot/data/dropship.db')
    await db.connect()

    products = await db.get_all_products(enabled_only=False)
    print(f"Testing format_product_detail for {len(products)} products...")

    errors = 0
    for p in products:
        try:
            txt = format_product_detail(p, lang="id", usd_rate=18082.0)
            kb = product_detail_keyboard(p, lang="id", usd_rate=18082.0, active_cat="all")
            # Check length limit for Telegram messages (4096 chars)
            if len(txt) > 4000:
                print(f"[LENGTH WARNING] Product #{p.id} ({p.name}) length = {len(txt)} chars (Telegram limit is 4096!)")
            # Check for unclosed tags or syntax issues
        except Exception as e:
            errors += 1
            print(f"[ERROR] Product #{p.id} ({p.name}): {type(e).__name__}: {e}")

    print(f"Finished test. Total errors: {errors}")

asyncio.run(main())
