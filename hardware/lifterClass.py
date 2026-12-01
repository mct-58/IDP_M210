class Lift:
    def __init__(self, servo, upAngle, downAngle, rackAngle):
        self.servo = servo
        self.upAngle = upAngle
        self.downAngle = downAngle
        self.rackAngle = rackAngle      # height of a block sitting in a lower rack

    def lift(self):
        self.servo.setAngle(self.upAngle)

    def lower(self):
        self.servo.setAngle(self.downAngle)

    def rack(self):
        self.servo.setAngle(self.rackAngle)