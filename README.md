# Motorized Fader

This project controls a motorized fader through a controller module and a client
module.

## The controller module

The controller runs on a Raspberry Pi Pico with MicroPython. Other boards
may require changes to pin assignments and hardware peripheral setup.

It handles the following:

- reads the fader position from the potentiometer
- drives the motor toward the requested position using position feedback
- detects when the knob is held if an MPR121 is connected
- streams position and touch state over UART.

With the optional touch sensor connected, the controller ignores new move
requests while the knob is held and stops an active move when it detects
a touch.

## The client module

The client module is implemented in MicroPython and CPython. It can be run
on a second Raspberry Pi Pico with MicroPython or on a Raspberry Pi
running CPython.

It handles the following:

- sends movement requests over UART
- stores the latest reported position and touch state
- returns the latest position through `read()` and touch through `getTouch()`
- provides methods for requesting new fader positions.

The client can request a position directly or move in configurable equal steps
across the fader's travel.

The photos below show the completed fader controller assembly, including
the slider, Raspberry Pi Pico, motor driver, and MPR121 touch sensor.

<img src="images/project_overview_1.jpg" alt="Completed fader assembly with the slider, controller Pico, motor driver, and MPR121 sensor visible." width="500">

View from the top:

<img src="images/project_overview_2.jpg" alt="Completed fader assembly with the slider, controller Pico, motor driver, and MPR121 sensor visible." width="500">

## The build process

The build process comes down to building the controller module, which uses:

