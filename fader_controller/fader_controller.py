from machine import Pin, PWM, ADC, UART, I2C
import time
import _thread
from mpr121 import MPR121

class FaderController:
    """
    A fader controller class for moving the fader and reading its position.

    This class uses PWM to control the motorized fader motor.
    An MPR121 is used to detect if the fader knob is being touched.

    Reacts to the following UART communication commands:
    - read:
    - move:

    Sends back the following data:
    - pos: the fader position
    - touch: the fader touch detection state.
    """
    def __init__(self, adc_pin, pwm1_pin, pwm2_pin, stby_pin, tx_pin, rx_pin, mpr_scl_pin = None, mpr_sda_pin = None, touch_threshold=70):
        """Initialize the fader hardware and start the movement worker.

        @param adc_pin: Pin number for ADC.
        @param pwm1_pin: Pin number for PWM1.
        @param pwm2_pin: Pin number for PWM2.
        @param stby_pin: Pin number for STBY.
        @param tx_pin: Pin number for TX.
        @param rx_pin: Pin number for RX.
        @param mpr_scl_pin: Pin number for MPR121 SCL, or None if the MPR121 is not used.
        @param mpr_sda_pin: Pin number for MPR121 SDA, or None if the MPR121 is not used.
        @param touch_threshold: Filtered MPR121 values below this count as touch.
        """
        # Configuration options.
        uart_id = 0
        i2c_id = 1
        self.touch_channel = 10

        # ADC for reading the fader position.
        self.adc = ADC(adc_pin)

        # PWM for moving the fader motor using Adafruit TB6612.
        # @see https://www.adafruit.com/product/2448
        self.pwm1 = PWM(Pin(pwm1_pin))
        self.pwm1.freq(500)
        self.pwm1.duty_u16(0)

        self.pwm2 = PWM(Pin(pwm2_pin))
        self.pwm2.freq(500)
        self.pwm2.duty_u16(0)

        # TB6612 STBY pin for activating the chip.
        self.stby_pin = Pin(stby_pin, Pin.OUT)
        self.stby_pin.value(1)

        # UART for communication with an external controller (e.g., Raspberry Pi).
        # TX - white cable, RX - black cable.
        self.uart = UART(uart_id, baudrate=115200, tx=Pin(tx_pin), rx=Pin(rx_pin))

        # I2C for communication with the MPR121 for touch detection.
        # @see https://www.adafruit.com/product/1982
        self.touch_threshold = touch_threshold
        self.mpr = None  # type: MPR121 | None
        # Share the latest successful touch sample between the workers.
        self.touch_lock = _thread.allocate_lock()
        self.last_touch = {
            'touch': False,
            'value': 0,
        }

        if mpr_scl_pin is not None and mpr_sda_pin is not None:
            i2c = I2C(i2c_id, scl=Pin(mpr_scl_pin), sda=Pin(mpr_sda_pin), freq=400000)
            self.mpr = MPR121(i2c)

        # Target position to which the worker should move the fader.
        # This value can be anything from 0.0 to 100.0.
        self.move_target = self.read()

        # If this is set to False, there is no movement request being performed,
        # the worker is not moving the fader, and it can be moved by hand.
        self.move_requested = False
        self.move_distance = 0.0

        # Allows movement and communication workers to exit on request,
        # e.g., when the script is interrupted in the IDE.
        self.exit_requested = False

        # Start the background movement worker thread.
        _thread.start_new_thread(self.movementWorker, ())

        # Wait for the worker to start.
        time.sleep(1)

    # --- Motor Commands. --- #

    def motorUp(self, speed: float):
        """
        Drives the motor toward the higher fader position.

        @param speed: The motor speed (0-100).
        """
        speed = min(max(speed, 0), 100)
        duty = int(speed / 100 * 65535)

        self.pwm2.duty_u16(0)
        self.pwm1.duty_u16(duty)

    def motorDown(self, speed: float):
        """
        Drives the motor toward the lower fader position.

        @param speed: The motor speed (0-100).
        """
        speed = min(max(speed, 0), 100)
        duty = int(speed / 100 * 65535)

        self.pwm1.duty_u16(0)
        self.pwm2.duty_u16(duty)

    def motorStop(self):
        """
        Stops the fader motor movement.
        """
        self.pwm1.duty_u16(0)
        self.pwm2.duty_u16(0)

    def motorBrake(self, duration: int = 25):
        """
        Applies dynamic braking and then stops the motor.

        @param duration: Duration of dynamic braking in milliseconds.
        """
        self.pwm1.duty_u16(65535)
        self.pwm2.duty_u16(65535)
        time.sleep_ms(duration)
        self.motorStop()

    # --- Exposed Commands. --- #

    # These are commands that are exposed to the user.
    # They are invoked through the communication worker loop.

    def read(self, samples: int = 3) -> float:
        """
        Reads fader ADC value (0-65535) and converts it to percent.

        This method is invoked from the communication worker loop,
        and the result is passed back over the serial port.

        @param samples: Number of readings to average for noise reduction.

        @return: The fader percent position, 0.0 to 100.0.
        """
        value_sum = 0
        for _ in range(samples):
            value_sum += self.adc.read_u16()
            time.sleep_ms(1)

        value = value_sum / samples

        # Map ADC 0-65535 value to 0-100%.
        percent = value / 65535.0 * 100.0

        # Percent value needs to be within 0-100 range.
        return min(max(percent, 0.0), 100.0)

    def moveTo(self, percent: float):
        """
        Sets the target position for the fader movement and triggers a request.

        The actual movement is performed by the background worker thread.

        This method is invoked from the communication worker loop.

        @param percent: Desired position from 0.0 to 100.0.
        """
        # If the user holds the fader, don't issue movement requests.
        # This discards new moveTo() commands received while the fader is held.
        if self.getTouch()['touch']:
            return

        # Clamp the incoming value to 0.0 - 100.0.
        self.move_target = min(max(percent, 0.0), 100.0)

        # Set the flag to True to notify the motor driving system.
        self.move_requested = True

    def getTouch(self, wait=True):
        """
        Returns touch state (true/false + touch int value).

        @param wait: Wait for the sensor lock if another worker holds it.
            If False, returns the last sample while the lock is busy.

        @return: A dict with boolean 'touch' and integer 'value'.
            Without a sensor, these are False and 0.
        """
        # Return if touch sensor is not used.
        if self.mpr is None:
            return {
                'touch': False,
                'value': 0,
            }

        if not self.touch_lock.acquire(wait):
            return self.last_touch.copy()

        try:
            value = self.mpr.filtered_data(self.touch_channel)

            self.last_touch = {
                'touch': value < self.touch_threshold,
                'value': value,
            }

            return self.last_touch.copy()
        finally:
            self.touch_lock.release()

    # --- Looped Workers. --- #

    def movementWorker(self):
        """
        Background movement loop running on Core 1.

        Processes movement requests using PID control.
        """
        # Give hardware init and the first ADC reading a moment to settle.
        time.sleep_ms(100)

        # Set up PID gains (integral gain is 0.0 for this fader).
        p_gain = 2.75
        i_gain = 0.0
        d_gain = 1.07

        # Maximum allowed error for the fader to settle, in percentage points.
        error_tolerance = 0.5

        max_speed_far = 88
        max_speed_mid = 65
        max_speed_near = 44
        min_speed_far = 44
        min_speed_near = 39

        # Activate brake from percent before target.
        brake_from = 6.0
        # Skip approach braking on shorter moves.
        brake_min_move_distance = 12.0
        # Minimum travel in percentage points for an overshoot correction.
        reverse_correction_min_distance = 12
        # Limit the time spent driving back toward an overshot target.
        reverse_correction_max_ms = 30
        # Maximum braking distance.
        brake_max_distance = 12.0
        # Extend the braking distance by how far the fader would travel at
        # its current closing speed over this interval, in seconds.
        brake_lookahead_s = 0.04

        # Hold the brake for this number of milliseconds.
        brake_time = 15

        # Time-out for movement after this many seconds.
        movement_timeout = 2.5

        while True:
            # Exit if requested.
            if self.exit_requested:
                self.motorStop()
                return

            # Check if a new movement request has been made.
            if self.move_requested:
                # Initialize movement variables for this request.
                target = self.move_target
                start_time = time.time()
                integral = 0.0
                prev_error = target - self.read(samples = 3)
                initial_direction = 1 if prev_error > 0 else -1
                reverse_start_ms = None
                self.move_distance = abs(prev_error)
                previous_abs_error = self.move_distance
                previous_sample_ms = time.ticks_ms()
                brake_applied = False

                # Loop until the target position is reached or the
                # movement times-out or stop request is received.
                while self.move_requested:
                    # Exit if requested.
                    if self.exit_requested:
                        self.motorStop()
                        return

                    # Stop current movement if the user holds the fader.
                    # This cancels an active move when the user grabs
                    # the fader mid-travel.
                    if self.getTouch(wait=False)['touch']:
                        break

                    # Update movement variables if the target changes mid-flight.
                    if target != self.move_target:
                        target = self.move_target
                        start_time = time.time()
                        integral = 0.0
                        prev_error = target - self.read(samples = 3)
                        initial_direction = 1 if prev_error > 0 else -1
                        reverse_start_ms = None
                        self.move_distance = abs(prev_error)
                        previous_abs_error = self.move_distance
                        previous_sample_ms = time.ticks_ms()
                        brake_applied = False

                    if (
                        reverse_start_ms is not None
                        and time.ticks_diff(time.ticks_ms(), reverse_start_ms)
                        >= reverse_correction_max_ms
                    ):
                        break

                    # Read the current position and calculate the error.
                    current_pos = self.read(samples = 2)
                    error = target - current_pos
                    abs_error = abs(error)

                    # Check if the fader has reached the target position.
                    target_reached = abs_error <= error_tolerance

                    # Long fader moves build momentum. If the target position
                    # is near, then brake once before the final approach.
                    # After braking, continue closed-loop movement to the target.
                    sample_ms = time.ticks_ms()
                    elapsed_ms = max(1, time.ticks_diff(sample_ms, previous_sample_ms))
                    closing_speed = (previous_abs_error - abs_error) * 1000 / elapsed_ms
                    previous_abs_error = abs_error
                    previous_sample_ms = sample_ms

                    braking_distance = min(
                        brake_max_distance,
                        brake_from + closing_speed * brake_lookahead_s,
                    )

                    if (
                        not target_reached
                        and not brake_applied
                        and self.move_distance >= brake_min_move_distance
                        and closing_speed > 0
                        and abs_error <= braking_distance
                    ):
                        self.motorBrake(brake_time)
                        current_pos = self.read(samples = 3)
                        error = target - current_pos
                        abs_error = abs(error)
                        prev_error = error
                        brake_applied = True
                        target_reached = abs_error <= error_tolerance

                    if target_reached:
                        self.motorStop()
                        time.sleep_ms(50)  # Tune on the physical fader.

                        if self.exit_requested or not self.move_requested:
                            break

                        if target != self.move_target:
                            # Pick up the new target at the top of the loop.
                            continue

                        current_pos = self.read(samples=3)
                        error = target - current_pos
                        abs_error = abs(error)

                        if abs_error <= error_tolerance:
                            break

                        # Clear the accumulated error before correcting from rest.
                        integral = 0.0
                        prev_error = error

                    # Timeout boundary: break if movement takes too long.
                    if time.time() - start_time > movement_timeout:
                        break

                    # Calculate duty cycle.
                    integral += error
                    derivative = error - prev_error
                    output = (
                        (p_gain * error)
                        + (i_gain * integral)
                        + (d_gain * derivative)
                    )
                    speed = abs(output)

                    # Keep the maximum duty cycle within reasonable limits.
                    if abs_error > 10.0:
                        max_speed = max_speed_far
                    elif abs_error > 4.0:
                        max_speed = max_speed_mid
                    else:
                        max_speed = max_speed_near

                    if speed > max_speed:
                        speed = max_speed
                    else:
                        if abs_error > 2.0:
                            min_speed = min_speed_far
                        else:
                            min_speed = min_speed_near

                        if speed < min_speed:
                            speed = min_speed

                    # Allow one reverse correction on sufficiently long moves.
                    direction = 1 if error > 0 else -1
                    if direction != initial_direction:
                        if self.move_distance < reverse_correction_min_distance:
                            break
                        if reverse_start_ms is None:
                            reverse_start_ms = time.ticks_ms()
                        speed = min(speed, 30)
                    elif reverse_start_ms is not None:
                        break

                    if direction > 0:
                        self.motorUp(speed)
                    else:
                        self.motorDown(speed)

                    # Save last error and wait.
                    prev_error = error
                    time.sleep_ms(6)

                self.motorStop()
                self.move_requested = False

            # Idle tick rate to prevent thread core locking when stationary.
            time.sleep_ms(10)

    def communicationWorker(self):
        """
        Communication loop for getting move requests and sending fader position.

        This is used for communication with external
        microcontroller (e.g., Raspberry Pi).
        """
        last_stream_time = time.ticks_ms()
        stream_interval_ms = 20

        # Send position and touch state every 2000 ms, even during movement.
        last_heartbeat_time = time.ticks_ms()
        heartbeat_interval_ms = 2000

        last_sent_position = -1.0
        last_sent_touch = None

        # Send a position update between heartbeats when the position changes
        # by at least 0.5 percentage points.
        change_threshold = 0.5
        pending = bytearray()

        while True:
            # Exit the loop on controller termination.
            if self.exit_requested:
                return

            # Check for commands from the Raspberry Pi.
            if self.uart.any():
                # An UART timeout can return a partial line. Buffer chunks
                # until a newline marks the end of the packet.
                # MicroPython UART.readline() returns bytes or None.
                # noinspection PyTypeChecker
                chunk = self.uart.readline() # type: bytes | None
                if chunk:
                    pending.extend(chunk)
                    if chunk.endswith(b'\n'):
                        data = bytes(pending)
                        pending = bytearray()

                        try:
                            command = data.decode('utf-8').strip()

                            command_parts = command.split(':', 1)
                            command_name = command_parts[0]
                            command_argument = command_parts[1] if len(command_parts) > 1 else ''

                            # Process move command.
                            # Moves the fader to the specified position.
                            if command_name == 'move':
                                self.moveTo(float(command_argument))

                            # Process read command.
                            # Returns current position and touch state through UART.
                            elif command_name == 'read':
                                current_position = self.read()
                                pos_packet = f'pos:{current_position:.2f}\n'
                                self.uart.write(pos_packet.encode('utf-8'))

                                current_touch = int(self.getTouch()['touch'])
                                touch_packet = f'touch:{current_touch}\n'
                                self.uart.write(touch_packet.encode('utf-8'))

                        # Drop malformed serial packets.
                        except Exception:
                            pass

            current_time = time.ticks_ms()

            # Send position data back to Raspberry Pi at a regular interval.
            if time.ticks_diff(current_time, last_stream_time) >= stream_interval_ms:
                # If it is a time for a heartbeat.
                heartbeat_due = time.ticks_diff(current_time, last_heartbeat_time) >= heartbeat_interval_ms

                # Check if the fader moved past the position threshold.
                current_position = self.read()
                position_delta = abs(current_position - last_sent_position)

                # Trigger transmission if the fader moved or if it is
                # time for a heartbeat.
                if position_delta >= change_threshold or heartbeat_due:
                    pos_packet = f'pos:{current_position:.2f}\n'
                    self.uart.write(pos_packet.encode('utf-8'))
                    last_sent_position = current_position

                # Check the touch state.
                current_touch = int(self.getTouch()['touch'])

                # Trigger transmission if the touch state changed or if it is
                # time for a heartbeat.
                if current_touch != last_sent_touch or heartbeat_due:
                    touch_packet = f'touch:{current_touch}\n'
                    self.uart.write(touch_packet.encode('utf-8'))
                    last_sent_touch = current_touch

                # Save new heartbeat time.
                if heartbeat_due:
                    last_heartbeat_time = current_time

                last_stream_time = current_time

            time.sleep_ms(5)

    # --- Other Commands. --- #

    def exit(self):
        """
        Stops the movement and exits the worker and communication loops.

        This is used during development to release the REPL before
        uploading updated files to the controller board (e.g., Raspberry Pico).
        """
        self.exit_requested = True
        self.motorStop()
