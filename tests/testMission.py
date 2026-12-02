# OFF-ROBOT TEST of the Mission layer (runs on a laptop, not the Pico):
#     python tests/testMission.py          (from the repo's top folder)
# It plays whole competition runs against a simulated table (blocks, dummies,
# polarities placed in chosen bays), feeding the Mission what a Runner would
# report after each piece, and checks:
#   - every route is a list of step tuples the Runner knows;
#   - the robot physically ends each piece where the Mission thinks it is
#     (translated driving is re-simulated independently, junction by junction);
#   - check happens facing into the bay being searched, toBox facing into a depot
#     of the right colour, waitGreen only in the start box, and every trip up onto
#     the deck is preceded by a waitGreen;
#   - blocks go to the correct side, dummies are released and left, each layer
#     stops being searched once its block is delivered, phase 2 re-searches;
#   - the go-home rule only fires with >= MIN_FOR_HOME delivered, and the run
#     always ends at Start;
#   - lift heights: upper-deck blocks are approached with the lift down and lifted after
#     identify; lower-rack blocks are approached at rack height (liftRack at the mouth)
#     and carried at it; blocks are released in a depot only with the lift down; a
#     lower-rack dummy is released at rack height and the lift comes down only after the
#     exit; the robot never drives the lines with the lift at the wrong height;
#   - a bay whose route the translator refuses does not lose a pending stub exit.

import sys
import random
import types

sys.path.insert(0, '.')
sys.path.insert(0, './mission')
utime = types.ModuleType('utime')
utime.ticks_diff = lambda a, b: a - b
sys.modules['utime'] = utime

import tableMap
from tableGraph import TableGraph
from routeBuilder import RouteBuilder
from mission import Mission

N, E, S, W = 0, 1, 2, 3
import config
OFFSET, MARGIN = config.SENSOR_OFFSET_MM, config.ROUTE_MARGIN_MM          # same values main uses
ADV_MS, ADV_SPEED = config.JUNCTION_ADVANCE_MS, config.TURN_SPEED
SEARCH = ['upperLeft', 'upperRight', 'lowerLeft', 'lowerRight']
KNOWN_STEPS = {'follow', 'turn', 'spin', 'pivot', 'drive', 'retrace', 'rotate', 'check', 'approach', 'grip', 'identify', 'liftRack',
               'lift', 'lower', 'release', 'toBox', 'waitGreen'}

failures = []
checks = 0


def check(cond, msg):
    global checks
    checks += 1
    if not cond:
        failures.append(msg)


ADJ = {}
for a, b, h, l, d in tableMap.EDGES:
    ADJ.setdefault(a, []).append((b, h, l, d))
    ADJ.setdefault(b, []).append((a, (h + 2) % 4, l, d))


def label(node, h):
    L = R = False
    for nb, bh, l, d in ADJ[node]:
        r = (bh - h) % 4
        if r == 1:
            R = True
        elif r == 3:
            L = True
    return 'both' if L and R else 'left' if L else 'right' if R else None


def ahead(node, h):
    out, d = [], 0
    while True:
        nxt = [e for e in ADJ[node] if e[1] == h]
        if not nxt:
            return out
        node, d = nxt[0][0], d + nxt[0][2]
        out.append((node, d))


def drive(steps, node, h):
    # independent replay of translated steps (same physics as testRouteBuilder)
    sensorsOn = None
    for s in steps:
        k = s[0]
        if k == 'follow':
            seen = 0
            stop = None
            for nb, d in ahead(node, h):
                if d <= OFFSET + 5:
                    continue
                if label(nb, h) == s[2] or (s[2] == 'any' and label(nb, h) is not None):
                    seen += 1
                    if seen == s[1]:
                        stop = nb
                        break
            assert stop, 'follow %s ran off the line from %s' % (s, node)
            sensorsOn = stop
        elif k == 'turn':
            node, sensorsOn = sensorsOn, None
            h = (h + (1 if s[1] == 'right' else 3)) % 4
            assert [e for e in ADJ[node] if e[1] == h and e[3]], 'turn onto missing line at %s' % node
        elif k == 'pivot':
            h = (h + (1 if s[1] == 'right' else 3)) % 4
            assert [e for e in ADJ[node] if e[1] == h and e[3]], 'pivot onto missing line at %s' % node
        elif k == 'spin':
            h = (h + 2) % 4
        elif k == 'drive':
            moved = s[1] * OFFSET / ADV_MS
            if sensorsOn:
                node, sensorsOn = sensorsOn, None
            else:
                landed = [nb for nb, d in ahead(node, h) if abs(d - moved) <= 12]
                assert landed, 'creep from %s lands nowhere' % node
                node = landed[0]
    assert sensorsOn is None, 'route ends after a follow'
    return node, h


