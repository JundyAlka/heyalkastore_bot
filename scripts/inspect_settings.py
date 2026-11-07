import sqlite3

conn = sqlite3.connect('/home/ubuntu/dropship-bot/data/dropship.db')
c = conn.cursor()

c.execute("SELECT key, value FROM app_settings WHERE key LIKE '%channel%' OR key LIKE '%notify%' OR key LIKE '%store%' OR key LIKE '%payment%'")
for k, v in c.fetchall():
    print(f"{k} = {v}")
