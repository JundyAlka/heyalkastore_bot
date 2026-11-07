import sqlite3

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
conn.row_factory = sqlite3.Row
c = conn.cursor()

c.execute("SELECT id, supplier_id, supplier_product_id, name, stock, our_price, supplier_price, enabled, last_stock_update FROM products WHERE enabled = 0")
for r in c.fetchall():
    print(dict(r))
