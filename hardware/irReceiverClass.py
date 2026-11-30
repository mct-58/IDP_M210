from machine import Pin, disable_irq, enable_irq

class IrReceiver:
    def __init__(self, pinNum):
        self.pin = Pin(pinNum, Pin.IN, Pin.PULL_UP)
        self.edges = 0


    def _onFall(self, pin):
        self.edges += 1

    def takeEdges(self):
