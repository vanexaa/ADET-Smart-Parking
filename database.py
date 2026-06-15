import sqlite3

conn = sqlite3.connect("smartpark.db")
cursor = conn.cursor()

# USERS TABLE
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    password TEXT NOT NULL
)
""")

# PARKING SLOTS TABLE
cursor.execute("""
CREATE TABLE IF NOT EXISTS parking_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_name TEXT NOT NULL UNIQUE,
    slot_type TEXT NOT NULL,
    status TEXT NOT NULL
)
""")


# 🟢 OPTIONAL INDEXES (also here)
cursor.execute("""
CREATE INDEX IF NOT EXISTS idx_status
ON parking_slots(status)
""")

cursor.execute("""
CREATE INDEX IF NOT EXISTS idx_type
ON parking_slots(slot_type)
""")

# FINAL STEP
conn.commit()
conn.close()

print("Database created successfully")