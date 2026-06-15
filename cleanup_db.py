import sqlite3

conn = sqlite3.connect("smartpark.db")
cursor = conn.cursor()

# Get all slots
cursor.execute("SELECT id, slot_name, slot_type, status FROM parking_slots")
slots = cursor.fetchall()

print(f"Found {len(slots)} slots. Normalizing...")

for slot in slots:
    slot_id, name, type_, status = slot
    
    # Normalize type
    new_type = "PWD" if "PWD" in type_.upper() else "Regular"
    
    # Normalize name
    new_name = name
    if new_type == "Regular":
        # if it's like A1, make it A-01
        if name.startswith("A") and "-" not in name:
            num_part = name.replace("A", "").strip()
            if num_part.isdigit():
                new_name = f"A-{int(num_part):02d}"
    elif new_type == "PWD":
        if name == "PWD":
            new_name = "PWD-01"
        elif name.startswith("PWD") and "-" not in name:
            num_part = name.replace("PWD", "").strip()
            if num_part.isdigit():
                new_name = f"PWD-{int(num_part):02d}"
                
    # Normalize status
    new_status = status
    if status.lower() == "vacant": new_status = "Available"
    elif status.lower() == "filled": new_status = "Occupied"
    elif status.lower() == "unknown": new_status = "Disconnected"
    
    if new_name != name or new_type != type_ or new_status != status:
        print(f"Updating ID {slot_id}: {name}|{type_}|{status} -> {new_name}|{new_type}|{new_status}")
        try:
            cursor.execute("""
                UPDATE parking_slots
                SET slot_name = ?, slot_type = ?, status = ?
                WHERE id = ?
            """, (new_name, new_type, new_status, slot_id))
        except sqlite3.IntegrityError:
            print(f"Integrity error for {new_name}, skipping.")

conn.commit()
conn.close()
print("Cleanup complete.")
