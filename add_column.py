import sqlite3

conn = sqlite3.connect("smartpark.db")
cursor = conn.cursor()

cursor.execute("""
ALTER TABLE parking_slots
ADD COLUMN is_active INTEGER DEFAULT 1
""")

conn.commit()
conn.close()

print("Column added successfully")