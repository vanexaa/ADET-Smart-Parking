import sqlite3
from werkzeug.security import check_password_hash
from flask import Flask, render_template, jsonify, request, redirect, url_for
import serial

app = Flask(__name__)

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

# --- 1. LOGIN ROUTE ---
@app.route('/', methods=['GET', 'POST'])
def login():
    error_msg = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        conn = sqlite3.connect("smartpark.db")
        cursor = conn.cursor()
        cursor.execute("SELECT password FROM users WHERE username = ?", (username,))
        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user[0], password):
            return redirect(url_for('dashboard'))
        else:
            error_msg = "Invalid Username or Password!"
            
    return render_template('login.html', error=error_msg)


@app.route('/dashboard')
def dashboard():
    return render_template('index.html', active_page='dashboard')

@app.route('/history')
def history():
    return render_template('history.html', active_page='history')

@app.route('/maintenance')
def maintenance():
    return render_template('maintenance.html', active_page='maintenance')

@app.route('/settings')
def settings():
    return render_template('settings.html', active_page='settings')


@app.route('/get_data')
def get_data():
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

if __name__ == '__main__':
    app.run(debug=True)