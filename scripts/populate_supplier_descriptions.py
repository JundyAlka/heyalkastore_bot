import asyncio
import os
import json
import sqlite3
import aiohttp

DB_PATH = "/home/ubuntu/dropship-bot/data/dropship.db"
ENV_PATH = "/home/ubuntu/dropship-bot/config/.env"

async def main():
    print(f"Connecting to DB: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # 1. Ensure supplier_description column exists
    c.execute("PRAGMA table_info(products)")
    columns = [row[1] for row in c.fetchall()]
    if "supplier_description" not in columns:
        print("Adding supplier_description column to products...")
        c.execute("ALTER TABLE products ADD COLUMN supplier_description TEXT DEFAULT ''")
        conn.commit()
    else:
        print("supplier_description column already exists.")

    # 2. Read Prime Digital API Key
    prime_key = ""
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH) as f:
            for line in f:
                if line.startswith("PRIME_DIGITAL_API_KEY="):
                    prime_key = line.split("=", 1)[1].strip()

    prime_updated = 0
    if prime_key:
        print("Fetching catalog from Prime Digital API...")
        headers = {"X-API-Key": prime_key}
        async with aiohttp.ClientSession() as session:
            async with session.get("https://prime-digital-ai.com/api/v1/products", headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    products = data.get("data", [])
                    print(f"Prime Digital returned {len(products)} products.")
                    for item in products:
                        slug = item.get("id")
                        raw_desc = (item.get("description") or "").strip()
                        name = item.get("name", "").strip()
                        if not raw_desc or raw_desc in ("⚡", "⚡️"):
                            raw_desc = f"• Layanan resmi {name}\n• Data kredensial / akses dikirim otomatis instan"

                        c.execute(
                            """UPDATE products 
                               SET supplier_description = ?, description = ? 
                               WHERE supplier_id = 'prime_digital' AND supplier_product_id = ?""",
                            (raw_desc, raw_desc, slug)
                        )
                        if c.rowcount > 0:
                            prime_updated += 1
                    conn.commit()
                    print(f"Updated {prime_updated} Prime Digital products with authentic supplier descriptions.")
                else:
                    print(f"Prime Digital API returned HTTP {resp.status}")

    # 3. For DigitalCore products, use authentic terms/specs
    from core.digitalcore_client import PRODUCT_METADATA, FALLBACK_PRODUCTS
    dc_updated = 0
    for slug, meta in PRODUCT_METADATA.items():
        terms = meta.get("terms", [])
        clean_terms = [t for t in terms if "garansi" not in t.lower() and "warranty" not in t.lower()]
        desc = "\n".join(clean_terms).strip() if clean_terms else f"• Layanan resmi {meta.get('name', slug)}\n• Data kredensial / akses dikirim otomatis instan"
        c.execute(
            """UPDATE products 
               SET supplier_description = ?, description = ? 
               WHERE supplier_id = 'digitalcore' AND supplier_product_id = ?""",
            (desc, desc, slug)
        )
        if c.rowcount > 0:
            dc_updated += 1
    
    for fb in FALLBACK_PRODUCTS:
        f_id = fb.get("id")
        desc = (fb.get("description") or "").strip()
        if desc and desc not in ("⚡", "⚡️"):
            c.execute(
                """UPDATE products 
                   SET supplier_description = ?, description = ? 
                   WHERE supplier_id = 'digitalcore' AND supplier_product_id = ?""",
                (desc, desc, f_id)
            )
            if c.rowcount > 0:
                dc_updated += 1

    conn.commit()
    print(f"Updated {dc_updated} DigitalCore products.")

    # 4. Check Spotify
    c.execute("SELECT id, name, description, supplier_description FROM products WHERE LOWER(name) LIKE '%spotify%'")
    for r in c.fetchall():
        print("=" * 60)
        print(f"SPOTIFY VERIFICATION (ID {r[0]}): {r[1]}")
        print("DESCRIPTION (CURRENT DISPLAY):")
        print(r[2])
        print("SUPPLIER_DESCRIPTION (BACKUP DEFAULT):")
        print(r[3])
        print("=" * 60)

    conn.close()
    print("Migration and supplier description population completed successfully!")

if __name__ == "__main__":
    asyncio.run(main())
