import aiohttp
import asyncio
import os
import sqlite3

async def run():
    env_file = '/home/ubuntu/dropship-bot/config/.env'
    dc_key = ''
    prime_key = ''
    with open(env_file) as f:
        for line in f:
            if line.startswith('DIGITALCORE_API_KEY='):
                dc_key = line.split('=', 1)[1].strip()
            elif line.startswith('PRIME_DIGITAL_API_KEY='):
                prime_key = line.split('=', 1)[1].strip()
    
    print("=== CHECKING DIGITALCORE LIVE API ===")
    async with aiohttp.ClientSession() as session:
        url = 'https://digitalcore.top/api/user/products'
        async with session.get(url, headers={'Api-Key': dc_key}) as resp:
            data = await resp.json()
            print(f"DC total items returned: {len(data)}")
            for item in data:
                print(f"  [DC] id: {item.get('id')} | name: {item.get('name')} | stock: {item.get('stock')} | price: {item.get('price')}")

    print("\n=== CHECKING PRIME DIGITAL LIVE API ===")
    async with aiohttp.ClientSession() as session:
        url = 'https://prime-digital-ai.com/api/v1/products'
        async with session.get(url, headers={'X-API-Key': prime_key}) as resp:
            data = await resp.json()
            items = data.get("data", [])
            print(f"Prime Digital total items returned: {len(items)}")
            in_stock_count = 0
            for item in items:
                slug = item.get("slug") or item.get("id")
                name = item.get("name")
                stock = item.get("stock", 0)
                in_stock = item.get("inStock", False)
                price = item.get("price", 0)
                if stock > 0 or in_stock:
                    in_stock_count += 1
                    print(f"  [PRIME IN STOCK] slug: {slug} | name: {name} | stock: {stock} | inStock: {in_stock} | price: {price}")
            print(f"Prime Digital total items in stock: {in_stock_count}")

asyncio.run(run())
