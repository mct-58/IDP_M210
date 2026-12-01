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
# (no SystemExit here: MicroPython swallows its message and just soft-reboots)
try:
    front = ToF(config.TOF_FRONT_BUS, config.TOF_FRONT_SDA_PIN, config.TOF_FRONT_SCL_PIN, config.TOF_FRONT_OFFSET_MM)
    print("FRONT OK")
except Exception as e:
    front = None
    print("FRONT FAILED - not wired, or bus/pins don't match:")
    print("   ", repr(e))
    print("OSError 19 (ENODEV) or 5 (EIO) = nothing answering on the bus: check SDA/SCL swapped,")
    print("power/ground, the plug, and that the pins match TOF_FRONT_BUS.")

count = 0
lastPrint = ticks_ms()
try:
    while front is not None:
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
