import sqlite3
import sys
import os

sys.path.insert(0, '/home/ubuntu/dropship-bot')
sys.path.insert(0, os.getcwd())

def main():
    db_path = '/home/ubuntu/dropship-bot/data/dropship.db'
    conn = sqlite3.connect(db_path)
    c = conn.cursor()

    # 1. Enable all real products
    c.execute("UPDATE products SET enabled = 1")
    conn.commit()
    print(f"Enabled all {c.rowcount} products in DB.")

    # 2. Update categories and emojis for Prime Digital products
    from core.prime_client import categorize_prime_product

    c.execute("SELECT id, name FROM products WHERE supplier_id = 'prime_digital'")
    prime_products = c.fetchall()
    updated = 0
    for pid, name in prime_products:
        emoji, category, duration = categorize_prime_product(name)
        c.execute("UPDATE products SET emoji = ?, category = ?, duration = ? WHERE id = ?", (emoji, category, duration, pid))
        updated += 1
    conn.commit()
    print(f"Updated categorization & emojis for {updated} Prime Digital products.")

    # 3. Check specific products
    print("\n--- Verification: ---")
    c.execute("SELECT id, supplier_id, name, stock, our_price, enabled, category, emoji FROM products WHERE stock > 0 ORDER BY stock DESC")
    rows = c.fetchall()
    print(f"Total products with stock > 0: {len(rows)}")
    for r in rows:
        print(f"  {r[7]} [ID {r[0]:<4}] [{r[1]:<12}] Stock: {r[3]:<4} | ${r[4]:<5.2f} | [{r[6]:<14}] {r[2]}")

    c.execute("SELECT count(*) FROM products WHERE enabled = 0")
    disabled_count = c.fetchone()[0]
    print(f"\nDisabled products count: {disabled_count}")

    conn.close()

if __name__ == '__main__':
    main()