- A Raspberry Pi Pico running MicroPython
- A Bourns `PSL01-1082A-103B2` motorized fader, with a
  10 kΩ linear track and 100 mm of travel.
  [Bourns PSL datasheet](https://www.bourns.com/docs/product-datasheets/psl.pdf)
- An Adafruit TB6612 motor driver
  [Adafruit TB6612 motor driver](https://www.adafruit.com/product/2448)
- An optional MPR121 breakout connected to the fader's touch electrode.
  [Adafruit MPR121 touch breakout](https://www.adafruit.com/product/1982)

There is also a host connected over 3.3 V UART, such as a Raspberry Pi 5 or
another Raspberry Pi Pico.

To put everything together:

- Connect the Pico, motor driver, and motor supply to a common ground.
- Power the TB6612 logic from 3.3 V
- Connect its motor supply input to a supply rated for your fader
- Wire the motorized fader potentiometer across 3.3 V and GND
  with its wiper connected to the ADC input.
- If you are using an MPR121 touch sensor, connect the MPR121 breakout
  to 3.3 V and GND and wire the fader's touch electrode to MPR121 channel 10.

For TB6612 channel A, use the following wiring with the demo pin settings.

| TB6612 pin | Connect to |
| --- | --- |
| `AIN1` | Pico GP14 (`pwm1_pin`) |
| `AIN2` | Pico GP15 (`pwm2_pin`) |
| `PWMA` | 3.3 V logic supply to keep channel A enabled |
| `STBY` | Pico GP13 (`stby_pin`) |
| `AO1`, `AO2` | The two fader motor leads |

The controller applies PWM to `AIN1` and `AIN2` to control motor speed and
direction. Hold `PWMA` high so those signals can drive channel A.

Later when you test the fader movement, if a move toward a higher target
makes the reported position decrease, power off and swap the two motor leads.

The following photo shows the bottom of the completed PCB.

<img src="images/project_bottom_1.jpg" alt="The bottom of the completed PCB" width="500">

And here you can see all ports soldered to the PCB.

<img src="images/project_bottom_2.jpg" alt="All ports soldered to the PCB" width="500">

## Setting up the controller

The controller uses the ADC reading to estimate position from 0% to 100%.
A background MicroPython thread moves the fader toward the requested target
and adjusts the motor drive as it approaches.

The UART loop runs alongside it and keeps reporting position and touch
state during movement.

The following constructor arguments are set in the supplied
[main.py](fader_controller/main.py) and
[fader_controller_test.py](fader_controller/fader_controller_test.py).
Use the GPIO numbers that match your wiring.
The GPIO numbers below use the Pico's GP labels.

| Parameter | Demo value | What it connects to |
| --- | --- | --- |
| `adc_pin` | GP27 | Potentiometer wiper. Choose an ADC-capable GPIO. |
| `pwm1_pin` | GP14 | PWM output to the first TB6612 direction input. |
| `pwm2_pin` | GP15 | PWM output to the opposite TB6612 direction input. |
| `stby_pin` | GP13 | TB6612 standby input. Driven high to enable. |
| `tx_pin` | GP16 | Controller UART transmit pin. Connect it to the host RX. |
| `rx_pin` | GP17 | Controller UART receive pin. Connect it to the host TX. |
| `mpr_scl_pin` | GP11 | MPR121 I2C clock. Defaults to `None`. |
| `mpr_sda_pin` | GP10 | MPR121 I2C data. Defaults to `None`. |
| `touch_threshold` | `70` | MPR121 touch detection cutoff. Defaults to `70`. |

The controller reports a touch when the filtered reading from the selected
MPR121 electrode is strictly below `touch_threshold`. A reading equal to
or above the threshold means the knob is released.

To tune it, run the controller test in touch mode and compare the filtered
values with the knob held and released. Choose a threshold between the
highest held reading and the lowest released reading when the ranges
are separate. For example, if the reading is around 40 when held and 115
when released, the default of 70 falls between them.

Both controller files define these settings in the
`# Configuration options.` block.

| Option | Default | What to adjust |
| --- | --- | --- |
| `uart_id` | `0` | Choose the hardware UART for your TX and RX pins. |
| `i2c_id` | `1` | Choose the I2C peripheral for your SCL and SDA pins. |
| `touch_channel` | `10` | Select the MPR121 electrode connected to the fader. |

Use pins that support the selected UART and I2C peripherals. Provide both
MPR121 pins to enable touch detection or omit both for a build without the
sensor. Keep [mpr121.py](fader_controller/mpr121.py) on the Pico because the
controller imports it at startup. The driver uses I2C address `0x5A` by
default.

The following photo shows a controller with the fader potentiometer connected:

<img src="images/connected_fader.jpg" alt="The controller with the fader potentiometer connected" width="500">

## MicroPython client on a second Raspberry Pi Pico

[fader_client_micropython.py](fader_client/fader_client_micropython.py)
uses the Pico's hardware UART and runs its communication loop in a
background thread. The controller Pico still handles the motor and sensors
while the client Pico runs the application that requests movement.

This wiring matches the supplied demo configuration. All pin numbers
refer to GPIO labels.

| Controller Pico | Client Pico | Signal |
| --- | --- | --- |
| GP16 | GP5 | Controller TX to client RX |
| GP17 | GP4 | Client TX to controller RX |
| GND | GND | Common ground |

The demo client uses UART1. To use different pins or a different UART,
update the UART initialization in the MicroPython client and choose pins
that support the selected peripheral.

The following photo shows the Pico-to-Pico test in use where both Pico
boards are connected over UART.

<img src="images/pico_to_pico.jpg" alt="Pico-to-Pico test in use" width="500">

You can see which GPIO pins are used in the client pico:

<img src="images/client_pico_gpio.jpg" alt="Pico-to-Pico test pins" width="500">

Close-up view of the controller connections:

<img src="images/connections.jpg" alt="Client Pico controller connections" width="500">

And this photo shows the console of the Pico that is running the client script, which shows movement requests and a result after each request:

<img src="images/client_console.jpg" alt="Client Pico console view" width="500">

## CPython client on a Raspberry Pi 5

[fader_client_cpython.py](fader_client/fader_client_cpython.py) provides the
same movement methods and cached position and touch state. It uses PySerial
for UART and Python's threading module for its background worker.

Connect the Pi's UART TX to controller RX and Pi RX to controller TX, with
a shared ground. On Raspberry Pi OS, enable the UART that corresponds to
the pins you wired and disable the login console on that UART.
`FaderClient()` opens `/dev/ttyAMA0` by default. Pass `serial_port` to select
another UART or a USB-to-serial adapter. Use the device path your setup
exposes.

```python
fader = FaderClient(serial_port='/dev/ttyUSB0')
```

## UART communication and commands

The supplied controller and both demo clients use **115200 baud, 8N1**.
You can use your own UART pins and device, or change the baud rate and
framing in code. Keep the baud rate and framing the same at both ends.

Commands and responses are ASCII text terminated by a newline (`\n`).

| Direction | Example | Meaning |
| --- | --- | --- |
| Client to controller | `move:75.00` | Request a move to 75% |
| Client to controller | `read:` | Request a fresh position and touch state |
| Controller to client | `pos:75.00` | Report a position as a percentage |
| Controller to client | `touch:1` or `touch:0` | Report touched or released |

The controller also streams a position update when the reading differs from
the last sent value by at least 0.5 percentage points, sends touch changes
independently, and sends both values every two seconds. The client returns
the most recent reported position from `read()`, and `getTouch()`
returns the most recent touch state. Before receiving updates, these start as
`None` and `False`, respectively.

## How to run it

### How to run the controller

1. Install MicroPython on the controller Pico.
2. Set the GPIO arguments in [main.py](fader_controller/main.py) to match
   your wiring. Copy it,
   [fader_controller.py](fader_controller/fader_controller.py),
   and [mpr121.py](fader_controller/mpr121.py) to the Pico's filesystem root.
3. Reset the Pico. MicroPython runs `main.py` on startup and begins streaming
   position and touch state.

**Without an MPR121:** Omit both `mpr_scl_pin` and `mpr_sda_pin` from
the constructor call in `main.py` and in `fader_controller_test.py` if
you run the local movement test. Copy `mpr121.py` as directed in step 2.

Either controller version uses the same wiring and UART commands.
The original adjusts motor drive based on position error and uses
closing speed to time braking. The alternative also uses measured
speed to adjust motor drive during movement. To use
[fader_controller_2.py](fader_controller/fader_controller_2.py), copy it
to the Pico as `fader_controller.py` in step 2.

To test movement or touch directly on the controller, stop the running
program and back up the normal `main.py` on the Pico. Copy
[fader_controller_test.py](fader_controller/fader_controller_test.py) to
the Pico's root as `main.py` and reset the board to run the test. Check its
pin arguments against your wiring first. Open the Pico's USB serial console
to enter positions and see the output.

- Enable `test_movement` and set `move_manually = True` to enter target
  positions between 0 and 100. Set `move_manually = False` to cycle through
  the `move_to` list.
- To test touch alone, set `test_movement = False` and `test_touch = True`.
  The console prints the touch state and the filtered sensor value.

Press Ctrl+C to stop the test. Restore the original `main.py` and reset
the Pico before running a UART client.

### How to run a client

1. Start the controller with its normal `main.py` and connect the UART.
2. Set up the host you want to use.

   - **Raspberry Pi 5:** Keep the CPython client module beside your script,
     and install PySerial in the Python environment running it.

     ```sh
     python -m pip install pyserial
     ```

   - **Pico:** Install MicroPython, copy the MicroPython client module to
     the Pico's filesystem root, and run the example there. Change the
     import to `from fader_client_micropython import FaderClient`.

3. Run this example to request a move and watch position and touch updates.

   ```python
   import time
   # Raspberry Pi 5
   from fader_client_cpython import FaderClient
   # Pico
   # from fader_client_micropython import FaderClient

   fader = FaderClient()
   try:
       fader.moveTo(75)
       while True:
           print(fader.read(), fader.getTouch())
           time.sleep(0.2)
   except KeyboardInterrupt:
       pass
   finally:
       fader.exit()
   ```

Use `levelUp()` and `levelDown()` to request single-step movement. Both
clients accept a positive integer `fader_steps` argument, which defaults
to 16. Each step spans `100 / fader_steps` percentage points of travel.
For example, `FaderClient(fader_steps=8)` uses 12.5 percentage points
per step. Absolute targets passed to `moveTo()` are still percentages.

On a second Pico, you can also run
[fader_client_test.py](fader_client/fader_client_test.py) with the controller
running its normal `main.py`. The script sends a series of targets over UART
and prints the reported positions.

## More photos

Another project overview photo:

<img src="images/project_overview_3.jpg" alt="Completed fader assembly with the slider, controller Pico, motor driver, and MPR121 sensor visible." width="500">

Used Adafruit boards:

<img src="images/adafruit_boards.jpg" alt="Adafruit boards used by the controller." width="500">

## License

The project is distributed under the [MIT License](LICENSE.txt). The bundled
MPR121 driver has its own [license](fader_controller/LICENSE_mpr121.txt).
