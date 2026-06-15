import serial
import time

try:
    ser = serial.Serial('COM7', 9600, timeout=2)
    print("Connected to COM7. Waiting for data...")
    for _ in range(10):
        line = ser.readline()
        if line:
            print("Received:", line.decode('utf-8').strip())
        else:
            print("No data...")
        time.sleep(1)
    ser.close()
except Exception as e:
    print("Error:", e)
