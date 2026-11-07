import sqlite3

conn = sqlite3.connect("data/dropship.db")
c = conn.cursor()

print("=== APP SETTINGS ===")
c.execute("SELECT key, value FROM app_settings")
for k, v in c.fetchall():
    print(f"{k} = {v}")

print("\n=== RECENT PRODUCTS (FIRST 15) ===")
c.execute("SELECT id, name, stock, our_price, enabled, category, supplier_id FROM products ORDER BY stock DESC LIMIT 15")
for r in c.fetchall():
    print(r)

print("\n=== OUT OF STOCK OR DISABLED PRODUCTS ===")
c.execute("SELECT id, name, stock, our_price, enabled, category, supplier_id FROM products WHERE stock <= 0 OR enabled = 0 LIMIT 15")
for r in c.fetchall():
    print(r)

conn.close()
