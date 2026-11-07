import sqlite3
import sys

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
c = conn.cursor()
c.execute("SELECT id, supplier_id, supplier_product_id, name, description, features FROM products WHERE LOWER(name) LIKE '%spotify%'")
rows = c.fetchall()
print(f"Total matching products: {len(rows)}")
for r in rows:
    print(f"ID: {r[0]} | SUP: {r[1]} | SLUG: {r[2]} | NAME: {r[3]}")
    print(f"FEATURES: {r[5]}")
    print(f"DESC:\n{r[4]}")
    print("=" * 50)
