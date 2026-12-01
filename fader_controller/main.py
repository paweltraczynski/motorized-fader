from fader_controller import FaderController

fader = FaderController()

try:
    fader.communicationWorker()
except KeyboardInterrupt:
    print('Exiting...')
finally:
    fader.exit()
    print('Fader stopped.')
