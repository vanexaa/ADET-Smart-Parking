import sqlite3
import re
import os
import secrets
import serial
import threading
import time
import csv
from io import StringIO

from datetime import datetime, timedelta
from flask import Flask, render_template, jsonify, request, redirect, url_for, session, Response
from werkzeug.security import check_password_hash, generate_password_hash
import smtplib
from email.mime.text import MIMEText


# Load local .env file manually
if os.path.exists('.env'):
    with open('.env') as f:
        for line in f:
            if '=' in line and not line.strip().startswith('#'):
                key, val = line.strip().split('=', 1)
                os.environ[key.strip()] = val.strip()

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "SmartPark_Development_Fallback_Key"
)

app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# Login Rate Limiting
login_attempts = {}
MAX_ATTEMPTS = 5
LOCKOUT_MINUTES = 5

# ---------------- SERIAL CONFIG ----------------
SERIAL_PORT = 'COM7'
BAUD_RATE = 9600

# ---------------- GLOBAL DATA ----------------
latest_parking_data = {}
reset_tokens = {}

def generate_next_slot(cursor, prefix):
    cursor.execute("""
        SELECT slot_name FROM parking_slots
        WHERE slot_name LIKE ?
        AND status != 'Deleted'
    """, (f"{prefix}-%",))

    rows = cursor.fetchall()

    numbers = []
    for r in rows:
        try:
            num = int(r[0].split('-')[1])
            numbers.append(num)
        except:
            pass

    next_num = 1 if not numbers else max(numbers) + 1

    return f"{prefix}-{str(next_num).zfill(2)}"
# ---------------- ARDUINO THREAD ----------------
def read_arduino():
    global latest_parking_data
    
    ser = None
    while True:
        try:
            if ser is None:
                ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0.1)
                time.sleep(2)
                print(f"Successfully connected to Arduino on {SERIAL_PORT}!")
                
            raw_line = ser.readline().decode('utf-8').strip()
            if not raw_line:
                time.sleep(0.1)
                continue

            slots = [s.strip() for s in raw_line.split(',')]

            conn = sqlite3.connect("smartpark.db")
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, slot_name, slot_type FROM parking_slots
                WHERE status != 'Deleted'
                ORDER BY id ASC
            """)

            db_slots = cursor.fetchall()

            for i, slot in enumerate(db_slots):
                slot_id, slot_name, slot_type = slot

                idx = -1
                normalized = slot_name.replace(" ", "").upper()
                if normalized in ["PWD-01", "PWD01", "PWD1"]:
                    idx = 0
                elif normalized in ["A-01", "A01", "A1"]:
                    idx = 1
                elif normalized in ["A-02", "A02", "A2"]:
                    idx = 2

                if idx != -1 and idx < len(slots):
                    state = "Available" if slots[idx] == "1" else "Occupied"
                else:
                    state = "Disconnected"

                cursor.execute("SELECT status FROM parking_slots WHERE id = ?", (slot_id,))
                row = cursor.fetchone()
                if row and row[0] != state:
                    cursor.execute("""
                        UPDATE parking_slots
                        SET status = ?
                        WHERE id = ?
                    """, (state, slot_id))
                    
                    cursor.execute("""
                        INSERT INTO history_logs (slot_name, slot_type, status)
                        VALUES (?, ?, ?)
                    """, (slot_name, slot_type, state))

            conn.commit()
            conn.close()

        except serial.SerialException as e:
            if ser:
                ser.close()
                ser = None
            time.sleep(2) # Wait before reconnecting
        except Exception as e:
            print("General Serial Error:", e)
            time.sleep(1)

# ---------------- LOGIN ROUTE ----------------
@app.route('/', methods=['GET', 'POST'])
def login():
    error_msg = None

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if username in login_attempts:
            attempts, lock_time = login_attempts[username]

            if attempts >= MAX_ATTEMPTS:
                if datetime.now() < lock_time:
                    return render_template(
                        'login.html',
                        error="Too many failed attempts. Try again later."
                    )
                else:
                    del login_attempts[username]

        if not username or not password:
            return render_template('login.html', error="Required fields missing.")

        conn = sqlite3.connect("smartpark.db")
        cursor = conn.cursor()

        cursor.execute(
            "SELECT password FROM users WHERE username = ?",
            (username,)
        )

        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user[0], password):

            login_attempts.pop(username, None)

            session.clear()
            session['logged_in'] = True
            session['username'] = username

            return redirect(url_for('dashboard'))

        else:
            if username not in login_attempts:
                login_attempts[username] = (1, datetime.now() + timedelta(minutes=LOCKOUT_MINUTES))
            else:
                attempts, _ = login_attempts[username]
                login_attempts[username] = (attempts + 1, datetime.now() + timedelta(minutes=LOCKOUT_MINUTES))

            return render_template('login.html', error="Invalid Username or Password!")

    return render_template('login.html', error=error_msg)


# ---------------- DASHBOARD ----------------
@app.route('/dashboard')
def dashboard():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template('index.html', active_page='dashboard')


@app.route('/history')
def history():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template('history.html', active_page='history')


@app.route('/maintenance')
def maintenance():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template('maintenance.html', active_page='maintenance')


@app.route('/settings')
def settings():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    # Fetch data from the database
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM parking_slots WHERE status != 'Deleted'")
    slots = cursor.fetchall()
    conn.close()

    # Pass the 'slots' list to your settings.html template
    return render_template('settings.html', active_page='settings', slots=slots)

@app.route('/get_slots')
def get_slots():
    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, slot_name, slot_type, status
        FROM parking_slots
        WHERE status != 'Deleted'
    """)

    rows = cursor.fetchall()
    conn.close()

    slots = []
    for row in rows:
        slots.append({
            "id": row[0],
            "name": row[1],
            "type": row[2],
            "status": row[3]
        })

    return jsonify(slots)

