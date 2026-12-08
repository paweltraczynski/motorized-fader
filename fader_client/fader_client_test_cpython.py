import serial
from fader_client_cpython import FaderClient
import time

uart = serial.Serial(
    '/dev/ttyAMA0',
    baudrate=115200,
    timeout=0.02,
    write_timeout=0.1,
)
fader = FaderClient(uart=uart, fader_steps=16)

try:
    # Test fader movement while block.
    while True:
        fader.moveTo(0)
        time.sleep(1)
        print(fader.read())

        for i in range(16):
            fader.levelUp()
            time.sleep(1)
            print(fader.read())

        time.sleep(1)

        for i in range(16):
            fader.levelDown()
            time.sleep(1)
            print(fader.read())

        time.sleep(1)

        fader.moveTo(90.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(10.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(70.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(50.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(0.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(10.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(20.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(30.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(40.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(50.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(60.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(70.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(80.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(90.0)
        time.sleep(1)
        print(fader.read())

        fader.moveTo(100.0)
        time.sleep(1)
        print(fader.read())

        time.sleep(1)

except KeyboardInterrupt:
    print("Stopping fader test...")
finally:
    fader.exit()
    print("Fader test stopped.")
