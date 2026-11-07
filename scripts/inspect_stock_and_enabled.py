import sqlite3

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
c = conn.cursor()

print("ALL PRODUCTS WITH enabled = 0:")
c.execute("SELECT id, supplier_id, name, duration, stock, our_price, enabled, category FROM products WHERE enabled = 0")
for r in c.fetchall():
    print(f"  [ID {r[0]}] [{r[1]}] {r[2]} ({r[3]}) - Stock: {r[4]} - Price: ${r[5]} - Cat: {r[7]}")
