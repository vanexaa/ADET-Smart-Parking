import sqlite3
import re
import os
from datetime import datetime, timedelta
from flask import Flask, render_template, jsonify, request, redirect, url_for, session
from werkzeug.security import check_password_hash
import serial

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "SmartPark_Development_Fallback_Key"
)

app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
# Login Rate Limiting Configuration
login_attempts = {}
MAX_ATTEMPTS = 5
LOCKOUT_MINUTES = 5

# --- CONFIGURATION ---
SERIAL_PORT = 'COM7' 
BAUD_RATE = 9600

try:
    ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0.1) # Lower timeout for responsiveness
    print(f"Connected to Arduino on {SERIAL_PORT}")
except Exception as e:
    print(f"Serial Connection Error: {e}")
    ser = None

# Global dictionary to keep track of the latest known parking state
latest_parking_data = {
    "slot1": "Available", 
    "slot2": "Filled", 
    "slot3": "Available", 
    "slot4_pwd": "Filled",
    "recommendation": "SLOT - 001"
}

# ---  LOGIN ROUTE ---
@app.route('/', methods=['GET', 'POST'])
def login():
    error_msg = None

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        # --- STEP 3: CHECK LOCKOUT BEFORE DB QUERY ---
        if username in login_attempts:
            attempts, lock_time = login_attempts[username]

            if attempts >= MAX_ATTEMPTS:
                if datetime.now() < lock_time:
                    error_msg = f"Too many failed attempts. Try again in {LOCKOUT_MINUTES} minutes."
                    return render_template('login.html', error=error_msg)
                else:
                    # Lockout window expired, reset attempts tracker
                    del login_attempts[username]

        # INPUT VALIDATION
        if not username or not password:
            error_msg = "Username and Password required."
            return render_template('login.html', error=error_msg)

        if len(username) > 20:
            error_msg = "Invalid Username or Password."
            return render_template('login.html', error=error_msg)

        if not re.match(r'^[A-Za-z0-9_]+$', username):
            error_msg = "Invalid Username or Password."
            return render_template('login.html', error=error_msg)

        if len(password) > 100:
            error_msg = "Invalid Username or Password."
            return render_template('login.html', error=error_msg)

        conn = sqlite3.connect("smartpark.db")
        cursor = conn.cursor()

        cursor.execute(
            "SELECT password FROM users WHERE username = ?",
            (username,)
        )

        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user[0], password):

            if username in login_attempts:
                del login_attempts[username]
            
            session.clear() 

            session['logged_in'] = True
            session['username'] = username
            return redirect(url_for('dashboard'))
        else:
            if username not in login_attempts:
                login_attempts[username] = (
                    1,
                    datetime.now() + timedelta(minutes=LOCKOUT_MINUTES)
                )
            else:
                attempts, lock_time = login_attempts[username]

                login_attempts[username] = (
                    attempts + 1,
                    datetime.now() + timedelta(minutes=LOCKOUT_MINUTES)
                )

            error_msg = "Invalid Username or Password!"

    return render_template('login.html', error=error_msg)


@app.route('/dashboard')
def dashboard():

    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template(
        'index.html',
        active_page='dashboard'
    )

@app.route('/history')
def history():

    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template(
        'history.html',
        active_page='history'
    )

@app.route('/maintenance')
def maintenance():

    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template(
        'maintenance.html',
        active_page='maintenance'
    )

@app.route('/settings')
def settings():

    if not session.get('logged_in'):
        return redirect(url_for('login'))

    return render_template(
        'settings.html',
        active_page='settings'
    )


@app.route('/get_data')
def get_data():

    if not session.get('logged_in'):
        return jsonify({"error": "Unauthorized"}), 401

    global latest_parking_data
    
    # Check if there is data to read; if so, update global state
    if ser and ser.in_waiting > 0:
        try:
            raw_line = ser.readline().decode('utf-8').strip()
            slots = raw_line.split(',')
            
            if len(slots) == 4:
                # Optimized recommendation logic
                if slots[0] == "1":
                    rec = "SLOT - 001"
                elif slots[1] == "1":
                    rec = "SLOT - 002"
                elif slots[2] == "1":
                    rec = "SLOT - 003"
                else:
                    rec = "FULL"

                # Update the global data with real-time stats
                latest_parking_data = {
                    "slot1": "Available" if slots[0] == "1" else "Filled",
                    "slot2": "Available" if slots[1] == "1" else "Filled",
                    "slot3": "Available" if slots[2] == "1" else "Filled",
                    "slot4_pwd": "Available" if slots[3] == "1" else "Filled",
                    "recommendation": rec
                }
        except Exception as e:
            print(f"Error reading serial: {e}")
            
    # Always return the latest successfully read data 
    return jsonify(latest_parking_data)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


if __name__ == '__main__':
    app.run(debug=True)