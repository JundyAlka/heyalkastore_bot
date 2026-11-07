import sqlite3

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
c = conn.cursor()

c.execute("SELECT category, count(*), sum(stock > 0) FROM products GROUP BY category")
print("Categories in DB (Category | Total | In Stock):")
for r in c.fetchall():
    print(f"  {r[0]}: {r[1]} total, {r[2]} in stock")
