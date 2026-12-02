from utime import ticks_diff

class Turn:
    def __init__(self, turnSpeed, advanceMs, minMs, timeoutMs, spinMinMs, pivotMinMs=None, searchFrac=1.0):
        self.turnSpeed = turnSpeed
        # fast while the line is being ignored, then rotate at turnSpeed x searchFrac while
        # looking for it, so it stops ON the line instead of sailing past (1.0 = no slow-down)
        self.searchFrac = searchFrac
        self.activeSearchFrac = searchFrac
        self.pivotMinMs = minMs if pivotMinMs is None else pivotMinMs   # pivots (e.g. after reversing out) ignore lines this long
        self.advanceMs = advanceMs
        self.activeAdvanceMs = advanceMs
        self.minMs = minMs
        self.timeoutMs = timeoutMs
        self.spinMinMs = spinMinMs
        self.activeMinMs = 0
        self.direction = None
        self.phase = None
        self.turnStart = None
        self.phaseStart = None
        self.seenOff = False

    def start(self, direction, now, mode, advanceMs=None, minMs=None, searchFrac=None):
        # searchFrac: this move's search speed fraction (None = the normal searchFrac)
        self.activeSearchFrac = self.searchFrac if searchFrac is None else searchFrac
        # advanceMs: this turn's creep before pivoting (None = the normal advanceMs)
        self.activeAdvanceMs = self.advanceMs if advanceMs is None else advanceMs
        self.direction = direction
        self.turnStart = now
        self.phaseStart= now
        self.seenOff = False
        if mode == 'junction':
            self.phase = 'advance'
            self.activeMinMs = self.minMs
        if mode == 'spin':
            self.phase = 'pivot'
            self.activeMinMs = self.spinMinMs
        if mode == 'pivot':
            self.phase = 'pivot'
            self.activeMinMs = self.pivotMinMs if minMs is None else minMs   # minMs: this pivot's own ignore time

    def update(self, il, ir, now):
        if ticks_diff(now, self.turnStart) >= self.timeoutMs:
            self.phase = None
            return ('timeout', 0, 0)
        if self.phase == 'advance':
            if ticks_diff(now, self.phaseStart) >= self.activeAdvanceMs:
                self.phase = 'pivot'
                self.phaseStart = now
            else:
                return ('running', self.turnSpeed, self.turnSpeed)
        if self.phase == 'pivot':
            if not il and not ir:
                self.seenOff = True
            if ticks_diff(now, self.phaseStart) >= self.activeMinMs and il and ir and self.seenOff:
                self.phase = None
                return ('done', 0, 0)
            speed = self.turnSpeed
            if ticks_diff(now, self.phaseStart) >= self.activeMinMs:
                speed = self.turnSpeed * self.activeSearchFrac
            if self.direction == 'left':
                return ('running', -speed, speed)
            return ('running', speed, -speed)

            