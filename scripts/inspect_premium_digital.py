import sqlite3

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
c = conn.cursor()

c.execute("SELECT id, name, duration, stock, supplier_price, our_price FROM products WHERE category = 'Premium Digital'")
print("All Premium Digital products:")
for r in c.fetchall():
    print(f"  [ID {r[0]}] {r[1]} ({r[2]}) - Stock: {r[3]} - Our: ${r[5]}")