class FakeRunner:
    def __init__(self):
        self.objectOutcome = None
        self.polarity = None
        self.entryMs = 0
        self.entrySpeed = None
        self.entryPath = []


DEPOT_ENDS = [d for ds in tableMap.DEPOTS.values() for d in ds]
UPPER_ENDS = set(b for layer in tableMap.UPPER_LAYERS for b in tableMap.BAYS[layer])
LOWER_ENDS = set(b for layer in tableMap.BAYS for b in tableMap.BAYS[layer]) - UPPER_ENDS


class RefusingBuilder:
    # wraps the real translator and refuses (ValueError) the first route ending at `refuse`
    def __init__(self, builder, refuse):
        self.builder = builder
        self.advanceMs = builder.advanceMs
        self.advanceSpeed = builder.advanceSpeed
        self.refuse = refuse
        self.refused = 0

    def build(self, path, heading):
        if path[-1] == self.refuse and self.refused == 0:
            self.refused += 1
            raise ValueError('refused for the test')
        return self.builder.build(path, heading)


def play(name, table, runLimitMs=10 ** 9, mmPerMs=0.15, pieceOverheadMs=3000, minForHome=3, refuse=None, spinOut=True):
    graph = TableGraph(tableMap.EDGES)
    builder = RouteBuilder(graph, OFFSET, MARGIN, ADV_MS, ADV_SPEED)
    if refuse:
        builder = RefusingBuilder(builder, refuse)
    m = Mission(graph, builder, tableMap.BAYS, tableMap.DEPOTS, tableMap.START, tableMap.UPPER_LAYERS,
                SEARCH, N, runLimitMs, 1.2, minForHome, 1.0, None,
                400 if spinOut else None, 35, None, None, 430, 850 if spinOut else None,
                0.7 if spinOut else None, 100 if spinOut else None)
    now = 0
    spin = {'phase': 0}    # lower-rack exit: back up -> spin -> follow out -> creep onto the junction
    state = {'node': tableMap.START, 'h': N, 'waited': False}   # where the robot really is
    inStub = None
    entered = [None]       # wheel path of the last stub entry (approach / toBox)
    emptyBefore = [False]  # last piece's approach found nothing
    carrying = None
    source = None          # bay the carried block came from
    lift = {'pos': 'down'}
    delivered = []
    remaining = dict(table)
    route = m.start(now)
    pieces = 0
    while route is not None:
        pieces += 1
        if pieces > 400:
            failures.append(name + ': more than 400 pieces - stuck in a loop')
            break
        check(isinstance(route, list) and route, name + ': route is not a non-empty list: %r' % (route,))
        for s in route:
            check(isinstance(s, tuple) and s and s[0] in KNOWN_STEPS, name + ': bad step %r' % (s,))
        r = FakeRunner()
        if emptyBefore[0]:
            check(route[0][0] != 'release', name + ': release after an empty bay (jaws never closed)')
            emptyBefore[0] = False
        segment = []
        mm = m.pieceMm

        def flush():
            if segment:
                wasOnDeck = state['node'].startswith('FB')
                try:
                    state['node'], state['h'] = drive(segment, state['node'], state['h'])
                except AssertionError as e:
                    failures.append(name + ': ' + str(e))
                if state['node'].startswith('FB') and not wasOnDeck:
                    check(state['waited'], name + ': drove up onto the deck without waiting for green')
                    state['waited'] = False
                del segment[:]

        for si, s in enumerate(route):
            k = s[0]
            if spin['phase'] or ((inStub in LOWER_ENDS or inStub in UPPER_ENDS) and k == 'drive' and s[2] < 0):
                p = spin['phase']
                if p == 0:
                    check(s[1] <= 600, name + ': bay back-up too long %s' % (s,))
                elif p == 1:
                    check(k == 'spin', name + ': expected the spin after backing up, got %s' % (s,))
                    state['h'] = (state['h'] + 2) % 4
                elif p == 2:
                    check(s == ('follow', 1, 'any'), name + ': expected follow 1 any out of the bay, got %s' % (s,))
                else:
                    check(k == 'drive' and s[2] > 0, name + ': expected the creep onto the junction, got %s' % (s,))
                    inStub = None        # axle back on the bay junction, facing out
                spin['phase'] = (p + 1) % 4
                continue
            if k in ('follow', 'turn', 'pivot', 'spin') or (k == 'drive' and s[2] > 0):
                check(inStub is None, name + ': drives the lines while still inside stub %s' % inStub)
                if carrying in ('north', 'south'):
                    want = ('up',) if source in UPPER_ENDS else ('rack',)
                else:
                    want = ('down', 'rack')          # empty: may stay at rack height between lower bays
                check(lift['pos'] in want, name + ': driving %s with the lift %s (should be %s)' % (s, lift['pos'], want))
                i = si
                intoDeckBay = i + 1 < len(route) and route[i + 1][0] == 'approach' and m.targetBay in UPPER_ENDS
                deckMove = (state['node'].startswith('FB') and not [x for x in segment if x[0] in ('follow', 'turn')]) or intoDeckBay
                if k == 'pivot' and len(s) >= 3:
                    check(deckMove, name + ': deck pivot settings used off the deck (%s at %s)' % (s, state['node']))
                if k in ('turn', 'pivot', 'spin') and len(s) >= 4 and s[3] is not None:
                    check(deckMove, name + ': deck search fraction used off the deck (%s at %s)' % (s, state['node']))
                if spinOut and intoDeckBay:
                    check(k == 'pivot' and len(s) >= 4 and s[2] == 850, name + ': move into a deck bay is not a deck pivot: %s' % (s,))
                if k == 'follow' and len(s) >= 4:
                    i = si
                    check([x for x in route[:i] if x[0] == 'waitGreen'] and not [x for x in route[route.index(('waitGreen',)) + 1:i] if x[0] == 'follow'],
                          name + ': ramp speed on a follow that is not the climb (%s)' % (s,))
                if k == 'follow' and spinOut and route.count(('waitGreen',)) and si > route.index(('waitGreen',)) \
                        and not [x for x in route[route.index(('waitGreen',)) + 1:si] if x[0] == 'follow']:
                    check(len(s) >= 4 and s[3] == 100, name + ': the ramp climb is not at RAMP_SPEED: %s' % (s,))
                if spinOut and k == 'pivot' and deckMove:
                    check(len(s) >= 4 and s[2] == 850 and s[3] == 0.7, name + ': pivot on the deck without the deck settings: %s' % (s,))
                if k == 'turn' and carrying in ('north', 'south'):
                    lastTurn = si == [j for j, x in enumerate(route) if x[0] == 'turn'][-1]
                    if lastTurn:
                        check(len(s) < 3 or s[2] is None, name + ': the turn into the depot must keep the full creep: %s' % (s,))
                    else:
                        check(len(s) >= 3 and s[2] == 430, name + ': turn while carrying without the short creep: %s' % (s,))
                if k == 'turn' and carrying not in ('north', 'south'):
                    check(len(s) < 3 or s[2] is None, name + ': short-creep turn while not carrying: %s' % (s,))
                segment.append(s)
                continue
            flush()
            node, h = state['node'], state['h']
            stubAhead = [e[0] for e in ADJ[node] if e[1] == h and len(ADJ[e[0]]) == 1]
            if k == 'retrace':                    # exit: the way in, backwards
                check(inStub is not None, name + ': exit retrace with nothing to exit')
                want = entered[-1]
                check(list(s[1]) == [(-l, -rr, ms) for l, rr, ms in reversed(want)],
                      name + ': retrace %s is not the entry %s backwards' % (s[1], want))
                inStub = None
            elif k == 'check':
                check(stubAhead == [m.targetBay], name + ': check at %s facing %s, target %s' % (node, 'NESW'[h], m.targetBay))
                r.objectOutcome = 'block' if remaining.get(m.targetBay) else 'empty'
            elif k == 'liftRack':
                check(inStub is None and stubAhead and stubAhead[0] in LOWER_ENDS,
                      name + ': liftRack not at a lower-rack mouth (at %s, stub %s)' % (node, stubAhead))
                check(lift['pos'] != 'rack', name + ': liftRack with the lift already at rack height (pointless pause)')
                lift['pos'] = 'rack'
            elif k == 'approach':
                check(stubAhead == [m.targetBay], name + ': approach at %s facing %s, target %s' % (node, 'NESW'[h], m.targetBay))
                inStub = stubAhead[0]
                want = 'down' if inStub in UPPER_ENDS else 'rack'
                check(lift['pos'] == want, name + ': approach into %s with the lift %s (should be %s)' % (inStub, lift['pos'], want))
                r.objectOutcome = 'block' if remaining.get(inStub) else 'empty'
                r.entryMs, r.entrySpeed = 900, 35
                r.entryPath = [[35, 35, 500], [35, 17, 100], [35, 35, 300]]
                entered.append([tuple(x) for x in r.entryPath])
                if r.objectOutcome == 'empty':
                    emptyBefore[0] = True
                    break            # the real Runner ends the piece here (no grip / identify)
            elif k == 'grip':
                carrying = remaining.get(inStub)
                source = inStub
            elif k == 'identify':
                r.polarity = None if carrying in (None, 'dummy') else carrying
            elif k == 'lift':
                check(carrying in ('north', 'south'), name + ': lifting %s' % carrying)
                check(source in UPPER_ENDS and lift['pos'] == 'down', name + ': lift for a %s block, lift %s' % (source, lift['pos']))
                lift['pos'] = 'up'
            elif k == 'lower':
                check(inStub in DEPOT_ENDS or inStub is None, name + ': lowering inside bay %s' % inStub)
                check(lift['pos'] != 'down', name + ': lower with the lift already down (pointless pause)')
                lift['pos'] = 'down'
            elif k == 'release':
                if inStub in DEPOT_ENDS:
                    pole = [p for p in tableMap.DEPOTS if inStub in tableMap.DEPOTS[p]][0]
                    check(pole == carrying, name + ': %s block released in %s depot' % (carrying, pole))
                    check(lift['pos'] == 'down', name + ': released in a depot with the lift %s' % lift['pos'])
                    delivered.append(carrying)
                    remaining.pop(source, None)
                else:
                    want = 'down' if inStub in UPPER_ENDS else 'rack'
                    check(lift['pos'] == want, name + ': released in bay %s with the lift %s (should be %s)' % (inStub, lift['pos'], want))
                carrying = None
            elif k == 'toBox':
                inStub = stubAhead[0] if stubAhead else None
                check(inStub in DEPOT_ENDS, name + ': toBox not facing a depot')
                r.entryMs, r.entrySpeed = 600, 70
                r.entryPath = [[70, 70, 600]]
                entered.append([tuple(x) for x in r.entryPath])
            elif k == 'waitGreen':
                check(node == tableMap.START and inStub is None, name + ': waitGreen away from the start box (%s)' % node)
                state['waited'] = True
        flush()
        if inStub is None:
            check((state['node'], state['h']) == (m.node, m.heading),
                  name + ': robot really at %s facing %s, Mission thinks %s facing %s'
                  % (state['node'], 'NESW'[state['h']], m.node, 'NESW'[m.heading]))
        check(m.carrying == (carrying if carrying in ('north', 'south') and m.pending == 'deliver' else m.carrying),
              name + ': carrying not tracked')
        now += int(mm / mmPerMs) + pieceOverheadMs
        route = m.next(r, now)
    check(state['node'] == tableMap.START and inStub is None, name + ': run did not end at Start (ended at %s)' % state['node'])
    return delivered, m, now, pieces


