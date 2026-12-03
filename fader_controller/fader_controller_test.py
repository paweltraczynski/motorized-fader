from fader_controller import FaderController
import time

fader = FaderController(
    adc_pin=27,
    pwm1_pin=14,
    pwm2_pin=15,
    stby_pin=13,
    tx_pin=16,
    rx_pin=17,
    mpr_scl_pin=11,
    mpr_sda_pin=10,
    touch_threshold=70,
)

# Positions to which to move the fader during test.
move_to = [75.0, 35.0, 10.0, 0.0, 20.0]
# If true, then the above positions are not used and the user
# can manually enter the next position after each movement.
move_manually = True

# Keep only one set to True to test only one feature.
test_movement = True
test_touch = False

try:
    time.sleep(1.0)
    print('Starting local fader test. Press Ctrl+C to stop.')

    while True:
        for target in move_to:

            # Movement testing.
            if test_movement:

                # When manual movement is enabled, user provides
                # the target position.
                if move_manually:
                    entry = input('Enter fader position (0-100): ').strip()
                    try:
                        target = float(entry)
                    except ValueError:
                        print("Enter a number from 0 to 100.")
                        continue

                    if not (0 <= target <= 100):
                        print("Position must be between 0 and 100.")
                        continue

                fader.moveTo(target)

                # Wait for the movement to complete.
                while fader.move_requested and not fader.exit_requested:
                    time.sleep(0.1)

                # Report what position the fader stopped at.
                print('Target: {target:.1f}, Moved to {position:.1f}'.format(
                    target=target,
                    position=fader.read(),
                ))

            # Touch testing.
            if test_touch:
                touch = fader.getTouch()
                print('Touch: {touch}, Touch value: {value}'.format(
                    touch=touch.get('touch'),
                    value=touch.get('value'),
                ))

            time.sleep(1.0)

except KeyboardInterrupt:
    pass
finally:
    fader.exit()
    print("Fader test stopped.")
