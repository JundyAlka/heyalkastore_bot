import sqlite3

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
c = conn.cursor()

c.execute("SELECT id, supplier_id, name, duration, stock, our_price, enabled, category FROM products ORDER BY supplier_id, name")
rows = c.fetchall()
print(f"Total products in DB: {len(rows)}")
for r in rows:
    status = "🟢 ON " if r[6] else "⚪ OFF"
    stock_str = f"Stock: {r[4]:<4}" if r[4] > 0 else "HABIS     "
    print(f"[{status}] [ID {r[0]:<4}] [{r[1]:<12}] {stock_str} | ${r[5]:<5.2f} | [{r[7]:<15}] {r[2]} ({r[3]})")