# ---------------- LIVE DATA API ----------------
@app.route('/get_data')
def get_data():
    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, slot_name, slot_type, status
        FROM parking_slots
        WHERE status != 'Deleted'
        ORDER BY id ASC
    """)

    rows = cursor.fetchall()
    conn.close()

    return jsonify([
    {
        "id": r[0],
        "name": r[1],
        "type": r[2],

        "status": (
            "Occupied" if r[3] in ["Occupied", "Filled"]
            else "Available" if r[3] in ["Available", "Vacant"]
            else "Disconnected" if not r[3] or r[3] == "Unknown"
            else r[3]
        )
    }
    for r in rows
])

# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ---------------- SETTINGS ACTIONS ----------------
@app.route('/settings/add_slot', methods=['POST'])
def add_slot():
    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    slot_type = request.form.get('slot_type')
    password = request.form.get('password')

    if not slot_type or not password:
        return jsonify({"error": "Missing fields"}), 400

    slot_type = slot_type.strip().upper()

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    # Verify password
    cursor.execute("SELECT password FROM users WHERE username = ?", (session.get('username'),))
    user_row = cursor.fetchone()
    if not user_row or not check_password_hash(user_row[0], password):
        conn.close()
        return jsonify({"error": "Incorrect password"}), 403

    # AUTO-GENERATE SLOT NAME
    prefix = "PWD" if slot_type == "PWD" else "A"
    slot_name = generate_next_slot(cursor, prefix)

    cursor.execute("""
        INSERT INTO parking_slots (slot_name, slot_type, status)
        VALUES (?, ?, ?)
    """, (slot_name, slot_type, "Available"))

    conn.commit()
    conn.close()

    return jsonify({
        "success": True,
        "slot_name": slot_name
    })

@app.route('/settings/edit_slot/<int:id>', methods=['POST'])
def edit_slot(id):
    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    slot_name = request.form.get('slot_name')
    slot_type = request.form.get('slot_type')
    status = request.form.get('status')

    if not slot_name or not slot_type or not status:
        return jsonify({"error": "Missing fields"}), 400

    # 1. CLEAN FIRST
    slot_name = slot_name.strip().upper()
    slot_type = slot_type.strip()
    status = status.strip()

# 2. VALIDATE AFTER CLEANING
    if not re.match(r"^[A-Z]+-\d{2}$", slot_name):
        return jsonify({"error": "Invalid slot format"}), 400

    print(f"DEBUG EDIT: {id}, {slot_name}, {status}, {slot_type}")

    if not slot_name or not status or not slot_type:
        return jsonify({"error": "Missing fields"}), 400

    password = request.form.get('password')
    if not password:
        return jsonify({"error": "Admin password is required to save changes"}), 400

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    # Verify password
    cursor.execute("SELECT password FROM users WHERE username = ?", (session.get('username'),))
    user_row = cursor.fetchone()
    if not user_row or not check_password_hash(user_row[0], password):
        conn.close()
        return jsonify({"error": "Incorrect password"}), 403

    # Check if another slot already uses this name
    cursor.execute("""
    SELECT id
    FROM parking_slots
    WHERE slot_name = ?
    AND id != ?
    AND status != 'Deleted'
    """, (slot_name, id))

    if cursor.fetchone():
        conn.close()
        return jsonify({"error": "Slot name already exists"}), 409

# Update slot
    cursor.execute("""
    UPDATE parking_slots
    SET slot_name = ?, slot_type = ?, status = ?
    WHERE id = ?
    """, (slot_name, slot_type, status, id))

    conn.commit()
    conn.close()

    return jsonify({"success": True})


@app.route('/get_stats')
def get_stats():
    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM parking_slots WHERE status != 'Deleted'")
    total = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM parking_slots WHERE status = 'Available' AND status != 'Deleted'")
    available = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM parking_slots WHERE status = 'Occupied' AND status != 'Deleted'")
    occupied = cursor.fetchone()[0]

    cursor.execute("""
    SELECT COUNT(*) FROM parking_slots
    WHERE slot_type = 'PWD' AND status != 'Deleted'
    """)
    pwd = cursor.fetchone()[0]

    conn.close()

    return jsonify({
        "available": available,
        "occupied": occupied,
        "pwd": pwd,
        "total": total
    })

@app.route('/settings/delete_slot/<int:id>', methods=['POST'])
def delete_slot(id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE parking_slots
        SET status = 'Deleted'
        WHERE id = ?
    """, (id,))

    conn.commit()
    conn.close()

    return jsonify({"success": True})
