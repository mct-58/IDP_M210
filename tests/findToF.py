# FIND THE ToF - works out which pins the VL53L0X is actually wired to.
# 1. Tries the bus/pins in config (TOF_FRONT_*) with a normal I2C scan.
# 2. Tries EVERY pair of pins not used by anything else in config, in both orders
#    (so SDA/SCL swapped is found too), using software I2C, which works on any pins.
#    A pair counts only if the device at 0x29 returns the VL53L0X ID (0xEE from
#    register 0xC0), so floating pins can't give a false hit.
# Then prints exactly what to put in config, or says the wiring has to change.
# Pins used by other parts (motors, LEDs, ...) are never touched.

from machine import Pin, I2C, SoftI2C
import config

TOF_ADDRESS = 0x29
ID_REGISTER = 0xC0
ID_VALUE = 0xEE
# RP2040 I2C pins repeat every 4 GPIOs (GP23-25 and 29 are not on the header)
I2C0_SDA, I2C0_SCL = (0, 4, 8, 12, 16, 20, 28), (1, 5, 9, 13, 17, 21)
I2C1_SDA, I2C1_SCL = (2, 6, 10, 14, 18, 22, 26), (3, 7, 11, 15, 19, 27)
PICO_GPIO = list(range(23)) + [26, 27, 28]       # 23-25 and 29 are internal


def isVl53(i2c):
    try:
        return i2c.readfrom_mem(TOF_ADDRESS, ID_REGISTER, 1)[0] == ID_VALUE
    except OSError:
        return False


def hardwareBus(sda, scl):
    if sda in I2C0_SDA and scl in I2C0_SCL:
        return 0
    if sda in I2C1_SDA and scl in I2C1_SCL:
        return 1
    return None


# ---------------------------------------------------------- 1. config pins ---
print('1. Config: bus %d  SDA %d  SCL %d' % (config.TOF_FRONT_BUS, config.TOF_FRONT_SDA_PIN, config.TOF_FRONT_SCL_PIN))
try:
    bus = I2C(config.TOF_FRONT_BUS, sda=Pin(config.TOF_FRONT_SDA_PIN), scl=Pin(config.TOF_FRONT_SCL_PIN), freq=100000)
    found = bus.scan()
    print('   addresses answering:', [hex(a) for a in found] if found else 'none')
    if TOF_ADDRESS in found and isVl53(bus):
        print('   VL53L0X FOUND on the config pins - wiring and config are right.')
        print('   If checkToF still fails, the problem is in the driver setup, not the wiring.')
except Exception as e:
    print('   could not open the bus:', repr(e))

# ----------------------------------------------------------- 2. pin sweep ----
used = {}
for name in dir(config):
    if name.endswith('_PIN') and not name.startswith('TOF_FRONT'):
        value = getattr(config, name)
        if isinstance(value, int):
            used[value] = name
candidates = [p for p in PICO_GPIO if p not in used]
print()
print('2. Sweeping pins not used in config:', candidates)
print('   (skipping', ', '.join('%d=%s' % (p, used[p]) for p in sorted(used)), ')')

hits = []
for sda in candidates:
    for scl in candidates:
        if sda == scl:
            continue
        try:
            i2c = SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=100000, timeout=2000)
            if isVl53(i2c):
                hits.append((sda, scl))
                print('   VL53L0X answers with SDA = GP%d, SCL = GP%d' % (sda, scl))
        except Exception:
            pass
        Pin(sda, Pin.IN)                  # leave both pins as harmless inputs
        Pin(scl, Pin.IN)

# -------------------------------------------------------------- verdict ------
print()
if not hits:
    print('RESULT: no VL53L0X on any free pin pair.')
    print('Check power and ground at the sensor (3.3 V across VIN/GND), and that the plug is seated.')
    print('Also check it is not wired to a pin listed as used above.')
else:
    for sda, scl in hits:
        bus = hardwareBus(sda, scl)
        if (sda, scl) == (config.TOF_FRONT_SCL_PIN, config.TOF_FRONT_SDA_PIN):
            print('RESULT: SDA and SCL wires are SWAPPED (sensor SDA is on GP%d, SCL on GP%d).' % (sda, scl))
            print('Swap the two wires back - no config change needed.')
        elif bus is None:
            print('RESULT: sensor is on SDA GP%d / SCL GP%d, but that is NOT a hardware I2C pair.' % (sda, scl))
            print('Rewire it to the config pins: SDA GP%d, SCL GP%d.' % (config.TOF_FRONT_SDA_PIN, config.TOF_FRONT_SCL_PIN))
        else:
            print('RESULT: put this in config.py:')
            print('    TOF_FRONT_BUS = %d' % bus)
            print('    TOF_FRONT_SDA_PIN = %d' % sda)
            print('    TOF_FRONT_SCL_PIN = %d' % scl)
