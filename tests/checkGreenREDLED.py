# RED + GREEN LED CHECK - turns both LEDs on and keeps them on. Ctrl+C turns them off.
# - Both lit: pins and wiring are right.
# - One not lit: check its wiring and opto-isolator, and that its pin in config
#   (RED_LED_PIN / GREEN_LED_PIN) matches where it is actually wired.
# - A different LED lights (e.g. an amber): the LED pins are swapped in config.
# - Lit before the script starts, off while it runs: flip LED_ON_VALUE.

from utime import sleep_ms
import config
from hardware.ledClass import LED

red = LED(config.RED_LED_PIN, config.LED_ON_VALUE)
green = LED(config.GREEN_LED_PIN, config.LED_ON_VALUE)
red.on()
green.on()
print('RED ON (pin %s)  GREEN ON (pin %s)  LED_ON_VALUE %d - Ctrl+C to stop'
      % (config.RED_LED_PIN, config.GREEN_LED_PIN, config.LED_ON_VALUE))
try:
    while True:
        sleep_ms(1000)
except KeyboardInterrupt:
    red.off()
    green.off()
    print('Stopped, red and green LEDs off')