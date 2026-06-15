import sqlite3

def run_migration():
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    try:
        # Add email column to users table
        cursor.execute("ALTER TABLE users ADD COLUMN email TEXT")
        print("Column 'email' successfully added to 'users' table.")
    except sqlite3.OperationalError:
        print("Column 'email' already exists in 'users' table.")

    # Update default admin user email
    cursor.execute("""
        UPDATE users
        SET email = 'admin@company.com'
        WHERE username = 'admin' AND (email IS NULL OR email = '')
    """)
    conn.commit()
    print("Default admin user email set to 'admin@company.com'.")

    conn.close()
    print("Database migration completed.")

if __name__ == '__main__':
    run_migration()
