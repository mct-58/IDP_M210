# GRIPPER CHECK - moves ONLY the gripper, slowly, under your control.
# Safety: a servo has no position feedback - the FIRST pulse sends it to that angle at
# full speed from wherever it is. So this script starts at the REST angle (open
# = GRIP_OPEN_ANGLE), which is where these check scripts leave it; after that it only
# ever RAMPS (1 degree every RAMP_STEP_MS), never jumps. On quit or Ctrl+C it ramps
# back to rest, then turns the signal off.
# Before running: nothing in the jaws; hold a block in by hand only once you trust the angles.
#
# Commands (type, then Enter):
#   a number, e.g. 65    ramp to that angle (kept inside GRIP_MIN/MAX_ANGLE)
#   + / -                nudge 1 degree      ++ / --   nudge 5 degrees
#   o                    ramp to GRIP_OPEN_ANGLE (config)
#   c                    ramp to GRIP_CLOSED_ANGLE (config)
#   q                    ramp back to rest, signal off, quit
# Listen while you nudge: buzzing while still = pushing against a hard stop -> back off
# a few degrees, and put the angle that DIDN'T buzz in config.

from utime import sleep_ms
import config
from hardware.servoClass import Servo

RAMP_STEP_MS = 40          # 1 degree per 40 ms = 25 degrees/s; raise it to go slower
LOW = config.GRIP_MIN_ANGLE
HIGH = config.GRIP_MAX_ANGLE
REST = min(max(config.GRIP_OPEN_ANGLE, LOW), HIGH)
TARGETS = {'o': ('GRIP_OPEN_ANGLE', config.GRIP_OPEN_ANGLE), 'c': ('GRIP_CLOSED_ANGLE', config.GRIP_CLOSED_ANGLE)}

servo = Servo(config.GRIP_SERVO_PIN, LOW, HIGH)
angle = REST


def clamp(a):
    return min(max(a, LOW), HIGH)


def rampTo(target):
    global angle
    target = clamp(target)
    step = 1 if target > angle else -1
    while angle != target:
        angle += step
        servo.setAngle(angle)
        sleep_ms(RAMP_STEP_MS)
    print('   at', angle)


print('GRIPPER  pin %d  limits %d-%d  GRIP_OPEN_ANGLE %d  GRIP_CLOSED_ANGLE %d  rest %d'
      % (config.GRIP_SERVO_PIN, LOW, HIGH, config.GRIP_OPEN_ANGLE, config.GRIP_CLOSED_ANGLE, REST))
for name, value in TARGETS.values():
    if clamp(value) != value:
        print('WARNING: %s = %d is outside %d-%d and is clamped to %d' % (name, value, LOW, HIGH, clamp(value)))
if REST != config.GRIP_OPEN_ANGLE:
    print('WARNING: GRIP_OPEN_ANGLE = %d is outside the limits, resting at %d instead' % (config.GRIP_OPEN_ANGLE, REST))
print('Holding at rest (%d) in 3 s - Ctrl+C now if the gripper is NOT at rest' % REST)
sleep_ms(3000)
servo.setAngle(REST)

try:
    while True:
        cmd = input('gripper at %d > ' % angle).strip().lower()
        if cmd == 'q':
            break
        elif cmd in ('+', '-', '++', '--'):
            rampTo(angle + (1 if cmd[0] == '+' else -1) * (5 if len(cmd) == 2 else 1))
        elif cmd in TARGETS:
            name, value = TARGETS[cmd]
            print('   ramping to', name)
            rampTo(value)
        else:
            try:
                rampTo(int(cmd))
            except ValueError:
                print('   ? use a number, + - ++ --, o, c or q')
finally:
    print('Ramping back to rest (%d)' % REST)
    rampTo(REST)
    servo.off()
    print('GRIPPER signal off')
