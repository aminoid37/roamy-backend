import sqlite3, json, os

db_path = os.path.join(os.path.dirname(__file__), 'roamy_vibes.db')
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('SELECT COUNT(*) FROM package')
count = cur.fetchone()[0]
cur.execute('SELECT id, title, status, category FROM package LIMIT 10')
rows = cur.fetchall()
print('Package count:', count)
print('Sample rows:', rows)
