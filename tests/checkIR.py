# IR / TRAFFIC LIGHT CHECK - watch the real light. Ctrl+C to stop.
# Put the robot in the start box facing the traffic light.
# Every 100 ms prints how many falling edges the IR receiver produced, and prints
# GREEN when the detector (same settings as a run) would let the robot go.
# - Red light: edges should be 0 every line.
# - Green light: edges appear in bursts about every second, and GREEN should be
#   printed at the second burst.
# - Nothing at all when green: check the receiver is a TSOP4438 (38 kHz), its
#   wiring, IR_RECEIVER_PIN, and that it can see the light.
# - Edges while red, or GREEN too early: raise GREEN_BURSTS_NEEDED.

from utime import sleep_ms, ticks_ms, ticks_diff
import config
from hardware.irReceiverClass import IrReceiver
from behaviour.greenDetector import GreenDetector

ir = IrReceiver(config.IR_RECEIVER_PIN)
detector = GreenDetector(config.GREEN_BURST_GAP_MS, config.GREEN_BURSTS_NEEDED, config.GREEN_MAX_SPAN_MS)

print('pin %d  burst gap %d ms  bursts needed %d  max span %d ms' % (config.IR_RECEIVER_PIN,
      config.GREEN_BURST_GAP_MS, config.GREEN_BURSTS_NEEDED, config.GREEN_MAX_SPAN_MS))
start = ticks_ms()
lastPrint = start
total = 0
wasGreen = False
try:
    while True:
        now = ticks_ms()
        edges = ir.takeEdges()
        total += edges
        green = detector.update(edges, now)
        if green and not wasGreen:
            print('%7d ms  GREEN' % ticks_diff(now, start))
        if ticks_diff(now, lastPrint) >= 100:
            print('%7d ms  edges %d  bursts %d' % (ticks_diff(now, start), total, detector.bursts))
            total = 0
            lastPrint = now
        if green and ticks_diff(now, detector.firstBurst) > 5000:
            detector.reset()               # ready to catch the next green
        wasGreen = green
        sleep_ms(config.LOOP_PERIOD_MS)
except KeyboardInterrupt:
    print('Stopped')