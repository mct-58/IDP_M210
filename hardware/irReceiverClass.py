from machine import Pin, disable_irq, enable_irq

class IrReceiver:
    def __init__(self, pinNum):
        self.pin = Pin(pinNum, Pin.IN, Pin.PULL_UP)
        self.edges = 0
        self.pin.irq(trigger=Pin.IRQ_FALLING, handler=self._onFall)

    def _onFall(self, pin):
        self.edges += 1

    def takeEdges(self):
        state = disable_irq()
        e = self.edges
        self.edges = 0
        enable_irq(state)
        return e