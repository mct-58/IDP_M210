# PICK + PLACE CHECK - off the arena, BOTH layers, one after the other, exactly as the
# Mission does them:
#   1. LOWER RACK : lift to LIFT_RACK_ANGLE, grip there, hold (= carrying height),
#                   lower, release
#   2. UPPER DECK : lift down, grip, lift to LIFT_UP_ANGLE, hold (= carrying height),
#                   lower, release
# Compare the two: does the jaw meet the block in the right place at each height, does
# the block stay put while held, and is it carried no more than 30 mm off the ground?
#
# Safety: starts at rest (open + down) and after that only RAMPS, 1 degree every
# RAMP_STEP_MS - never a full-speed jump. Refuses to move if a config angle is outside
# its MIN/MAX limits. Ctrl+C at any point: the lift ramps down FIRST (block back on
# the ground, not dropped), then the jaws open, then both signals go off.
# No typing needed: a countdown before each grip gives you time to hold the block in
# the jaws (MicroPico doesn't send an empty Enter).
#
# Before running: robot on the bench, prop it up if the lift can't reach full down
# without touching. The robot does not drive.

from utime import sleep_ms
import config
from hardware.servoClass import Servo

RAMP_STEP_MS = 40          # 1 degree per 40 ms = 25 degrees/s; raise it to go slower
HOLD_UP_MS = 3000          # how long to hold the block at carrying height
SETTLE_MS = 500            # pause between grip and moving the lift, and between lower and release
PLACE_BLOCK_S = 5          # countdown to put the block between the jaws
BETWEEN_S = 3              # pause between the two layers

problems = []
for name, value, low, high in (('GRIP_OPEN_ANGLE', config.GRIP_OPEN_ANGLE, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE),
                               ('GRIP_CLOSED_ANGLE', config.GRIP_CLOSED_ANGLE, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE),
                               ('LIFT_DOWN_ANGLE', config.LIFT_DOWN_ANGLE, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE),
                               ('LIFT_UP_ANGLE', config.LIFT_UP_ANGLE, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE),
                               ('LIFT_RACK_ANGLE', config.LIFT_RACK_ANGLE, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE)):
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


def countdown(message, seconds):
    print(message)
    for s in range(seconds, 0, -1):
        print('   ', s)
        sleep_ms(1000)


def gripHoldPlace(grip, lift, carryAngle, carryName):
    # grip at the lift's current height, move to carrying height, hold, put down, open
    countdown('Hold a block between the jaws at THIS height - gripping in:', PLACE_BLOCK_S)
    print('GRIP')
    grip.rampTo(config.GRIP_CLOSED_ANGLE)
    sleep_ms(SETTLE_MS)
    if lift.angle != carryAngle:
        print('LIFT to', carryName)
        lift.rampTo(carryAngle)
    print('HOLD %d ms at %s (%d) - block not slipping, <= 30 mm off the ground'
          % (HOLD_UP_MS, carryName, carryAngle))
    sleep_ms(HOLD_UP_MS)
    print('LOWER')
    lift.rampTo(config.LIFT_DOWN_ANGLE)
    sleep_ms(SETTLE_MS)
    print('RELEASE')
    grip.rampTo(config.GRIP_OPEN_ANGLE)


if problems:
    print('NOT MOVING: %s outside the limits - fix config first.' % ', '.join(problems))
else:
    print('Holding open + down in 3 s - Ctrl+C now if the jaws are NOT open and the lift NOT down')
    sleep_ms(3000)
    grip = Ramped('grip', config.GRIP_SERVO_PIN, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE, config.GRIP_OPEN_ANGLE)
    lift = Ramped('lift', config.LIFT_SERVO_PIN, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE, config.LIFT_DOWN_ANGLE)
    try:
        print()
        print('=== 1. LOWER RACK: raise to rack height, grip there, carry there ===')
        print('RAISE to LIFT_RACK_ANGLE (jaws open)')
        lift.rampTo(config.LIFT_RACK_ANGLE)
        gripHoldPlace(grip, lift, config.LIFT_RACK_ANGLE, 'LIFT_RACK_ANGLE')

        print()
        countdown('=== 2. UPPER DECK: grip with the lift down, then lift === starting in:', BETWEEN_S)
        gripHoldPlace(grip, lift, config.LIFT_UP_ANGLE, 'LIFT_UP_ANGLE')
        print()
        print('Done - block back on the ground, jaws open. Run again to repeat.')
    finally:
        print('Back to rest: lift down first, then jaws open')
        lift.rampTo(config.LIFT_DOWN_ANGLE)
        grip.rampTo(config.GRIP_OPEN_ANGLE)
        grip.off()
        lift.off()
        print('Servo signals off')