# ---------------- HISTORY API ----------------
@app.route('/api/history')
def get_history():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    date_filter = request.args.get('date', '').strip()
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    if date_filter:
        cursor.execute("SELECT slot_name, slot_type, status, timestamp FROM history_logs WHERE timestamp LIKE ? ORDER BY timestamp DESC", (f"{date_filter}%",))
    else:
        cursor.execute("SELECT slot_name, slot_type, status, timestamp FROM history_logs ORDER BY timestamp DESC LIMIT 100")
    rows = cursor.fetchall()
    conn.close()
    return jsonify([{"name": r[0], "type": r[1], "status": r[2], "time": r[3]} for r in rows])

@app.route('/export_history')
def export_history():
    if not session.get('logged_in'): return redirect(url_for('login'))
    date_filter = request.args.get('date', '').strip()
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    if date_filter:
        cursor.execute("SELECT slot_name, slot_type, status, timestamp FROM history_logs WHERE timestamp LIKE ? ORDER BY timestamp DESC", (f"{date_filter}%",))
        filename = f"parking_history_{date_filter}.csv"
    else:
        cursor.execute("SELECT slot_name, slot_type, status, timestamp FROM history_logs ORDER BY timestamp DESC")
        filename = "parking_history.csv"
    rows = cursor.fetchall()
    conn.close()

    def generate():
        data = StringIO()
        writer = csv.writer(data)
        writer.writerow(('Slot', 'Type', 'Status', 'Timestamp'))
        yield data.getvalue()
        data.seek(0)
        data.truncate(0)
        for row in rows:
            writer.writerow(row)
            yield data.getvalue()
            data.seek(0)
            data.truncate(0)

    response = Response(generate(), mimetype='text/csv')
    response.headers.set("Content-Disposition", "attachment", filename=filename)
    return response

