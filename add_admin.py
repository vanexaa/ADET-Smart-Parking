import sqlite3

# Establish connection to local database file
conn = sqlite3.connect('smartpark.db')
cursor = conn.cursor()

# Industry Best Practice: using only the pre-calculated cryptographic signature.
# The raw plain-text password is completely absent from the source code repository.
secure_hash_string = 'scrypt:32768:8:1$AjIHyLtMjhOpNN2R$636f637035c2b10f7c8e579c901dfcc563a48f80698650ff333302a00672d543a94a2083da9cb5f4d4b0969b0a412f73a856aa6658068aadd7dc213624ef7ad0'

try:
    # Safely execute the entry insertion using parameterized binding
    cursor.execute(
        "INSERT INTO users (username, password) VALUES (?, ?)",
        ('admin', secure_hash_string)
    )
    conn.commit()
    print("✅ Success: Default admin account initialized securely using a pre-computed hash.")
except sqlite3.IntegrityError:
    print("⚠️ Notice: The account 'admin' already exists in your database.")
finally:
    #  Always close the resource connection cleanly
    conn.close()