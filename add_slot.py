import sqlite3

conn = sqlite3.connect("smartpark.db")
cursor = conn.cursor()

# Create table if not exists (optional safety)
cursor.execute("""
CREATE TABLE IF NOT EXISTS parking_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_name TEXT UNIQUE,
    slot_type TEXT,
    status TEXT
)
""")

# Safe insert function
def insert_slot(name, slot_type, status):
    cursor.execute("SELECT id FROM parking_slots WHERE slot_name = ?", (name,))
    exists = cursor.fetchone()

    if not exists:
        cursor.execute("""
            INSERT INTO parking_slots (slot_name, slot_type, status)
            VALUES (?, ?, ?)
        """, (name, slot_type, status))
    else:
        print(f"Skipped duplicate: {name}")

# Seed data
insert_slot('A1', 'Regular', 'Available')
insert_slot('A2', 'Regular', 'Available')
insert_slot('PWD', 'PWD', 'Available')

conn.commit()
conn.close()

print("Slots Added (Safe Mode)")