# ---------------- MAINTENANCE API ----------------
@app.route('/api/tasks/get')
def get_tasks():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, description, assigned, priority, status, created_at FROM maintenance_tasks ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return jsonify([{"id":r[0],"title":r[1],"description":r[2],"assigned":r[3],"priority":r[4],"status":r[5],"created":r[6]} for r in rows])

@app.route('/api/tasks/add', methods=['POST'])
def add_task():
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.form
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO maintenance_tasks (title, description, assigned, priority, status) VALUES (?, ?, ?, ?, ?)",
                   (data.get('title'), data.get('description'), data.get('assigned'), data.get('priority'), data.get('status')))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/tasks/edit/<int:id>', methods=['POST'])
def edit_task(id):
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    data = request.form
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE maintenance_tasks SET title=?, description=?, assigned=?, priority=?, status=? WHERE id=?",
                   (data.get('title'), data.get('description'), data.get('assigned'), data.get('priority'), data.get('status'), id))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/tasks/delete/<int:id>', methods=['POST'])
def delete_task(id):
    if not session.get('logged_in'): return jsonify({"error": "Unauthorized"}), 401
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM maintenance_tasks WHERE id=?", (id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

# ---------------- PROFILE MANAGEMENT ----------------
@app.route('/profile')
def profile():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("SELECT email FROM users WHERE username = ?", (session.get('username'),))
    row = cursor.fetchone()
    email = row[0] if row else ""
    conn.close()
    return render_template('profile.html', active_page='profile', current_email=email)

@app.route('/profile/update', methods=['POST'])
def profile_update():
    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    action = request.form.get('action')
    if not action:
        return jsonify({"error": "Missing action"}), 400

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()

    if action == 'username':
        new_username = request.form.get('new_username', '').strip()
        password = request.form.get('password')

        if not new_username or not password:
            conn.close()
            return jsonify({"error": "New username and password are required"}), 400

        # Verify password
        cursor.execute("SELECT password FROM users WHERE username = ?", (session.get('username'),))
        user_row = cursor.fetchone()
        if not user_row or not check_password_hash(user_row[0], password):
            conn.close()
            return jsonify({"error": "Incorrect password"}), 403

        # Update username
        try:
            cursor.execute("UPDATE users SET username = ? WHERE username = ?", (new_username, session.get('username')))
            conn.commit()
            session['username'] = new_username
            conn.close()
            return jsonify({"success": True, "message": "Username updated successfully!"})
        except sqlite3.IntegrityError:
            conn.close()
            return jsonify({"error": "Username already exists"}), 409

    elif action == 'password':
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')

        if not current_password or not new_password or not confirm_password:
            conn.close()
            return jsonify({"error": "All fields are required"}), 400

        if new_password != confirm_password:
            conn.close()
            return jsonify({"error": "New passwords do not match"}), 400

        # Verify current password
        cursor.execute("SELECT password FROM users WHERE username = ?", (session.get('username'),))
        user_row = cursor.fetchone()
        if not user_row or not check_password_hash(user_row[0], current_password):
            conn.close()
            return jsonify({"error": "Incorrect current password"}), 403

        # Hash and update new password
        new_hash = generate_password_hash(new_password)
        cursor.execute("UPDATE users SET password = ? WHERE username = ?", (new_hash, session.get('username')))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Password updated successfully!"})

    elif action == 'email':
        new_email = request.form.get('new_email', '').strip()
        password = request.form.get('password')

        if not new_email or not password:
            conn.close()
            return jsonify({"error": "Email and password are required"}), 400

        # Verify password
        cursor.execute("SELECT password FROM users WHERE username = ?", (session.get('username'),))
        user_row = cursor.fetchone()
        if not user_row or not check_password_hash(user_row[0], password):
            conn.close()
            return jsonify({"error": "Incorrect password"}), 403

        # Update email
        cursor.execute("UPDATE users SET email = ? WHERE username = ?", (new_email, session.get('username')))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Email updated successfully!"})

    conn.close()
    return jsonify({"error": "Invalid action"}), 400

