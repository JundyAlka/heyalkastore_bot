import asyncio
import os
import json
import aiohttp

async def main():
    env_file = '/home/ubuntu/dropship-bot/config/.env'
    api_key = ''
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                if line.startswith('PRIME_DIGITAL_API_KEY='):
                    api_key = line.split('=', 1)[1].strip()
    
    url = "https://prime-digital-ai.com/api/v1/products"
    headers = {"X-API-Key": api_key}
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers) as resp:
            data = await resp.json()
            products = data.get("data", [])
            print(f"Total products from GET /products: {len(products)}")
            for p in products:
                if "spotify" in p.get("name", "").lower():
                    print("Spotify item keys:", list(p.keys()))
                    print("Description in GET /products:", repr(p.get("description")))
                    break

asyncio.run(main())
