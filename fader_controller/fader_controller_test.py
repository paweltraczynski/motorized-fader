from fader_controller import FaderController
import time

fader = FaderController(mpr=True)

# Positions to which to move the fader during test.
move_to = [75.0, 35.0, 10.0, 0.0, 20.0]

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
                fader.moveTo(target)

                # Wait for the movement to complete.
                while fader.move_requested and not fader.exit_requested:
                    time.sleep(0.1)

                # Report what position the fader stopped at.
                print('Moved to {position:.1f}'.format(position=fader.read()))

            # Touch testing.
            if test_touch:
                touch = fader.getTouch()
                print('Touch {touch}, touch value: {value}'.format(
                    touch=touch.get('touch'),
                    value=touch.get('value'),
                ))

            time.sleep(1.0)

except KeyboardInterrupt:
    pass
finally:
    fader.exit()
    print("Fader test stopped.")
