# OFF-ROBOT TEST of every behaviour class, the IR / ToF logic and the Runner's steps
# (runs on a laptop, not the Pico):
#     python tests/testBehaviours.py          (from the repo's top folder)
# machine, utime and the VL53L0X driver are replaced by small fakes, so only the
# repo's own logic is tested. Each section feeds a timed sequence of inputs and
# checks the outputs a real run depends on.

import sys
import types

sys.path.insert(0, '.')

# ------------------------------------------------------------ fakes ----------
utime = types.ModuleType('utime')
utime.ticks_diff = lambda a, b: a - b
utime.ticks_ms = lambda: 0
utime.sleep_ms = lambda ms: None
sys.modules['utime'] = utime


class FakePin:
    IN, OUT, PULL_UP, IRQ_FALLING = 0, 1, 2, 4

    def __init__(self, num, mode=None, pull=None):
        self.num = num
        self.handler = None

    def irq(self, trigger=None, handler=None):
        self.handler = handler


machine = types.ModuleType('machine')
machine.Pin = FakePin
machine.I2C = lambda **kw: None
irqState = {'disabled': 0}


def disable_irq():
    irqState['disabled'] += 1
    return 'saved'


def enable_irq(state):
    assert state == 'saved', 'enable_irq must get back what disable_irq returned'
    irqState['disabled'] -= 1


machine.disable_irq = disable_irq
machine.enable_irq = enable_irq
sys.modules['machine'] = machine


class FakeVL53L0X:
    vcsel_period_type = ('pre', 'final')

    def __init__(self, bus):
        self.ready = 0
        self.value = 0

    def set_Vcsel_pulse_period(self, kind, period):
        pass

    def start(self):
        pass

    def _register(self, reg):
        return self.ready

    def read(self):
        return self.value


for name in ('hardware.VL53L0X', 'hardware.VL53L0X.VL53L0X'):
    m = types.ModuleType(name)
    m.VL53L0X = FakeVL53L0X
    sys.modules[name] = m

# config.py must stay plain values: an import in it (VS Code auto-import) creates a
# circular import with mission/routes.py, which imports config
for lineNo, line in enumerate(open('config.py'), 1):
    stripped = line.strip()
    if stripped.startswith('import ') or stripped.startswith('from '):
        print('FAILED: config.py line %d imports something: %s' % (lineNo, stripped))
        print('Delete that line (probably a VS Code auto-import).')
        sys.exit(1)

from behaviour.buttonPress import ButtonPress
from behaviour.flasher import Flasher
from behaviour.proximityDetector import ProximityDetector
from behaviour.poleVote import PoleVote
from behaviour.greenDetector import GreenDetector
from behaviour.packageHandler import PackageHandler
from behaviour.junctionDetector import JunctionDetector
from behaviour.turn import Turn
from behaviour.lineFollow import LineFollower
from hardware.irReceiverClass import IrReceiver
from hardware.tof import ToF
import mission.routeRunner as runnerModule
Runner = runnerModule.Runner

failures = []
checks = 0


def check(cond, msg):
    global checks
    checks += 1
    if not cond:
        failures.append(msg)


# ------------------------------------------------------------ ButtonPress ----
def pressResults(rawAt, endMs, debounce=50, step=10):
    b = ButtonPress(debounce)
    out = []
    for t in range(0, endMs, step):
        if b.update(rawAt(t), t):
            out.append(t)
    return out


