from utime import ticks_diff
from runLog import log

PACKAGE_STEPS = ('pickup', 'unload', 'grip', 'lift', 'lower', 'release', 'liftRack')
def _extra(step, i):
    # optional extra values on a step tuple: None if the step doesn't carry them
    return step[i] if len(step) > i else None


ENTRY_STEPS = ('approach', 'toBox', 'toEnd')     # driving into a stub: the wheel commands are recorded so
                                                 # the Mission can retrace the same path backwards to get out

class Runner:
    def __init__(self, route, follower, detector, turn, lineEndMs, packageHandler, entranceDetector,
     grippingDetector, poleVote, magnetReadMs, greenDetector, greenTimeoutMs, 
     approachSpeedFrac=0.5, checkWindowMs=200, logSteps=False, approachEndCreepMs=0,
     approachFastFrac=None, approachSlowMm=0):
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
        # approach drives at approachFastFrac until the ToF sees anything within approachSlowMm,
        # then at approachSpeedFrac for the accurate stop (None = always approachSpeedFrac)
        self.approachFastFrac = approachFastFrac
        self.approachSlowMm = approachSlowMm
        self.approachSlow = False
        self.entryPath = []           # [[left, right, ms], ...] commanded while driving into the stub
        self.lastCmd = None           # last wheel command of an entry step, and when it was given
        self.lastCmdAt = None
        self.retraceIndex = 0
        self.retraceStart = None
        self.followLostAt = None      # follow: when both inner sensors went off (for the log)
        self.followLostLogged = False
        self.lastFront = None         # front ToF reading when approach stopped (for the log)
        self.logSteps = logSteps
        self.runStart = None

    def start(self, now):
        self.runStart = now
        self._beginStep(now)

    def _beginStep(self, now):
        if self.logSteps:
            step = self.route[self.stepIndex]
            if step[0] == 'retrace':
                shown = "('retrace', %d segments, %d ms)" % (len(step[1]), sum(seg[2] for seg in step[1]))
            else:
                shown = str(step)
            log('%7d ms  step %d start %s' % (ticks_diff(now, self.runStart), self.stepIndex, shown))
        self.stepStart = now
        self.junctionCount = 0
        self.lostSince = None
        self.endCreepStart = None
        self.approachSlow = self.approachFastFrac is None
        self.followLostAt = None
        self.followLostLogged = False
        self.follower.reset()
        self.detector.reset()
        self.entranceDetector.reset()
        self.grippingDetector.reset()
        self.poleVote.reset()
    
        step = self.route[self.stepIndex]
        if step[0] in ENTRY_STEPS:
            self.entryPath = []
        if step[0] == 'retrace':
            self.retraceIndex = 0
            self.retraceStart = now
        if step[0] == 'turn':
            self.turn.start(step[1], now, 'junction', _extra(step, 2), None, _extra(step, 3))
        if step[0] == 'spin':
            self.turn.start(step[1], now, 'spin', None, None, _extra(step, 3))
        if step[0] == 'pivot':
            self.turn.start(step[1], now, 'pivot', None, _extra(step, 2), _extra(step, 3))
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
                extra += ' polarity=%s votes N%d S%d none%d' % (self.polarity, self.poleVote.northReadings,
                                                               self.poleVote.southReadings, self.poleVote.noReadings)
            if step[0] == 'approach' and self.objectOutcome == 'block':
                extra += ' tof=' + str(self.lastFront)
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

    def _endPiece(self, now, why):
        # finish the route here: the steps after this one (grip, identify) are pointless
        if self.logSteps:
            log('%7d ms  step %d done in %d ms outcome=%s entryMs=%s - %s' % (ticks_diff(now, self.runStart), self.stepIndex,
                ticks_diff(now, self.stepStart), self.objectOutcome, self.entryMs, why))
        self.finished = True

    def update(self, ol, il, ir, orr, now, frontNew=False, frontDistance=None, magnetReading=None, irEdges=0):
        # the last entry-step command ran from lastCmdAt until now: add it to the path
        if self.lastCmd is not None:
            dt = ticks_diff(now, self.lastCmdAt)
            l, r = self.lastCmd
            if dt > 0 and (l != 0 or r != 0):
                if self.entryPath and self.entryPath[-1][0] == l and self.entryPath[-1][1] == r:
                    self.entryPath[-1][2] += dt
                else:
                    self.entryPath.append([l, r, dt])
            self.lastCmd = None
        recording = not self.finished and self.route[self.stepIndex][0] in ENTRY_STEPS
        speeds = self._update(ol, il, ir, orr, now, frontNew, frontDistance, magnetReading, irEdges)
        if recording:
            self.lastCmd = speeds
            self.lastCmdAt = now
        return speeds

    def _update(self, ol, il, ir, orr, now, frontNew, frontDistance, magnetReading, irEdges):

        if self.finished:
            self.packageCommand = None
            return (0,0)

        self.packageCommand = None
        step = self.route[self.stepIndex]

        if step[0] == 'follow':
            speeds = self.follower.update(il, ir)
            if _extra(step, 3):           # ('follow', n, side, speed): this follow at its own speed (the ramp)
                scale = _extra(step, 3) / self.follower.baseSpeed
                speeds = (speeds[0] * scale, speeds[1] * scale)
            if self.logSteps:
                if not il and not ir:
                    if self.followLostAt is None:
                        self.followLostAt = now
                    elif not self.followLostLogged and ticks_diff(now, self.followLostAt) >= 200:
                        log('%7d ms    line lost (both inner sensors off)' % ticks_diff(now, self.runStart))
                        self.followLostLogged = True
                else:
                    if self.followLostLogged:
                        log('%7d ms    line found again after %d ms' % (ticks_diff(now, self.runStart), ticks_diff(now, self.followLostAt)))
                    self.followLostAt = None
                    self.followLostLogged = False
            j = self.detector.update(ol, orr, now)
            if j is not None:
                counted = j == step[2] or step[2] == 'any'
                if counted:
                    self.junctionCount += 1
                if self.logSteps:
                    log('%7d ms    junction %s %s (%d/%d)' % (ticks_diff(now, self.runStart), j,
                        'counted' if counted else 'ignored, want ' + step[2], self.junctionCount, step[1]))
                if counted and self.junctionCount == step[1]:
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

        if step[0] == 'rotate':
            # ('rotate', direction, ms): turn on the spot at turn speed for ms - no line needed
            if ticks_diff(now, self.stepStart) >= step[2]:
                self._nextStep(now)
                return (0, 0)
            speed = self.turn.turnSpeed
            if step[1] == 'left':
                return (-speed, speed)
            return (speed, -speed)

        if step[0] == 'drive':
            if ticks_diff(now, self.stepStart) >= step[1]:
                self._nextStep(now)
                return (0,0)
            return (step[2], step[2])

        if step[0] == 'followFor':
            # ('followFor', ms, speed): follow the line for ms at speed, no junction counting (the ramp climb)
            if ticks_diff(now, self.stepStart) >= step[1]:
                self._nextStep(now)
                return (0, 0)
            speeds = self.follower.update(il, ir)
            scale = step[2] / self.follower.baseSpeed
            return (speeds[0] * scale, speeds[1] * scale)

        if step[0] == 'retrace':
            # ('retrace', ((left, right, ms), ...)): play the segments in order (the Mission
            # gives them already reversed and negated), each for its ms
            segments = step[1]
            while self.retraceIndex < len(segments) and ticks_diff(now, self.retraceStart) >= segments[self.retraceIndex][2]:
                self.retraceStart += segments[self.retraceIndex][2]
                self.retraceIndex += 1
            if self.retraceIndex >= len(segments):
                self._nextStep(now)
                return (0, 0)
            return (segments[self.retraceIndex][0], segments[self.retraceIndex][1])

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
            if not self.approachSlow and frontNew and frontDistance is not None and frontDistance <= self.approachSlowMm:
                self.approachSlow = True
                if self.logSteps:
                    log('%7d ms    slowing down: tof=%d' % (ticks_diff(now, self.runStart), frontDistance))
            frac = self.approachSpeedFrac if self.approachSlow else self.approachFastFrac
            speed = self.follower.baseSpeed * self.approachSpeedFrac      # creep and exit speeds stay slow
            block = self.grippingDetector.update(frontNew, frontDistance)
            if block:
                self.lastFront = frontDistance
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
                    self._endPiece(now, 'nothing found - rest of the piece skipped')
                    return (0,0)
                return (speed, speed)
            if il or ir:
                self.lostSince = None
                templ, tempr = self.follower.update(il, ir)
                return (templ * frac, tempr * frac)
            if self.lostSince is None:
                self.lostSince = now
            if ticks_diff(now, self.lostSince) >= self.lineEndMs:
                if self.approachEndCreepMs > 0:
                    self.endCreepStart = now
                    if self.logSteps:
                        log('%7d ms    line ended after %d ms - creeping %d ms' % (ticks_diff(now, self.runStart),
                            ticks_diff(self.lostSince, self.stepStart), self.approachEndCreepMs))
                    return (speed, speed)
                self.objectOutcome = 'empty'
                self.entryMs = ticks_diff(self.lostSince, self.stepStart)
                self.entrySpeed = speed
                self._endPiece(now, 'nothing found - rest of the piece skipped')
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