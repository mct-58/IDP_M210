# TOF CHECK - the front distance sensor through the ToF class. Ctrl+C to stop.
# Once a second: how many new readings arrived, and the latest distance
# (after TOF_FRONT_OFFSET_MM) or "out of range".
# - Expect roughly 25-35 new readings per second. Far fewer means the
#   non-blocking read isn't working and the loop is being held up.
# - Wave a hand in front of the sensor: the distance must change.
# - Hold a ruler: reading vs true distance gives TOF_FRONT_OFFSET_MM.
# - Park at a bay with a block at the far end, then with the bay empty and blocks in
#   both neighbours: ENTRANCE_DETECT_MM must sit between those two readings.
# - If building the sensor fails, check its wiring and that TOF_FRONT_BUS and the
#   pins match (I2C0: GP8/9, I2C1: GP10/11).

from utime import sleep_ms, ticks_ms, ticks_diff
import config
from hardware.tof import ToF

print("Building FRONT sensor (bus", config.TOF_FRONT_BUS, " SDA", config.TOF_FRONT_SDA_PIN,
      " SCL", config.TOF_FRONT_SCL_PIN, ")...")
try:
    front = ToF(config.TOF_FRONT_BUS, config.TOF_FRONT_SDA_PIN, config.TOF_FRONT_SCL_PIN, config.TOF_FRONT_OFFSET_MM)
except Exception as e:
    raise SystemExit("FRONT FAILED - not wired, or bus/pins don't match: " + str(e))
print("FRONT OK")

count = 0
lastPrint = ticks_ms()
try:
    while True:
        now = ticks_ms()
        if front.update():
            count += 1
        if ticks_diff(now, lastPrint) >= 1000:
            if front.latestReading is None:
                reading = "out of range"
            else:
                reading = str(front.latestReading) + " mm"
            print("FRONT %2d/s  %s" % (count, reading))
            count = 0
            lastPrint = now
        sleep_ms(config.LOOP_PERIOD_MS)
except KeyboardInterrupt:
    print("Stopped")
