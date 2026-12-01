from utime import ticks_diff
from runLog import log

PACKAGE_STEPS = ('pickup', 'unload', 'grip', 'lift', 'lower', 'release', 'liftRack')

class Runner:
    def __init__(self, route, follower, detector, turn, lineEndMs, packageHandler, entranceDetector,
     grippingDetector, poleVote, magnetReadMs, greenDetector, greenTimeoutMs, 
     approachSpeedFrac=0.5, checkWindowMs=200, logSteps=False, approachEndCreepMs=0):
        self.route = route
        self.follower = follower
        self.detector = detector
        self.turn = turn
        self.packageHandler = packageHandler
        self.entranceDetector = entranceDetector
        self.grippingDetector = grippingDetector
        self.poleVote = poleVote
        self.greenDetector = greenDetector
        self.magnetReadMs = magnetReadMs
        self.lineEndMs = lineEndMs
        self.entryMs = 0
        self.entrySpeed = None
        self.greenTimeoutMs = greenTimeoutMs
        self.stepIndex = 0
        self.stepStart = None
        self.junctionCount = 0
        self.lostSince = None
        self.polarity = None
        self.finished = False
        self.failed = None            # why the route stopped early (turn timeout, unknown step), else None
        self.packageCommand = None
        self.objectOutcome = None
        self.checkWindowMs = checkWindowMs
        self.approachSpeedFrac = approachSpeedFrac
        self.approachEndCreepMs = approachEndCreepMs   # approach: keep going straight this long after the line ends
        self.endCreepStart = None
        self.logSteps = logSteps
        self.runStart = None

    def start(self, now):
        self.runStart = now
        self._beginStep(now)

    def _beginStep(self, now):
        if self.logSteps:
            log('%7d ms  step %d start %s' % (ticks_diff(now, self.runStart), self.stepIndex, self.route[self.stepIndex]))
        self.stepStart = now
        self.junctionCount = 0
        self.lostSince = None
        self.endCreepStart = None
        self.follower.reset()
        self.detector.reset()
        self.entranceDetector.reset()
        self.grippingDetector.reset()
        self.poleVote.reset()
    
        step = self.route[self.stepIndex]
        if step[0] == 'turn':
            self.turn.start(step[1], now, 'junction')
        if step[0] == 'spin':
            self.turn.start(step[1], now, 'spin')
        if step[0] == 'pivot':
            self.turn.start(step[1], now, 'pivot')
        if step[0] in PACKAGE_STEPS:
            if self.packageHandler is None:
                raise RuntimeError('pickup and unload steps require a package handler')
            self.packageHandler.start(step[0], now)
        if step[0] == 'check' or (step[0] == 'approach'):
            self.objectOutcome = None
        if step[0] == 'identify':
            self.polarity = None
        if step[0] == 'waitGreen':
            self.greenDetector.reset()

    def _nextStep(self, now):
        if self.logSteps:
            step = self.route[self.stepIndex]
            extra = ''
            if step[0] in ('check', 'approach'):
                extra += ' outcome=' + str(self.objectOutcome)
            if step[0] == 'identify':
                extra += ' polarity=' + str(self.polarity)
            if step[0] in ('approach', 'toEnd', 'toBox'):
                extra += ' entryMs=' + str(self.entryMs) + ' entrySpeed=' + str(self.entrySpeed)
            log('%7d ms  step %d done in %d ms%s' % (ticks_diff(now, self.runStart), self.stepIndex, ticks_diff(now, self.stepStart), extra))

        self.stepIndex += 1
        if self.stepIndex >= len(self.route):
            self.finished = True
            if self.logSteps:
                log('%7d ms  route complete' % ticks_diff(now, self.runStart))
        else:
            self._beginStep(now)

    def update(self, ol, il, ir, orr, now, frontNew=False, frontDistance=None, magnetReading=None, irEdges=0):

        if self.finished:
            self.packageCommand = None
            return (0,0)

        self.packageCommand = None
        step = self.route[self.stepIndex]

        if step[0] == 'follow':
            speeds = self.follower.update(il, ir)
            j = self.detector.update(ol, orr, now)
            if j is not None and (j == step[2] or step[2] == 'any'):
                self.junctionCount += 1
                if self.junctionCount == step[1]:
                    self._nextStep(now)
            return speeds

        if step[0] == 'turn' or step[0] == 'spin' or step[0] == 'pivot':
            status, l, r = self.turn.update(il, ir, now)
            if status =='done':
                self._nextStep(now)
            elif status == 'timeout':
                self.finished = True
                self.failed = 'turn timeout in step %d %s' % (self.stepIndex, step)
            return (l, r)

        if step[0] == 'toBox':
            if il + ir + ol + orr >= 3:        # True counts as 1, so this counts sensors on the line
                self.entryMs = ticks_diff(now, self.stepStart)
                self.entrySpeed = self.follower.baseSpeed
                self._nextStep(now)
                return (0, 0)
            return self.follower.update(il, ir)

        if step[0] == 'toEnd':
            if il or ir:
                self.lostSince = None
                return self.follower.update(il, ir)
            if self.lostSince is None:
                self.lostSince = now
            if ticks_diff(now, self.lostSince) >= self.lineEndMs:
                self.entryMs = ticks_diff(self.lostSince, self.stepStart)
                self.entrySpeed = self.follower.baseSpeed
                self._nextStep(now)
            return (0,0)

        if step[0] == 'wait':
            if ticks_diff(now, self.stepStart) >= step[1]:
                self._nextStep(now)
            return (0,0)

        if step[0] == 'drive':
            if ticks_diff(now, self.stepStart) >= step[1]:
                self._nextStep(now)
                return (0,0)
            return (step[2], step[2])

        if step[0] in PACKAGE_STEPS:
            status, self.packageCommand = self.packageHandler.update(now)
            if status == 'done':
                if step[0] in  ('unload', 'release'):
                    self.polarity = None
                self._nextStep(now)
            elif status != 'running':
                raise RuntimeError('package handler is not active for the current route step')
            return (0, 0)

        if step[0] == 'check':
            block = self.entranceDetector.update(frontNew, frontDistance)
            if block:
                self.objectOutcome = 'block'
                self._nextStep(now)
                return (0,0)
            if ticks_diff(now, self.stepStart) >= self.checkWindowMs:
                self.objectOutcome = 'empty'
                self._nextStep(now)
                return (0,0)
            return (0,0)

        if step[0] == 'approach':
            speed = self.follower.baseSpeed * self.approachSpeedFrac
            block = self.grippingDetector.update(frontNew, frontDistance)
            if block:
                self.objectOutcome = 'block'
                if self.endCreepStart is None:
                    self.entryMs = ticks_diff(now, self.stepStart)
                else:     # moving time = up to the line end + the creep so far (not the stopped wait)
                    self.entryMs = ticks_diff(self.lostSince, self.stepStart) + ticks_diff(now, self.endCreepStart)
                self.entrySpeed = speed
                self._nextStep(now)
                return (0,0)
            if self.endCreepStart is not None:
                # past the end of the line: straight on, ToF still watching, until the creep is used up
                if ticks_diff(now, self.endCreepStart) >= self.approachEndCreepMs:
                    self.objectOutcome = 'empty'
                    self.entryMs = ticks_diff(self.lostSince, self.stepStart) + self.approachEndCreepMs
                    self.entrySpeed = speed
                    self._nextStep(now)
                    return (0,0)
                return (speed, speed)
            if il or ir:
                self.lostSince = None
                templ, tempr = self.follower.update(il, ir)
                return (templ * self.approachSpeedFrac, tempr * self.approachSpeedFrac)
            if self.lostSince is None:
                self.lostSince = now
            if ticks_diff(now, self.lostSince) >= self.lineEndMs:
                if self.approachEndCreepMs > 0:
                    self.endCreepStart = now
                    return (speed, speed)
                self.objectOutcome = 'empty'
                self.entryMs = ticks_diff(self.lostSince, self.stepStart)
                self.entrySpeed = speed
                self._nextStep(now)
            return (0,0)

        if step[0] == 'identify':
            if ticks_diff(now, self.stepStart) <= self.magnetReadMs:
                self.poleVote.add(magnetReading)
                return (0,0)
            self.polarity = self.poleVote.result()
            self._nextStep(now)
            return (0,0)

        if step[0] == 'waitGreen':
            if self.greenDetector.update(irEdges, now):
                self._nextStep(now)
                return (0,0)
            if ticks_diff(now, self.stepStart) >= self.greenTimeoutMs:
                log('no green seen - going anyway')
                self._nextStep(now)
                return(0,0)
            return (0,0)

        self.finished = True
        self.failed = 'unknown step %d %s' % (self.stepIndex, step)
        return (0,0)