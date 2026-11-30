# LINE SENSOR CHECK - prints all four sensors live. Ctrl+C to stop.
# Slide a piece of the white line under the front of the robot, left to right.
# - Each sensor should show # over the line and . off it, in the order OL IL IR OR
#   (outer left, inner left, inner right, outer right) as you move left to right.
#   If the order is wrong, the LINE_*_PIN numbers in config are swapped.
# - If every sensor shows # off the line and . on it, flip LINE_DETECTED_VALUE.
# - Check every sensor at the robot's real height above the table: a sensor
#   that never changes is unplugged, mis-pinned or mounted too high.

from utime import sleep_ms
import config
from hardware.lineSensorsClass import LineSensors

sensors = LineSensors(config.LINE_OUTER_LEFT_PIN, config.LINE_INNER_LEFT_PIN, config.LINE_INNER_RIGHT_PIN,
                      config.LINE_OUTER_RIGHT_PIN, config.LINE_DETECTED_VALUE)

print('pins OL %d  IL %d  IR %d  OR %d   line value %d' % (config.LINE_OUTER_LEFT_PIN, config.LINE_INNER_LEFT_PIN,
      config.LINE_INNER_RIGHT_PIN, config.LINE_OUTER_RIGHT_PIN, config.LINE_DETECTED_VALUE))
print('OL IL IR OR')
last = None
try:
    while True:
        reading = sensors.read()
        if reading != last:
            print(' '.join('#' if on else '.' for on in reading) + '   ' + str(reading))
            last = reading
        sleep_ms(20)
except KeyboardInterrupt:
    print('Stopped')