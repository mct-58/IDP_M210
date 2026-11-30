from tests.test_lineSensors import last
from utime import ticks_diff

class GreenDetector:
    def __init__(self, burstGapMs, burstsNeeded, maxSpanMs):
        self.burstGapMs = burstGapMs
        self.burstsNeeded = burstsNeeded
        self.maxSpanMs = maxSpanMs
        self.lastEdge = None
        self.bursts = 0
        self.firstBurst = None

    def reset(self):
        self.lastEdge = None
        self.bursts = 0
        self.firstBurst = None

    def update(self, edges, now):
        if edges > 0:
            if self.lastEdge is None or (ticks_diff(now, self.firstBurst) >= self.burstGapMs):
                self.bursts += 1
                if self.bursts == 1:
                    self.firstBurst = now
            self.lastEdge = now
        if self.lastEdge is not None and (ticks_diff(now, self.lastEdge) > self.maxSpanMs) and (self.bursts < self.burstsNeeded):
            self.reset()
        return self.bursts >= self.burstsNeeded 