p = pressResults(lambda t: 100 <= t < 400, 1000)
check(len(p) == 1 and 150 < p[0] <= 170, 'button: one clean press should fire once, ~debounce after it, got %s' % p)
p = pressResults(lambda t: 100 <= t < 130, 1000)
check(p == [], 'button: a 30 ms glitch must not count, got %s' % p)
p = pressResults(lambda t: (100 <= t < 300 and (t // 10) % 2 == 0) or 300 <= t < 600, 1000)
check(len(p) == 1 and p[0] > 300, 'button: contact bounce must give one press after it settles, got %s' % p)
p = pressResults(lambda t: 100 <= t < 300 or 500 <= t < 700, 1000)
check(len(p) == 2, 'button: two presses must fire twice, got %s' % p)
p = pressResults(lambda t: t >= 100, 3000)
check(len(p) == 1, 'button: holding it down must fire only once, got %s' % p)
print('ButtonPress        done')

# ------------------------------------------------------------ Flasher --------
f = Flasher(500)
check(f.update(0) is False, 'flasher: off before start')
f.start(1000)
seq = [f.update(1000 + t) for t in range(0, 1000, 50)]
check(seq[:5] == [True] * 5 and seq[5:10] == [False] * 5 and seq[10:15] == [True] * 5,
      'flasher: 500 ms period should be 250 on / 250 off, got %s' % seq)
f.start(1100)            # start again while running must not restart the phase
check(f.update(1250) is False, 'flasher: start while active must not reset the phase')
f.stop()
check(f.update(2000) is False, 'flasher: off after stop')
print('Flasher            done')

# ------------------------------------------------------------ ProximityDetector
d = ProximityDetector(100, 3)
check(not d.update(True, 50) and not d.update(True, 60), 'proximity: 2 close readings must not trigger (needs 3)')
check(not d.update(False, None), 'proximity: stale loop must not add a reading')
check(d.update(True, 70), 'proximity: 3rd close reading must trigger')
check(d.update(False, None), 'proximity: stays triggered between readings')
d.reset()
check(not d.update(True, 70), 'proximity: reset clears the count')
d.update(True, 70)
check(not d.update(True, 150), 'proximity: a far reading breaks the run')
d.update(True, 70); d.update(True, 70)
check(not d.update(True, None), 'proximity: out of range (None) breaks the run')
check(not d.update(True, 101) and d.detectionDistance == 100, 'proximity: 101 mm is beyond 100')
d.setDist(200)
d.update(True, 150); d.update(True, 150)
check(d.update(True, 200), 'proximity: setDist changes the threshold, 200 counts as close at 200')
print('ProximityDetector  done')

# ------------------------------------------------------------ PoleVote -------
v = PoleVote()
for r in ['north'] * 5 + [None] * 3 + ['south'] * 2:
    v.add(r)
check(v.result() == 'north', 'pole: majority north')
v.reset()
for r in ['south'] * 4 + [None] * 2:
    v.add(r)
check(v.result() == 'south', 'pole: majority south')
v.reset()
for r in [None] * 10 + ['north'] * 2:
    v.add(r)
check(v.result() is None, 'pole: mostly nothing = dummy (None)')
v.reset()
check(v.result() is None, 'pole: with NO readings the result must be None (dummy), got %r' % v.result())
v.reset()
for r in ['north'] * 3 + ['south'] * 3:
    v.add(r)
check(v.result() is None, 'pole: a north/south tie must be None, got %r' % v.result())
v.reset()
for r in ['north'] * 3 + [None] * 3:
    v.add(r)
check(v.result() is None, 'pole: a north/None tie must not be called north, got %r' % v.result())
print('PoleVote           done')

# ------------------------------------------------------------ GreenDetector --
def runGreen(burstStarts, endMs, burstLen=500, edgeEvery=10, gap=250, need=2, span=2000):
    g = GreenDetector(gap, need, span)
    firstGreen = None
    for t in range(0, endMs, 10):
        on = any(s <= t < s + burstLen for s in burstStarts) and t % edgeEvery == 0
        if g.update(5 if on else 0, t) and firstGreen is None:
            firstGreen = t
    return firstGreen


t = runGreen([0, 1000, 2000, 3000], 4000)
check(t == 1000, 'green: real green light (0.5 s bursts each second) should go at the 2nd burst (1000), got %s' % t)
check(runGreen([], 5000) is None, 'green: red light (no edges) must never go')
check(runGreen([0], 5000, burstLen=10) is None, 'green: one glitch must not go')
check(runGreen([0, 2500], 5000, burstLen=10) is None, 'green: two glitches 2.5 s apart must not go')
t = runGreen([0, 30, 60, 90, 120], 1000, burstLen=10)
check(t is None, 'green: a single long burst with small gaps is ONE burst, got %s' % t)
t = runGreen([0, 2500, 3500], 5000, burstLen=10)
check(t == 3500, 'green: after a lone glitch times out, a real pair still goes, got %s' % t)
print('GreenDetector      done')

# ------------------------------------------------------------ IrReceiver -----
ir = IrReceiver(28)
check(ir.pin.handler is not None, 'ir: interrupt handler must be attached')
for _ in range(7):
    ir.pin.handler(ir.pin)
check(ir.takeEdges() == 7, 'ir: takeEdges returns the edge count')
check(ir.takeEdges() == 0, 'ir: takeEdges clears the count')
check(irqState['disabled'] == 0, 'ir: interrupts must be re-enabled after takeEdges')
print('IrReceiver         done')

# ------------------------------------------------------------ ToF ------------
tof = ToF(0, 8, 9, 30)
tof.vl53l0x.ready = 0
check(tof.update() is False and tof.latestReading is None, 'tof: not ready = no new reading')
tof.vl53l0x.ready, tof.vl53l0x.value = 4, 130
check(tof.update() is True and tof.latestReading == 100, 'tof: offset 30 subtracted (130 -> 100), got %s' % tof.latestReading)
tof.vl53l0x.value = 10
tof.update()
check(tof.latestReading == 0, 'tof: never below 0, got %s' % tof.latestReading)
tof.vl53l0x.value = 8190
check(tof.update() is True and tof.latestReading is None, 'tof: out of range (>= 8000) = None')
print('ToF                done')

# ------------------------------------------------------------ PackageHandler -
h = PackageHandler(900, 1000)
check(h.update(0) == ('idle', None), 'package: idle before start')
h.start('pickup', 0)
log = []
for t in range(0, 3000, 10):
    s = h.update(t)
    if s[1] is not None or s[0] == 'done':
        log.append((t, s))
check(log == [(0, ('running', 'grip')), (900, ('running', 'lift')), (1900, ('done', None))],
      'package: pickup = grip, then lift after 900, done after 1000 more, got %s' % log)
check(h.update(3000) == ('idle', None), 'package: idle again after done')
for action, cmds in (('unload', ['lower', 'release']), ('grip', ['grip']), ('lift', ['lift']),
                     ('lower', ['lower']), ('release', ['release']), ('liftRack', ['liftRack'])):
    h.start(action, 0)
    got = []
    for t in range(0, 3000, 10):
        s = h.update(t)
        if s[1]:
            got.append(s[1])
        if s[0] == 'done':
            break
    check(got == cmds, 'package: %s should send %s, got %s' % (action, cmds, got))
try:
    h.start('jump', 0)
    check(False, 'package: unknown action must raise')
except ValueError:
    pass
h.start('grip', 0)
try:
    h.start('lift', 10)
    check(False, 'package: starting while busy must raise')
except RuntimeError:
    pass
print('PackageHandler     done')

# ------------------------------------------------------------ Lift -----------
from hardware.lifterClass import Lift


class FakeServo:
    def __init__(self):
        self.angle = None

    def setAngle(self, angle):
        self.angle = angle


fs = FakeServo()
lifter = Lift(fs, 10, 50, 0)
lifter.lift()
check(fs.angle == 10, 'lift: lift() goes to the up angle')
lifter.lower()
check(fs.angle == 50, 'lift: lower() goes to the down angle')
lifter.rack()
check(fs.angle == 0, 'lift: rack() goes to the rack angle')
print('Lift               done')

# ------------------------------------------------------------ JunctionDetector
def junctions(trace, confirm=70, armed=True):
    j = JunctionDetector(confirm)
    if not armed:
        j.reset()
    out = []
    for t, (ol, orr) in enumerate(trace):
        r = j.update(ol, orr, t * 10)
        if r:
            out.append(r)
    return out


off, L, R, B = (0, 0), (1, 0), (0, 1), (1, 1)
check(junctions([off] * 5 + [L] * 10 + [off] * 5) == ['left'], 'junction: left line')
check(junctions([off] * 5 + [R] * 10 + [off] * 5) == ['right'], 'junction: right line')
check(junctions([off] * 5 + [L] * 3 + [B] * 7 + [off] * 5) == ['both'], 'junction: skewed cross = both')
check(junctions([off] * 5 + [L] * 4 + [off] * 5) == [], 'junction: 40 ms flicker must not count')
check(junctions([off] * 3 + [L] * 10 + [off] * 3 + [R] * 10 + [off] * 3) == ['left', 'right'], 'junction: two in a row')
check(junctions([L] * 20 + [off] * 3, armed=False) == [], 'junction: after reset a line already under the sensor is ignored')
check(junctions([L] * 20 + [off] * 3 + [L] * 10, armed=False) == ['left'], 'junction: ... but the next one counts')
print('JunctionDetector   done')

# ------------------------------------------------------------ Turn -----------
def runTurn(mode, lineBackAt, end=6000, direction='left'):
    tr = Turn(60, 860, 750, 5000, 1500)
    tr.start(direction, 0, mode)
    first = None
    for t in range(0, end, 10):
        on = t < 300 or (lineBackAt is not None and t >= lineBackAt)
        s, l, r = tr.update(on, on, t)
        if first is None:
            first = (l, r)
        if s != 'running':
            return s, t, first
    return 'running', end, first


s, t, first = runTurn('junction', 1900)
check(s == 'done' and t == 1900, 'turn: junction turn done when the line comes back, got %s at %s' % (s, t))
check(first == (60, 60), 'turn: junction turn starts by driving forward (advance), got %s' % (first,))
s, t, first = runTurn('pivot', 400)
check(s == 'done' and t == 750, 'turn: a pivot ignores the line for TURN_MIN_MS (750), got %s at %s' % (s, t))
check(first == (-60, 60), 'turn: left pivot = left wheel back, right forward, got %s' % (first,))
s, t, first = runTurn('pivot', 400, direction='right')
check(first == (60, -60), 'turn: right pivot = left forward, right back')
s, t, first = runTurn('spin', 800)
check(s == 'done' and t == 1500, 'turn: a spin ignores the line for SPIN_MIN_MS (1500), got %s at %s' % (s, t))
s, t, first = runTurn('pivot', None)
check(s == 'timeout' and t == 5000, 'turn: no line = timeout at 5000, got %s at %s' % (s, t))
tr = Turn(60, 860, 750, 5000, 1500)
tr.start('left', 0, 'pivot')
done = None
for t in range(0, 3000, 10):
    if tr.update(True, True, t)[0] == 'done':
        done = t
        break
check(done is None, 'turn: must see the line go OFF before it can finish (never left the start line)')
tr = Turn(60, 860, 750, 5000, 1500, 1150)
tr.start('left', 0, 'pivot')
done = None
for t in range(0, 3000, 10):
    on = t < 200 or t >= 400
    if tr.update(on, on, t)[0] == 'done':
        done = t
        break
check(done == 1150, 'turn: a pivot uses its own ignore time (PIVOT_MIN_MS 1150), got %s' % done)
tr.start('left', 0, 'junction')
done = None
for t in range(0, 4000, 10):
    on = t < 900 or t >= 1100          # line goes off once the pivot part has started
    if tr.update(on, on, t)[0] == 'done':
        done = t
        break
check(done == 860 + 750, 'turn: a junction turn still uses TURN_MIN_MS after its creep, got %s' % done)
tr = Turn(80, 700, 875, 5000, 1600, 700, 0.5)
tr.start('right', 0, 'pivot')
fast = tr.update(False, False, 100)
slow = tr.update(False, False, 800)
check(fast == ('running', 80, -80) and slow == ('running', 40.0, -40.0),
      'turn search: fast while ignoring the line, half speed once searching, got %s %s' % (fast, slow))
check(tr.update(True, True, 900)[0] == 'done', 'turn search: still stops on the line')
tr.start('left', 0, 'junction')
check(tr.update(True, True, 100) == ('running', 80, 80), 'turn search: junction creep unchanged')
tr = Turn(80, 700, 875, 5000, 1600, 700, 0.5)
tr.start('left', 0, 'junction', 430)
check(tr.update(True, True, 420) == ('running', 80, 80) and tr.update(True, True, 440)[1] == -80,
      'turn: a per-turn creep (430) replaces the normal advance (700)')
tr.start('left', 0, 'junction')
check(tr.update(True, True, 650) == ('running', 80, 80), 'turn: without it the normal advance is back')
tr = Turn(80, 700, 875, 5000, 1600, 700, 0.5)
tr.start('left', 0, 'pivot', None, 850)
check(tr.update(False, False, 800)[1] == -80 and tr.update(False, False, 860)[1] == -40.0,
      'turn: a per-pivot ignore time (850) replaces PIVOT_MIN_MS (700)')
tr.start('left', 0, 'pivot')
check(tr.update(False, False, 720)[1] == -40.0, 'turn: without it PIVOT_MIN_MS (700) applies')
tr = Turn(80, 700, 875, 5000, 1600, 700, 0.5)
tr.start('left', 0, 'pivot', None, 850, 0.7)
check(tr.update(False, False, 900)[1] == -56.0, 'turn: a per-move search fraction (0.7) replaces TURN_SEARCH_FRACTION')
tr.start('left', 0, 'spin', None, None, 0.7)
check(tr.update(False, False, 1700)[1] == -56.0, 'turn: spins take the per-move search fraction too')
tr.start('left', 0, 'pivot')
check(tr.update(False, False, 900)[1] == -40.0, 'turn: without it the normal fraction (0.5) applies')
print('Turn               done')

# ------------------------------------------------------------ LineFollower ---
lf = LineFollower(70, 0.5, 0.2)
check(lf.update(False, False) == (0, 0), 'follow: lost with no history = stop')
check(lf.update(True, True) == (70, 70), 'follow: centred = straight')
check(lf.update(True, False) == (35, 70), 'follow: line under left sensor = steer left (slow left wheel)')
check(lf.update(False, False) == (14, 70), 'follow: lost after left = keep turning left harder')
check(lf.update(False, True) == (70, 35), 'follow: line under right = steer right')
check(lf.update(False, False) == (70, 14), 'follow: lost after right = turn right harder')
lf.reset()
check(lf.update(False, False) == (0, 0), 'follow: reset forgets the last side')
print('LineFollower       done')


# ------------------------------------------------------------ Runner ---------
# A tiny world: each step gets a function t -> sensor inputs; the harness runs the
# Runner at 10 ms ticks and records when each step ends.
def makeRunner(route, log=False):
    return Runner(route, LineFollower(70, 0.5, 0.2), JunctionDetector(70), Turn(60, 860, 750, 5000, 1500), 100,
                  PackageHandler(900, 1000), ProximityDetector(250, 3), ProximityDetector(60, 3),
                  PoleVote(), 300, GreenDetector(250, 2, 2000), 20000,
                  0.5, 200, log)


def world(**kw):
    base = dict(ol=0, il=1, ir=1, orr=0, frontNew=False, frontDistance=None,
                magnetReading=None, irEdges=0)
    base.update(kw)
    return base


def run(route, inputs, endMs=30000):
    r = makeRunner(route)
    r.start(0)
    ends, speeds, cmds = [], [], []
    last = 0
    for t in range(0, endMs, 10):
        if r.finished:
            break
        before = r.stepIndex
        w = inputs(t, r.stepIndex, t - r.stepStart)
        sp = r.update(w['ol'], w['il'], w['ir'], w['orr'], t, w['frontNew'], w['frontDistance'],
                      w['magnetReading'], w['irEdges'])
        speeds.append((before, sp))
        if r.packageCommand:
            cmds.append(r.packageCommand)
        if r.stepIndex != before or r.finished:
            ends.append(t)
    return r, ends, speeds, cmds


# follow: counts only the asked-for side; a 'both' crossing does not count as 'left'
def followWorld(t, i, dt):
    if 200 <= t < 300:
        return world(ol=1, orr=1)          # box edge: both
    if 500 <= t < 600 or 900 <= t < 1000:
        return world(ol=1)                 # two left lines
    if 700 <= t < 800:
        return world(orr=1)                # a right line in between
    return world()


r, ends, sp, _ = run([('follow', 2, 'left')], followWorld)
check(r.finished and ends == [970], 'runner follow: 2nd left counted at 970 (both + right ignored), got %s' % ends)
r, ends, sp, _ = run([('follow', 1, 'both')], followWorld)
check(ends == [270], 'runner follow: both counted at 270, got %s' % ends)
check(all(s == (70, 70) for _, s in sp), 'runner follow: straight on a centred line')

# a junction already under the sensors when the follow starts must not count
r, ends, _, _ = run([('follow', 1, 'left')], lambda t, i, dt: world(ol=1) if t < 150 or 500 <= t < 600 else world())
check(ends == [570], 'runner follow: line under sensors at the start is ignored, got %s' % ends)

# turn / pivot / spin then a timeout stops the run
r, ends, _, _ = run([('turn', 'left'), ('drive', 500, 70)],
                    lambda t, i, dt: world() if i == 0 and (dt < 1000 or dt >= 1800) else world(il=0, ir=0) if i == 0 else world())
check(ends == [1800, 2300], 'runner turn: done when the line is back at 1800, then drive 500, got %s' % ends)
r, ends, _, _ = run([('pivot', 'right'), ('drive', 500, 70)], lambda t, i, dt: world(il=0, ir=0))
check(r.finished and r.stepIndex == 0 and ends == [5000], 'runner turn: timeout stops the run at 5000, got %s' % ends)
check(r.failed is not None and 'timeout' in r.failed, 'runner turn: a timeout must set failed so main stops the Mission')

# drive: forwards and backwards, exact time
r, ends, sp, _ = run([('drive', 400, -50)], lambda t, i, dt: world())
check(ends == [400] and sp[0][1] == (-50, -50) and sp[-1][1] == (0, 0), 'runner drive: 400 ms at -50 then stop')

# wait
r, ends, _, _ = run([('wait', 300)], lambda t, i, dt: world())
check(ends == [300], 'runner wait: 300 ms')

# toBox: stops when 3+ sensors see the box line, records entry time/speed
r, ends, _, _ = run([('toBox',)], lambda t, i, dt: world(ol=1, orr=1) if t >= 640 else world())
check(ends == [640] and r.entryMs == 640 and r.entrySpeed == 70, 'runner toBox: stop at 640, entry 640 at 70, got %s %s %s' % (ends, r.entryMs, r.entrySpeed))

# toEnd: line end after lineEndMs; entry time measured to where the line was lost
r, ends, _, _ = run([('toEnd',)], lambda t, i, dt: world(il=0, ir=0) if t >= 800 else world())
check(ends == [900] and r.entryMs == 800, 'runner toEnd: lost at 800, done at 900, entry 800, got %s %s' % (ends, r.entryMs))

# check: block seen / empty bay / one noisy reading
def frontEvery(dist, fromT=0, every=30):
    return lambda t, i, dt: world(frontNew=(t % every == 0 and t >= fromT), frontDistance=dist)


r, ends, _, _ = run([('check',)], frontEvery(180))
check(r.objectOutcome == 'block' and ends == [60], 'runner check: block at 180 mm seen after 3 readings (60), got %s %s' % (r.objectOutcome, ends))
r, ends, _, _ = run([('check',)], frontEvery(400))
check(r.objectOutcome == 'empty' and ends == [200], 'runner check: nothing close = empty after the 200 ms window, got %s %s' % (r.objectOutcome, ends))
r, ends, _, _ = run([('check',)], lambda t, i, dt: world(frontNew=(t % 30 == 0), frontDistance=100 if t == 30 else 400))
check(r.objectOutcome == 'empty', 'runner check: one stray close reading must not make a block')

# approach: block reached / bay turns out empty (line ends)
r, ends, sp, _ = run([('approach',)], lambda t, i, dt: world(frontNew=(t % 30 == 0), frontDistance=max(40, 300 - t // 4)))
check(r.objectOutcome == 'block' and r.entrySpeed == 35 and r.entryMs == ends[0],
      'runner approach: block outcome at half speed, got %s %s' % (r.objectOutcome, r.entrySpeed))
check(sp[0][1] == (35.0, 35.0), 'runner approach: drives at half speed, got %s' % (sp[0][1],))
r, ends, _, _ = run([('approach',)], lambda t, i, dt: world(il=0, ir=0) if t >= 1200 else world())
check(r.objectOutcome == 'empty' and r.entryMs == 1200 and ends == [1300], 'runner approach: empty when the line ends, got %s %s' % (r.objectOutcome, ends))
r, ends, _, cmds = run([('approach',), ('grip',), ('identify',)], lambda t, i, dt: world(il=0, ir=0) if t >= 1200 else world())
check(r.finished and r.stepIndex == 0 and cmds == [] and r.failed is None,
      'runner approach: nothing found ends the piece - no grip, no identify, not a failure (step %d, cmds %s)' % (r.stepIndex, cmds))

# approach with an end creep: the line ends 100 mm short of the block
def creepRunner(route, creepMs):
    r = makeRunner(route)
    r.approachEndCreepMs = creepMs
    return r


def runCreep(inputs, creepMs=800, endMs=6000):
    r = creepRunner([('approach',)], creepMs)
    r.start(0)
    speeds, ends = [], []
    for t in range(0, endMs, 10):
        if r.finished:
            break
        w = inputs(t)
        sp = r.update(w['ol'], w['il'], w['ir'], w['orr'], t, w['frontNew'], w['frontDistance'], w['magnetReading'], w['irEdges'])
        speeds.append((t, sp))
        if r.finished:
            ends.append(t)
    return r, ends, speeds


# line ends at 1200; lineEndMs 100 -> creep starts at 1300; block seen (3 readings <= 60) at 1500
r, ends, sp = runCreep(lambda t: world(il=0, ir=0, frontNew=(t >= 1300 and t % 30 == 0), frontDistance=50) if t >= 1200
                       else world(frontNew=(t % 30 == 0), frontDistance=400))
check(r.objectOutcome == 'block', 'approach creep: block found past the end of the line, got %s' % r.objectOutcome)
check(all(s == (35.0, 35.0) for t, s in sp if 1300 <= t < ends[0]), 'approach creep: drives straight at approach speed past the line end')
check(all(s == (0, 0) for t, s in sp if 1200 < t < 1300), 'approach creep: stopped while confirming the line end')
check(r.entryMs == 1200 + (ends[0] - 1300), 'approach creep: entryMs = moving time (to line end + creep), got %s' % r.entryMs)
# nothing there: empty after the full creep, entryMs = to line end + creep
r, ends, sp = runCreep(lambda t: world(il=0, ir=0, frontNew=(t % 30 == 0), frontDistance=400) if t >= 1200
                       else world(frontNew=(t % 30 == 0), frontDistance=400))
check(r.objectOutcome == 'empty' and ends == [2100], 'approach creep: empty after 800 ms of creep (2100), got %s %s' % (r.objectOutcome, ends))
check(r.entryMs == 2000, 'approach creep: empty entryMs = 1200 + 800, got %s' % r.entryMs)
# the line comes back during the 100 ms confirm (a gap in the tape): no creep, keep following
r, ends, sp = runCreep(lambda t: world(il=0, ir=0) if 1200 <= t < 1250
                       else world(frontNew=(t % 30 == 0), frontDistance=max(40, 600 - (t - 2000) // 3) if t >= 2000 else 400))
check(r.objectOutcome == 'block' and r.endCreepStart is None, 'approach creep: a short gap in the line is not the end')

# entry recording + retrace: approach records the wheel commands it gave (merged into
# segments, zero commands left out); a retrace step plays segments for their ms
def steerWorld(t, i=None, dt=None):
    # line under the left sensor for 300-500 ms (steer left), block reached at 1000
    if 300 <= t < 500:
        return world(il=1, ir=0)
    return world(frontNew=(t >= 1000 and t % 30 == 0), frontDistance=30 if t >= 1000 else 400)


r, ends, sp, _ = run([('approach',), ('grip',)], steerWorld)
path = r.entryPath
check(path and all(len(seg) == 3 for seg in path), 'record: entryPath is a list of [left, right, ms], got %s' % path)
check(sum(seg[2] for seg in path) == ends[0] if ends else False, 'record: path covers the whole moving time (%s vs %s)' % (sum(seg[2] for seg in path), ends))
check(any(seg[0] != seg[1] for seg in path), 'record: the steering correction is in the path')
check(all(seg[0] != 0 or seg[1] != 0 for seg in path), 'record: stopped time is not recorded')
check(r.entryPath == path, 'record: grip after approach leaves the path alone')
segs = tuple((-l, -rr, ms) for l, rr, ms in reversed(path))
r2, ends2, sp2, _ = run([('retrace', segs)], lambda t, i, dt: world())
played = []
for t, s in [(i * 10, x[1]) for i, x in enumerate(sp2)]:
    if s != (0, 0):
        if played and played[-1][0] == s:
            played[-1][1] += 10
        else:
            played.append([s, 10])
check([(s[0], s[1], ms) for s, ms in played] == list(segs), 'retrace: plays each segment for its ms, got %s vs %s' % (played, segs))
check(ends2 == [sum(x[2] for x in segs)], 'retrace: ends after the total time, got %s' % ends2)
r3, ends3, _, _ = run([('retrace', ())], lambda t, i, dt: world())
check(r3.finished and ends3 == [0], 'retrace: an empty path ends at once')

# fast-then-slow approach: 0.8 x 70 = 56 until the ToF sees <= 150, then 0.5 x 70 = 35
def fastRun(inputs):
    r = makeRunner([('approach',), ('grip',)])
    r.approachFastFrac, r.approachSlowMm = 0.8, 150
    r.start(0)
    out = []
    for t in range(0, 6000, 10):
        if r.finished or r.stepIndex > 0:
            break
        w = inputs(t)
        out.append((t, r.update(w['ol'], w['il'], w['ir'], w['orr'], t, w['frontNew'], w['frontDistance'], w['magnetReading'], w['irEdges'])))
    return r, out


r, out = fastRun(lambda t: world(frontNew=(t % 30 == 0), frontDistance=max(30, 400 - t // 5)))
fast = [s for t, s in out if t < 1200]
slow = [s for t, s in out if 1300 <= t and s != (0, 0)]
check(fast and all(s == (56.0, 56.0) for s in fast), 'approach fast: starts at 0.8 x base, got %s' % fast[:3])
check(slow and all(s == (35.0, 35.0) for s in slow), 'approach slow: 0.5 x base once tof <= 150, got %s' % slow[:3])
check(r.objectOutcome == 'block', 'approach fast/slow: still stops at the block')
check(any(seg[0] == 56.0 for seg in r.entryPath) and any(seg[0] == 35.0 for seg in r.entryPath),
      'approach fast/slow: the recorded path has both speeds (exit retraces both), got %s' % r.entryPath)
r, out = fastRun(lambda t: world(il=0, ir=0, frontNew=(t % 30 == 0), frontDistance=400) if t >= 1000 else world(frontNew=(t % 30 == 0), frontDistance=400))
check(r.objectOutcome is None or r.objectOutcome == 'empty', 'approach fast: nothing seen -> no block')
check(all(s in ((56.0, 56.0), (0, 0), (35.0, 35.0)) for t, s in out), 'approach fast: line end creep at the slow speed')

# ('follow', n, side, speed): the ramp climb at its own speed (follower base 70 -> 100)
r, ends, sp, _ = run([('follow', 1, 'both', 100)], lambda t, i, dt: world(ol=1, orr=1) if 500 <= t < 600 else world())
check(sp[0][1] == (100.0, 100.0) and r.finished, 'follow speed: a follow with its own speed drives at it, got %s' % (sp[0][1],))
r, ends, sp, _ = run([('follow', 1, 'both')], lambda t, i, dt: world(ol=1, orr=1) if 500 <= t < 600 else world())
check(sp[0][1] == (70, 70), 'follow speed: a normal follow keeps the base speed')

# ('rotate', direction, ms): on the spot at turn speed for ms, ignoring the line sensors
r, ends, sp, _ = run([('rotate', 'right', 2300)], lambda t, i, dt: world(il=1, ir=1))
check(ends == [2300] and sp[0][1] == (60, -60), 'rotate: right for 2300 ms at turn speed, got %s %s' % (ends, sp[0][1]))
r, ends, sp, _ = run([('rotate', 'left', 500)], lambda t, i, dt: world())
check(ends == [500] and sp[0][1] == (-60, 60), 'rotate: left for 500 ms')

# reverseTo no longer exists (back ToF removed): it must stop the run like any unknown step
r, ends, _, _ = run([('reverseTo', 100, -40)], lambda t, i, dt: world())
check(r.finished and r.failed, 'runner: reverseTo is gone and must be treated as an unknown step')

# identify: majority over magnetReadMs; polarity cleared at the start of identify and after release
r, ends, _, _ = run([('identify',)], lambda t, i, dt: world(magnetReading=None if t % 30 == 0 else 'south'))
check(r.polarity == 'south' and ends == [310], 'runner identify: south after 300 ms, got %s %s' % (r.polarity, ends))
r, ends, _, _ = run([('identify',)], lambda t, i, dt: world(magnetReading=None))
check(r.polarity is None, 'runner identify: no magnet = dummy (None)')
r, ends, _, cmds = run([('identify',), ('release',)], lambda t, i, dt: world(magnetReading='north'))
check(r.polarity is None and cmds == ['release'], 'runner release: polarity cleared after release, got %s' % r.polarity)

# package steps send the right commands and wait for them
r, ends, _, cmds = run([('grip',), ('lift',), ('lower',), ('release',), ('liftRack',)], lambda t, i, dt: world())
check(cmds == ['grip', 'lift', 'lower', 'release', 'liftRack'], 'runner package: commands in order, got %s' % cmds)
check(ends == [900, 1910, 2920, 3830, 4840], 'runner package: each waits its move time (later steps start one tick after the previous ends), got %s' % ends)

# followFor: follows the line for exactly its time at its own speed, ignores junctions;
# then the kick (a retrace of fixed segments) plays in order, then the follow counts again
r, ends, sp, _ = run([('followFor', 500, 100), ('retrace', ((100, -100, 80), (-100, 100, 80), (100, 100, 300))),
                      ('follow', 1, 'any')],
                     lambda t, i, dt: world(ol=1, orr=1) if 200 <= t < 300 or 1200 <= t < 1300 else world())
check(ends == [500, 960, 1270], 'runner followFor: 500 ms, kick 460 ms, then the next line counted, got %s' % ends)
check(all(abs(x[1][0] - 100) < 1e-9 and abs(x[1][1] - 100) < 1e-9 for x in sp if x[0] == 0 and x != sp[-1] and x[1] != (0, 0)),
      'runner followFor: straight at its own speed 100 on a centred line')
kick = [x[1] for x in sp if x[0] == 1]
check(kick[:7] == [(100, -100)] * 7 and kick[7:15] == [(-100, 100)] * 8 and kick[15:45] == [(100, 100)] * 30,   # step starts mid-tick: first segment 70 of 80 ms here
      'runner followFor: kick segments in order, got %s' % (kick[:3],))
r, ends, sp, _ = run([('followFor', 300, 100)], lambda t, i, dt: world(il=1, ir=0))
check(sp[1][1][0] < sp[1][1][1] or sp[1][1][0] > sp[1][1][1], 'runner followFor: steers back onto the line')

# waitGreen: goes at the 2nd burst; times out after GREEN_TIMEOUT_MS
def irWorld(t, i, dt):
    on = any(s <= t < s + 500 for s in (3000, 4000, 5000)) and t % 20 == 0
    return world(irEdges=4 if on else 0)


r, ends, _, _ = run([('waitGreen',), ('drive', 100, 70)], irWorld)
check(ends[:1] == [4000], 'runner waitGreen: goes at the second green burst (4000), got %s' % ends)
r, ends, _, _ = run([('waitGreen',)], lambda t, i, dt: world(), endMs=25000)
check(ends == [20000], 'runner waitGreen: times out at 20000, got %s' % ends)

# finished runner stays stopped; unknown step stops it
r, ends, sp, _ = run([('drive', 100, 70)], lambda t, i, dt: world())
check(r.update(0, 1, 1, 0, 9999) == (0, 0), 'runner: stays stopped once finished')
r, ends, _, _ = run([('fly',)], lambda t, i, dt: world())
check(r.finished and r.stepIndex == 0 and r.failed, 'runner: an unknown step stops the run and sets failed')
r, ends, _, _ = run([('drive', 100, 70)], lambda t, i, dt: world())
check(r.finished and r.failed is None, 'runner: a normal finish leaves failed as None')

# every tuning route in mission/routes.py only uses steps the Runner knows
import mission.routes as routes
KNOWN = {'follow', 'turn', 'spin', 'pivot', 'toEnd', 'toBox', 'wait', 'drive', 'check', 'approach',
         'identify', 'waitGreen', 'followFor', 'retrace'} | set(runnerModule.PACKAGE_STEPS)
for name in dir(routes):
    if name.isupper():
        for s in getattr(routes, name):
            check(isinstance(s, tuple) and s[0] in KNOWN, 'routes.%s: unknown step %r' % (name, s))
print('Runner             done')

print()
print('%d checks' % checks)
if failures:
    print('%d FAILED:' % len(failures))
    for f in failures:
        print('  - ' + f)
    sys.exit(1)
print('ALL PASSED')