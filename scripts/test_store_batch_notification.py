import asyncio
import sys
import os

sys.path.insert(0, '/home/ubuntu/dropship-bot')
from core.database import Database
from core.stock_batcher import stock_batch_manager

async def main():
    db = Database('/home/ubuntu/dropship-bot/data/dropship.db')
    await db.connect()

    # Get a recent batch from database or mock one
    cursor = await db.db.execute("SELECT key, value FROM app_settings WHERE key LIKE 'stk_batch_%' ORDER BY key DESC LIMIT 1")
    row = await cursor.fetchone()
    if row:
        import json
        batch_data = json.loads(row[1])
        print(f"Testing store batch page formatting for batch: {batch_data.get('batch_id')}")
        text, kb = stock_batch_manager.format_store_page(batch_data, page=1, usd_rate=18082.0)
        print("\n--- FORMAT STORE PAGE PREVIEW: ---")
        print(text)
        print("\n--- INLINE BUTTONS: ---")
        for row in kb.inline_keyboard:
            print([btn.text for btn in row])
    else:
        print("No batches found to test.")

asyncio.run(main())
