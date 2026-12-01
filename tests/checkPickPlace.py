# PICK + PLACE CHECK - off the arena: grip a block, lift it, hold, lower it, let go.
# Uses the config angles (GRIP_OPEN/CLOSED_ANGLE, LIFT_DOWN/UP_ANGLE).
# Safety: like checkGripper / checkLifter it starts at rest (open + down) and after
# that only RAMPS, 1 degree every RAMP_STEP_MS - never a full-speed jump.
# It refuses to move at all if a config angle is outside its MIN/MAX limits.
# One cycle per run (run it again to repeat). No typing needed: a countdown gives you
# time to put the block between the jaws (MicroPico doesn't send an empty Enter).
# Ctrl+C at any point: the lift ramps down FIRST (block back on the ground, not
# dropped), then the jaws open, then both signals go off.
#
# Before running: robot on the bench, prop it up if the lift can't reach full down
# without touching. The robot does not drive.

from utime import sleep_ms
import config
from hardware.servoClass import Servo

RAMP_STEP_MS = 40          # 1 degree per 40 ms = 25 degrees/s; raise it to go slower
HOLD_UP_MS = 3000          # how long to hold the block up
SETTLE_MS = 500            # pause between grip and lift, and between lower and release
PLACE_BLOCK_S = 5          # countdown to put the block between the jaws

problems = []
for name, value, low, high in (('GRIP_OPEN_ANGLE', config.GRIP_OPEN_ANGLE, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE),
                               ('GRIP_CLOSED_ANGLE', config.GRIP_CLOSED_ANGLE, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE),
                               ('LIFT_DOWN_ANGLE', config.LIFT_DOWN_ANGLE, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE),
                               ('LIFT_UP_ANGLE', config.LIFT_UP_ANGLE, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE)):
    print('%-18s %3d   (limits %d-%d)' % (name, value, low, high))
    if value < low or value > high:
        problems.append(name)


class Ramped:
    def __init__(self, name, pin, low, high, start):
        self.name = name
        self.servo = Servo(pin, low, high)
        self.angle = start
        self.servo.setAngle(start)

    def rampTo(self, target):
        print('   %s -> %d' % (self.name, target))
        step = 1 if target > self.angle else -1
        while self.angle != target:
            self.angle += step
            self.servo.setAngle(self.angle)
            sleep_ms(RAMP_STEP_MS)

    def off(self):
        self.servo.off()


if problems:
    print('NOT MOVING: %s outside the limits - fix config first.' % ', '.join(problems))
else:
    print('Holding open + down in 3 s - Ctrl+C now if the jaws are NOT open and the lift NOT down')
    sleep_ms(3000)
    grip = Ramped('grip', config.GRIP_SERVO_PIN, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE, config.GRIP_OPEN_ANGLE)
    lift = Ramped('lift', config.LIFT_SERVO_PIN, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE, config.LIFT_DOWN_ANGLE)
    try:
        print('Put a block between the jaws - gripping in:')
        for s in range(PLACE_BLOCK_S, 0, -1):
            print('   ', s)
            sleep_ms(1000)
        print('GRIP')
        grip.rampTo(config.GRIP_CLOSED_ANGLE)
        sleep_ms(SETTLE_MS)
        print('LIFT')
        lift.rampTo(config.LIFT_UP_ANGLE)
        print('HOLD %d ms - block must be clear of the ground and not slipping' % HOLD_UP_MS)
        sleep_ms(HOLD_UP_MS)
        print('LOWER')
        lift.rampTo(config.LIFT_DOWN_ANGLE)
        sleep_ms(SETTLE_MS)
        print('RELEASE')
        grip.rampTo(config.GRIP_OPEN_ANGLE)
        print('Done - block should be back on the ground, jaws open. Run again to repeat.')
    finally:
        print('Back to rest: lift down first, then jaws open')
        lift.rampTo(config.LIFT_DOWN_ANGLE)
        grip.rampTo(config.GRIP_OPEN_ANGLE)
        grip.off()
        lift.off()
        print('Servo signals off')
