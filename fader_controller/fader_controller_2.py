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
        self.move_lock = _thread.allocate_lock()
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

        # Publish the target and request together for the movement worker.
        with self.move_lock:
            self.move_target = min(max(percent, 0.0), 100.0)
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

        Converts position error to a velocity reference and uses velocity
        feedback and friction compensation to choose motor duty.
        """
        # Control tick interval and velocity filter time constant.
        tick_ms = 8
        velocity_filter_s = 0.025

        # Convert position error in percentage points to a speed reference.
        velocity_slope = 12.0
        min_velocity = 12.0
        max_velocity = 320.0
        velocity_gain = 0.25

        # Duty is expressed as a percentage. Measure both directions to tune
        # their breakaway duty and speed per duty point independently.
        breakaway_up = 36.0
        breakaway_down = 36.0
        speed_per_duty_up = 5.0
        speed_per_duty_down = 5.0

        # Compensate for friction as the carriage slows near the target.
        approach_boost_distance = 5.0
        approach_boost_max = 6.0

        # Allow full PWM on long moves when the velocity loop calls for it.
        max_duty = 100.0

        # Taper the travel-duty floor before the final approach.
        travel_duty_floor = 60.0
        travel_floor_full_distance = 20.0
        travel_floor_end_distance = 10.0

        # Ramp the duty ceiling to ease the motor through mechanical slack.
        take_up_duty = 45.0
        take_up_rate = 800.0

        # Build a limited-duty boost while stalled and shed it once moving.
        stall_velocity = 2.0
        stall_ramp_rate = 50.0
        stall_ramp_limit = 15.0
        stall_decay_rate = 500.0

        # Require the position to stay within tolerance for the settling period.
        position_tolerance = 0.5
        reverse_correction_min_distance = 12.0
        settle_ms = 80
        move_timeout_ms = 2500

        # Keep motor state local to the movement worker.
        target = None
        direction = 0
        stall_ramp = 0.0
        drive_ceiling = take_up_duty
        initial_direction = 0

        # A negative timestamp marks an inactive settling timer.
        settle_start = -1

        # Sample position while idle so each move starts with a velocity estimate.
        velocity = 0.0
        position = self.read(samples=2)
        last_tick = time.ticks_ms()
        move_start = last_tick

        try:
            while not self.exit_requested:
                now = time.ticks_ms()
                elapsed_ms = time.ticks_diff(now, last_tick)

                if elapsed_ms < tick_ms:
                    time.sleep_ms(tick_ms - elapsed_ms)
                    continue

                # Use the actual tick interval to estimate and smooth velocity.
                last_tick = now
                dt = elapsed_ms / 1000.0
                current_position = self.read(samples=2)
                raw_velocity = (current_position - position) / dt
                velocity += dt / (velocity_filter_s + dt) * (raw_velocity - velocity)
                position = current_position

                # Read the request flag and target from the same update.
                with self.move_lock:
                    move_requested = self.move_requested
                    requested_target = self.move_target

                if not move_requested:
                    target = None
                    continue

                if requested_target != target:
                    # A new target during travel keeps the current duty ramp.
                    if target is None:
                        direction = 0
                        drive_ceiling = take_up_duty
                        stall_ramp = 0.0

                    target = requested_target
                    self.move_distance = abs(requested_target - position)
                    initial_direction = 1 if requested_target > position else -1
                    move_start = now
                    settle_start = -1

                error = requested_target - position
                distance = abs(error)
                requested_direction = 1 if error > 0 else -1

                # End a short move if correcting its overshoot would reverse the motor.
                short_move_overshot = (
                    distance > position_tolerance
                    and self.move_distance < reverse_correction_min_distance
                    and requested_direction != initial_direction
                )

                if (
                    self.getTouch(wait=False)['touch']
                    or short_move_overshot
                    or time.ticks_diff(now, move_start) >= move_timeout_ms
                    or (settle_start >= 0
                        and distance <= position_tolerance
                        and time.ticks_diff(now, settle_start) >= settle_ms)
                ):
                    self.motorStop()

                    # Preserve a different target published while stopping.
                    with self.move_lock:
                        if self.move_target == target:
                            self.move_requested = False

                    target = None
                    continue

                if distance <= position_tolerance:
                    if settle_start < 0:
                        settle_start = now

                    # Hold the bridge braked while checking that position settles.
                    stall_ramp = 0.0
                    self.pwm1.duty_u16(65535)
                    self.pwm2.duty_u16(65535)
                    continue

                settle_start = -1

                # Reapply the duty ramp when the motor changes its direction.
                if requested_direction != direction:
                    direction = requested_direction
                    drive_ceiling = take_up_duty
                    stall_ramp = 0.0

                if abs(velocity) < stall_velocity:
                    stall_ramp = min(stall_ramp_limit, stall_ramp + stall_ramp_rate * dt)
                else:
                    stall_ramp = max(0.0, stall_ramp - stall_decay_rate * dt)

                drive_ceiling = min(max_duty, drive_ceiling + take_up_rate * dt)

                # Reduce the requested speed as the fader approaches the target.
                reference = min(max_velocity, max(min_velocity, velocity_slope * distance))

                if direction > 0:
                    breakaway = breakaway_up
                    speed_per_duty = speed_per_duty_up
                else:
                    breakaway = breakaway_down
                    speed_per_duty = speed_per_duty_down

                # Estimate the required duty, then correct for measured speed.
                duty = breakaway + reference / speed_per_duty
                duty += approach_boost_max * max(0.0, 1.0 - distance / approach_boost_distance)
                duty += velocity_gain * (reference - direction * velocity) + stall_ramp

                if distance > travel_floor_end_distance:
                    floor_fraction = min(
                        1.0,
                        (distance - travel_floor_end_distance)
                        / (travel_floor_full_distance - travel_floor_end_distance),
                    )
                    duty = max(duty, min(travel_duty_floor * floor_fraction, drive_ceiling))

                duty = min(duty, drive_ceiling + stall_ramp, max_duty)

                # Brake when feedback calls for deceleration beyond zero drive.
                if duty <= 0.0:
                    self.pwm1.duty_u16(65535)
                    self.pwm2.duty_u16(65535)
                elif direction > 0:
                    self.motorUp(duty)
                else:
                    self.motorDown(duty)

        finally:
            # Release the motor if the worker exits or a read raises an error.
            self.motorStop()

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
                chunk = self.uart.readline()  # type: bytes | None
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
