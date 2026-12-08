from machine import I2C, Pin, UART
from fader_controller import FaderController

uart = UART(0, baudrate=115200, tx=Pin(16), rx=Pin(17))
mpr_i2c = I2C(1, scl=Pin(11), sda=Pin(10), freq=400_000)

fader = FaderController(
    adc_pin=27,
    pwm1_pin=14,
    pwm2_pin=15,
    stby_pin=13,
    uart=uart,
    mpr_i2c=mpr_i2c,
    pwm_freq=500,
    touch_threshold=70,
    touch_channel=10,
)

try:
    fader.communicationWorker()
except KeyboardInterrupt:
    print('Exiting...')
finally:
    fader.exit()
    print('Fader stopped.')
