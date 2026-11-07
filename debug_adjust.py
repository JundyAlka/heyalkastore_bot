import sqlite3
import urllib.request
import json

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
cursor = conn.cursor()
cursor.execute("SELECT id, name, our_price, stock, supplier_id, supplier_product_id FROM products WHERE id IN (104, 72, 30347, 93, 90, 106, 15050, 89, 82)")
rows = cursor.fetchall()
for r in rows:
    print("Found in DB:", r)

print("\n--- Testing API Adjust directly ---")
for pid in [104, 72, 30347]:
    url = f"http://127.0.0.1:8080/api/product/{pid}/adjust"
    req = urllib.request.Request(
        url,
        data=json.dumps({"price_delta": 0.5}).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as resp:
            print(f"Product #{pid} -> Status: {resp.status}, Body: {resp.read().decode('utf-8')}")
    except Exception as e:
        print(f"Product #{pid} -> Error: {e}")

conn.close()
