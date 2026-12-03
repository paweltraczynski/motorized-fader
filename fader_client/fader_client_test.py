from fader_client_micropython import FaderClient
import time

fader = FaderClient(fader_steps = 16)

try:
    # Test fader movement while block.
    while True:
        fader.moveTo(75.0)
        time.sleep(1.0)
        print(fader.read())

        fader.moveTo(45.0)
        time.sleep(1.0)
        print(fader.read())

        fader.moveTo(10.0)
        time.sleep(1.0)
        print(fader.read())

        fader.moveTo(20.0)
        time.sleep(0.25)
        print(fader.read())

        fader.moveTo(30.0)
        time.sleep(0.25)
        print(fader.read())

        fader.moveTo(40.0)
        time.sleep(0.25)
        print(fader.read())

        fader.moveTo(50.0)
        time.sleep(0.25)
        print(fader.read())

        fader.moveTo(60.0)
        time.sleep(0.25)
        print(fader.read())

        fader.moveTo(70.0)
        time.sleep(0.25)
        print(fader.read())
        
        fader.moveTo(80.0)
        time.sleep(0.25)
        print(fader.read())

        fader.moveTo(90.0)
        time.sleep(1.0)
        print(fader.read())

        fader.moveTo(20.0)
        time.sleep(1.0)
        print(fader.read())

except KeyboardInterrupt:
    print("Stopping fader test...")
finally:
    fader.exit()
    print("Fader test stopped.")