if __name__ == '__main__':
    table = {'FB3L': 'north', 'FB2L': 'dummy', 'FB1R': 'south', 'LB21': 'south', 'RB11': 'dummy', 'RB51': 'north'}
    delivered, m, t, pieces = play('four blocks', table)
    check(sorted(delivered) == ['north', 'north', 'south', 'south'], 'four blocks: delivered %s' % delivered)
    check(m.bayState['FB2L'] == 'dummy' and m.bayState['RB11'] == 'dummy', 'four blocks: dummies not kept')
    check(all(v == 1 for v in m.depotUses.values()) and len(m.depotUses) == 4,
          'four blocks: each depot should get one block, got %s' % m.depotUses)
    print('1. four blocks + 2 dummies: delivered %s in %d pieces, ended phase %d' % (delivered, pieces, m.phase))

    table2 = dict(table)
    table2['RB61'] = 'south'          # lowerRight: RB5 delivers first, RB6 only found in phase 2
    delivered2, m2, t2, pieces2 = play('extra block', table2)
    check(len(delivered2) == 5, 'extra block: delivered %s' % delivered2)
    print('2. extra block found in phase 2: delivered %d blocks in %d pieces' % (len(delivered2), pieces2))

    table3 = {'FB3L': 'north', 'FB1R': 'south', 'RB51': 'north'}
    delivered3, m3, t3, pieces3 = play('missing layer', table3)
    check(len(delivered3) == 3, 'missing layer: delivered %s' % delivered3)
    print('3. one layer empty: delivered %d, went home after %d pieces' % (len(delivered3), pieces3))

    delivered4, m4, t4, pieces4 = play('time limit', table, runLimitMs=300000, mmPerMs=0.12, pieceOverheadMs=4000)
    check(len(delivered4) >= 3, 'time limit: only %d delivered' % len(delivered4))
    check(t4 <= 300000, 'time limit: finished at %d ms, after the 5 minutes' % t4)
    print('4. 5-minute limit: delivered %d, home at %.0f s' % (len(delivered4), t4 / 1000))

    delivered5, m5, t5, pieces5 = play('two blocks', {'FB3L': 'north', 'RB51': 'south'}, runLimitMs=300000, mmPerMs=0.12)
    check(len(delivered5) == 2, 'two blocks: delivered %s' % delivered5)
    print('5. only 2 blocks exist: delivered %d, ended at %.0f s (home rule needs 3)' % (len(delivered5), t5 / 1000))

    # route to FB1R refused right after a delivery (a depot exit is pending): the exit must survive
    delivered6, m6, t6, pieces6 = play('refused bay', table, refuse='FB1R')
    check(len(delivered6) == 4, 'refused bay: delivered %s' % delivered6)
    print('6. a refused route keeps the pending exit: delivered %d in %d pieces' % (len(delivered6), pieces6))

    # the old retrace exit for lower racks still works (lowerBackupMs None)
    delivered8, m8, t8, pieces8 = play('retrace exits', table, spinOut=False)
    check(len(delivered8) == 4, 'retrace exits: delivered %s' % delivered8)
    print('8. lower racks with retrace exits: delivered %d' % len(delivered8))

    # park instead of the deck: after the lower racks the last piece is Start, waitGreen,
    # face the ramp, follow 1 (box front edge), back up, rotate - and then the run is over
    for parkTable, wantDelivered in (({'LB21': 'north', 'RB31': 'south', 'FB2L': 'north'}, 2),
                                      ({'LB21': 'north'}, 1)):
        g9 = TableGraph(tableMap.EDGES)
        m9 = Mission(g9, RouteBuilder(g9, OFFSET, MARGIN, ADV_MS, ADV_SPEED), tableMap.BAYS, tableMap.DEPOTS, tableMap.START,
                     tableMap.UPPER_LAYERS, ['lowerLeft', 'lowerRight', 'upperLeft', 'upperRight'], N, 10 ** 9, 1.2, 3, 1.0, None,
                     400, 35, None, None, 430, 850, 0.7, 100, True)
        route, t9, pieces9, last = m9.start(0), 0, 0, None
        while route is not None and pieces9 < 200:
            pieces9 += 1
            last = route
            check(not [x for x in route if x[0] in ('approach',)] or m9.targetBay not in m9.upperBays,
                  '9. park: went into a deck bay %s' % m9.targetBay)
            fr = FakeRunner()
            blk = parkTable.get(m9.targetBay) if m9.pending == 'pick' else None
            fr.objectOutcome = 'block' if blk else 'empty'
            fr.polarity = blk
            fr.entryPath = [[35, 35, 2000]] if m9.pending == 'pick' else [[85, 85, 300]]
            t9 += 20000
            route = m9.next(fr, t9)
        tail = last[last.index(('waitGreen',)):] if ('waitGreen',) in last else []
        check(m9.delivered == wantDelivered, '9. park: delivered %d, want %d' % (m9.delivered, wantDelivered))
        check(1 <= len(tail) <= 2 and (len(tail) == 1 or tail[1][0] in ('pivot', 'spin')),
              '9. park: last piece should be waitGreen then only the turn to face the ramp - got %s' % (tail,))
        check(m9.node == tableMap.START and m9.heading == N, '9. park: should end on Start facing the ramp, got %s %s' % (m9.node, m9.heading))
        check(route is None, '9. park: the run must end after parking')
        print('9. park instead of deck: delivered %d, last piece %s' % (m9.delivered, tail))

    # ramp kick: with the kick on, the ONLY change to any route is the climb after waitGreen,
    # split into follow 1 (box edge) + followFor + kick retrace + follow the rest. Same tables,
    # same runner results, with and without the kick: everything else must be identical.
    KICK = ((100, -100, 80), (-100, 100, 80), (100, 100, 300))
    rnd = random.Random(10)
    climbs = 0
    for trial in range(300):
        tbl = {}
        for L in ('lowerLeft', 'lowerRight', 'upperLeft', 'upperRight'):
            if rnd.random() < 0.8:
                tbl[rnd.choice(tableMap.BAYS[L][:4])] = rnd.choice(['north', 'south'])
        ms = []
        for kick in (None, KICK):
            gk = TableGraph(tableMap.EDGES)
            ms.append(Mission(gk, RouteBuilder(gk, OFFSET, MARGIN, ADV_MS, ADV_SPEED), tableMap.BAYS, tableMap.DEPOTS,
                              tableMap.START, tableMap.UPPER_LAYERS, ['lowerLeft', 'lowerRight', 'upperLeft', 'upperRight'],
                              N, 10 ** 9, 1.2, 3, 1.0, None, 400, 35, None, None, 430, 850, 0.7, 100, False,
                              4000 if kick else None, kick))
        a, b = ms[0].start(0), ms[1].start(0)
        t = 0
        for piece in range(80):
            if a is None or b is None:
                check(a is None and b is None, '10. kick: one mission ended early')
                break
            if ('waitGreen',) in a:
                w = a.index(('waitGreen',))
                f = [j for j in range(w + 1, len(a)) if a[j][0] == 'follow'][0]
                n = a[f][1]
                want = a[:f] + [('follow', 1, 'any', 100), ('followFor', 4000, 100), ('retrace', KICK),
                                ('follow', n - 1, 'any', 100)] + a[f + 1:]
                check(n >= 2 and b == want, '10. kick: climb not split as expected:\n  %s\n  %s' % (a, b))
                climbs += 1
            else:
                check(a == b, '10. kick changed a route without a climb:\n  %s\n  %s' % (a, b))
            check(ms[0].pending == ms[1].pending and ms[0].targetBay == ms[1].targetBay, '10. kick: missions diverged')
            blk = tbl.get(ms[0].targetBay) if ms[0].pending == 'pick' else None
            frs = []
            for _ in range(2):
                fr = FakeRunner()
                fr.objectOutcome = 'block' if blk else 'empty'
                fr.polarity = blk
                fr.entryPath = [[35, 35, 2000]] if ms[0].pending == 'pick' else [[85, 85, 300]]
                frs.append(fr)
            if blk:
                tbl.pop(ms[0].targetBay)
            t += 20000
            a, b = ms[0].next(frs[0], t), ms[1].next(frs[1], t)
    check(climbs >= 100, '10. kick: too few climbs exercised (%d)' % climbs)
    print('10. ramp kick changes only the climb: %d climbs over 300 tables' % climbs)

    # deck exits use their own scale: one pick at FB1L with exitTimeScaleUpper 0.5
    g2 = TableGraph(tableMap.EDGES)
    m7 = Mission(g2, RouteBuilder(g2, OFFSET, MARGIN, ADV_MS, ADV_SPEED), tableMap.BAYS, tableMap.DEPOTS, tableMap.START,
                 tableMap.UPPER_LAYERS, ['upperLeft', 'lowerLeft'], N, 10 ** 9, 1.2, 3, 1.0, 0.5)
    m7.start(0)
    fr = FakeRunner()
    fr.objectOutcome, fr.entryPath = 'empty', [[35, 35, 1000], [35, 17, 200]]
    nxt = m7.next(fr, 1000)
    check(nxt[0] == ('retrace', ((-35, -17, 100), (-35, -35, 500))), '7. deck exit should be scaled by 0.5, got %s' % (nxt[0],))
    print('7. deck bay exit uses EXIT_TIME_SCALE_UPPER')

    print()
    print('%d checks' % checks)
    if failures:
        print('%d FAILED:' % len(failures))
        for f in failures[:30]:
            print('  - ' + f)
        sys.exit(1)
    print('ALL PASSED')