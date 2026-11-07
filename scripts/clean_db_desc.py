import sqlite3
import os
import re

db_paths = ["dropship.db", os.path.join("data", "dropship.db")]

for db_path in db_paths:
    if not os.path.exists(db_path):
        continue
    print(f"\n--- Checking DB: {db_path} ---")
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='settings'")
    if c.fetchone():
        c.execute("SELECT key, value FROM settings WHERE key = 'default_product_description'")
        row = c.fetchone()
        if row:
            print(f"Setting default_product_description = '{row[1]}'")
            if row[1] in ("⚡", "⚡️") or len(re.sub(r"[^\w\d]", "", row[1] or "")) < 2:
                c.execute("DELETE FROM settings WHERE key = 'default_product_description'")
                print("Deleted dummy default_product_description setting.")
                conn.commit()

    c.execute("SELECT id, name, description, supplier_id, supplier_product_id, duration FROM products")
    products = c.fetchall()
    print(f"Total products: {len(products)}")
    
    fixed_count = 0
    for pid, name, desc, sup_id, sup_pid, duration in products:
        d = (desc or "").strip()
        # Check if description is dummy or only lightning or no alphanumeric text
        is_dummy = (d in ("⚡", "⚡️")) or (len(re.sub(r"[^\w\d]", "", d)) < 2)
        if is_dummy:
            # Generate clean fallback description
            new_desc = ""
            if sup_id == "digitalcore":
                from core.digitalcore_client import PRODUCT_METADATA
                meta = PRODUCT_METADATA.get(sup_pid)
                if meta and meta.get("terms"):
                    new_desc = "\n".join(meta["terms"])
                else:
                    new_desc = f"• Akses penuh layanan {name} ({duration or 'Resmi'})\n• Pengiriman otomatis instan via bot"
            elif sup_id == "prime_digital":
                new_desc = f"• Layanan resmi {name} ({duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"
            else:
                new_desc = f"• {name} ({duration or 'Resmi'})\n• Bergaransi sesuai ketentuan penggunaan"

            c.execute("UPDATE products SET description = ? WHERE id = ?", (new_desc, pid))
            print(f"Fixed [{pid}] {name} ({sup_id}): '{desc}' -> '{new_desc}'")
            fixed_count += 1

    conn.commit()
    conn.close()
    print(f"Fixed {fixed_count} products in {db_path}.")