# ---------------- PASSWORD RESET SYSTEM ----------------
@app.route('/api/forgot_password', methods=['POST'])
def forgot_password_request():
    email = request.form.get('email', '').strip()
    if not email:
        return jsonify({"success": True, "message": "If the email is registered, a password reset link has been generated."})

    conn = sqlite3.connect("smartpark.db")
    cursor = conn.cursor()
    cursor.execute("SELECT username FROM users WHERE email = ?", (email,))
    user = cursor.fetchone()
    conn.close()

    # Generic response to protect against user enumeration
    resp = {"success": True, "message": "If the email is registered, a password reset link has been generated."}

    if user:
        username = user[0]
        # Generate token
        token = secrets.token_hex(16)
        expires = datetime.now() + timedelta(minutes=15)
        reset_tokens[token] = {
            "username": username,
            "expires": expires
        }

        reset_link = f"http://127.0.0.1:5000/reset_password?token={token}"

        # Check SMTP configuration
        smtp_server = os.environ.get('SMTP_SERVER')
        smtp_port = os.environ.get('SMTP_PORT', '587')
        smtp_user = os.environ.get('SMTP_USER')
        smtp_password = os.environ.get('SMTP_PASSWORD')

        email_sent = False
        if smtp_server and smtp_user and smtp_password:
            try:
                msg = MIMEText(f"Hello,\n\nA password reset request was made for your Smart Parking Admin account. Click the link below to reset your password:\n\n{reset_link}\n\nThis link will expire in 15 minutes.\n\nIf you did not request this, please ignore this email.")
                msg['Subject'] = 'Smart Parking - Password Reset'
                msg['From'] = smtp_user
                msg['To'] = email

                with smtplib.SMTP(smtp_server, int(smtp_port)) as server:
                    server.starttls()
                    server.login(smtp_user, smtp_password)
                    server.sendmail(smtp_user, [email], msg.as_string())
                
                print(f"[SECURITY LOGGER] - Real Email sent successfully to {email}")
                email_sent = True
            except Exception as mail_err:
                print(f"[SECURITY LOGGER] - Failed to send real email via SMTP: {mail_err}")

        # Fallback warning if email was not sent
        if not email_sent:
            print(f"[SECURITY LOGGER] - WARNING: Password reset link could not be sent to {email}. Verify your SMTP settings in the .env file.")

    return jsonify(resp)

@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    token = request.args.get('token') or request.form.get('token')
    if not token or token not in reset_tokens:
        return render_template('login.html', error="Invalid or expired reset token!")

    token_data = reset_tokens[token]
    if datetime.now() > token_data['expires']:
        del reset_tokens[token]
        return render_template('login.html', error="The password reset link has expired!")

    if request.method == 'POST':
        new_password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if not new_password or not confirm_password:
            return render_template('reset_password.html', token=token, error="All fields are required!")

        if new_password != confirm_password:
            return render_template('reset_password.html', token=token, error="Passwords do not match!")

        username = token_data['username']

        # Update password in DB
        new_hash = generate_password_hash(new_password)
        conn = sqlite3.connect("smartpark.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password = ? WHERE username = ?", (new_hash, username))
        conn.commit()
        conn.close()

        # Invalidate token
        del reset_tokens[token]

        return render_template('login.html', success="Password reset successfully! Please log in.")

    # GET request: render the reset template page
    return render_template('reset_password.html', token=token)

# ---------------- START APP ----------------
if __name__ == '__main__':
    threading.Thread(target=read_arduino, daemon=True).start()
    app.run(debug=False)