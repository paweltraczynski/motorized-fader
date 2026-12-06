import serial
import time
import threading

class FaderClient:
    """
    A fader client class for sending the fader commands to the fader controller.
    """
    def __init__(self, serial_port='/dev/ttyAMA0', fader_steps = 16):
        """Open the serial port and start the communication worker.

        @param serial_port: Path to the UART or USB serial device.
        @param fader_steps: Number of equal steps across 0 to 100%.
        """
        if type(fader_steps) is not int or fader_steps <= 0:
            raise ValueError('fader_steps must be a positive integer.')

        # UART for communication with external fader controller.
        self.uart = serial.Serial(
            serial_port,
            baudrate=115200,
            timeout=0.02,
            write_timeout=0.1,
        )

        # Last requested movement target.
        # None means no target has been set yet.
        self.move_request = None
        self.last_sent_request = None

        # Track fader position and fader touch state.
        self.position = None
        self.touch_state = False

        # How many steps make a 0 to 100%.
        self.fader_steps = fader_steps

        # Allows the background worker to exit cleanly on request,
        # e.g., when the script is interrupted in the IDE.
        self.stop_requested = False

        # Level up/down steps variables.
        self.step_target = None
        self.step_target_time = 0.0

        # Start the background communication worker thread.
        self.thread = threading.Thread(target = self.communicationLoop, args = ())
        # Close the thread when the main program exits.
        self.thread.daemon = True
        self.thread.start()

        # Wait for the first position update streamed by the fader controller.
        start_time = time.time()
        while self.position is None:
            if time.time() - start_time > 3.0:
                print('Error: Could not read initial fader position.')
                self.position = None
                break
            time.sleep(0.01)

    # --- Volume Step Commands. --- #

    def stepToPercent(self, step: int) -> float:
        """
        Converts a step number to a fader percentage.

        @param step: A step number from 0 to self.fader_steps.

        @return: The corresponding fader percentage (0-100).
        """
        step = min(max(step, 0), self.fader_steps)
        return step * (100.0 / self.fader_steps)

    def stepGetNearest(self, from_position) -> int:
        """
        Returns the step number of the step nearest the current position.

        @param from_position: The position to calculate the nearest step from.

        @return: The step number from 0 to self.fader_steps.
        """
        step_size = 100.0 / self.fader_steps
        # +5 to round to the nearest integer.
        step = int((from_position / step_size) + 0.5)
        return min(max(step, 0), self.fader_steps)

    def stepChangeLevel(self, direction):
        """
        Changes volume by one step: +1 up, -1 down.

        @param direction: Use 1 to step up or -1 to step down.
        """
        position = self.position
        target = self.step_target

        if position is None:
            return

        now = time.monotonic()

        # Use measured position once movement finishes or times out.
        if target is not None:
            reached = abs(position - target) <= 0.5
            expired = now - self.step_target_time > 3.0
            # If the fader has reached the target or more than 3 seconds passed,
            # then calculate the next step from the actual reported position.
            if reached or expired:
                target = None

        # Accumulate rapid level up/down commands against the pending target.
        base = position if target is None else target
        current_step = self.stepGetNearest(from_position=base)
        target = self.stepToPercent(current_step + direction)

        # Request movement and remember the pending step target.
        self.moveTo(target)
        self.step_target = target
        self.step_target_time = now

    # --- Exposed Commands. --- #

    # These are commands that can be called directly by the user.
    # Most of them cause an UART command to be sent.

    def read(self):
        """
        Returns the most recently reported fader position.

        @return: The last reported position in percent, or None before an update.
        """
        return self.position

    def moveTo(self, percent: float):
        """
        Sets the target position that should be sent by the communication loop.

        @param percent: Desired position from 0.0 to 100.0 to move the fader to.
        """
        self.step_target = None
        self.move_request = (min(max(percent, 0.0), 100.0),)

    def levelUp(self):
        """
        Increases volume by a single step.

        Moves one volume step up from the nearest current fader step.
        """
        self.stepChangeLevel(1)

    def levelDown(self):
        """
        Decreases volume by a single step.

        Moves one volume step down from the nearest current fader step.
        """
        self.stepChangeLevel(-1)

    def getTouch(self) -> bool:
        """
        Returns the most recently reported touch state.

        @return: The last reported touch state, or False before an update.
        """
        return self.touch_state

    # --- Looped Workers. --- #

    def communicationLoop(self):
        """
        Sends movement commands and receives position updates.
        """
        pending = bytearray()

        while True:
            if self.stop_requested:
                return

            try:
                # Each moveTo call publishes a distinct request.
                request = self.move_request
                if request is not None and request is not self.last_sent_request:
                    target, = request
                    packet = 'move:{position:.2f}\n'.format(position=target)
                    self.uart.write(packet.encode('utf-8'))
                    self.last_sent_request = request
                    print('sent:', packet.strip())

                if self.uart.in_waiting:
                    # An UART timeout can return a partial line. Buffer chunks
                    # until a newline marks the end of the packet.
                    chunk = self.uart.readline()
                    if isinstance(chunk, bytes) and chunk:
                        pending.extend(chunk)

                        if chunk.endswith(b'\n'):
                            data = bytes(pending)
                            pending = bytearray()

                            try:
                                packet = data.decode('utf-8').strip()
                                # Position packet.
                                if packet.startswith('pos:'):
                                    self.position = float(packet.split(':')[1])
                                # Touch state packet.
                                elif packet.startswith('touch:'):
                                    value = packet.split(':', 1)[1]
                                    if value in ('0', '1'):
                                        self.touch_state = value == '1'
                            except (ValueError, IndexError):
                                pass

            # If serial communication fails, try to reconnect.
            except (serial.SerialException, OSError) as exception:
                print('Fader serial communication failed:', exception)
                del pending[:]
                self.reconnectSerialPort()

            time.sleep(0.005)

    # --- Other Commands. --- #

    def reconnectSerialPort(self):
        """
        Retries opening the serial port until connected or stopped.
        """
        while True:
            if self.stop_requested:
                return

            try:
                self.uart.close()
                self.uart.open()
            except (serial.SerialException, OSError) as exception:
                print('Fader serial reconnect failed:', exception)

                # Wait one second, checking for shutdown every 50 ms.
                for _ in range(20):
                    if self.stop_requested:
                        return
                    time.sleep(0.05)

                continue

            print('Fader serial connection restored.')
            return

    def exit(self):
        """
        Stops the communication loop and closes the serial port.
        """
        self.stop_requested = True
        self.thread.join()
        self.uart.close()
