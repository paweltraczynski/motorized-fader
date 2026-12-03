from fader_controller import FaderController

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

try:
    fader.communicationWorker()
except KeyboardInterrupt:
    print('Exiting...')
finally:
    fader.exit()
    print('Fader stopped.')
