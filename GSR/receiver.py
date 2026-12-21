import socket
from datetime import datetime

UDP_IP = "0.0.0.0"
UDP_PORT = 5000

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind((UDP_IP, UDP_PORT))

print(f"Listening on UDP port {UDP_PORT}...")

try:
    while True:
        data, addr = sock.recvfrom(1024)

        try:
            gsr_value = int(data.decode().strip())

            if not 0 <= gsr_value <= 4095:
                continue

            timestamp = datetime.now().strftime("%H:%M:%S")

            print(f"{timestamp} | GSR: {gsr_value}")

        except ValueError:
            continue

except KeyboardInterrupt:
    print("\nReceiver stopped.")

finally:
    sock.close()