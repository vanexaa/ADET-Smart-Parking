import sqlite3
from werkzeug.security import generate_password_hash

conn = sqlite3.connect("smartpark.db")
cursor = conn.cursor()

username = "admin"
password = "admin123"

hashed_password = generate_password_hash(password)

cursor.execute("""
INSERT INTO users (username, password)
VALUES (?, ?)
""", (username, hashed_password))

conn.commit()
conn.close()

print("Admin user added successfully")