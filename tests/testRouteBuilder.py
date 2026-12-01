# EXHAUSTIVE OFF-ROBOT TEST of the map, the shortest-path search and the
# route translator. Runs on a laptop with ordinary Python (not on the Pico):
#
#     python tests/testRouteBuilder.py          (from the repo's top folder)
#
# What it proves, if it ends with "ALL PASSED":
#   1. The map is self-consistent (no node has two lines in one direction,
#      every named bay/depot exists, the drivable lines form one connected tree).
#   2. shortestPath returns a valid, drivable, correctly measured path between
#      EVERY pair of drivable nodes, and returns None for unreachable ones.
#   3. RouteBuilder.build, for every place the robot can stand (every drivable
#      node) facing every line at that node, to every place the Mission can
#      ask for (every bay end, every depot box, Start, and every junction):
#        - either builds a route, or refuses only for the one legitimate reason
#          (driving straight on into a dead end);
#        - and every route it builds, when DRIVEN in an independent simulation
#          of the robot (its own junction physics, not the translator's
#          code), arrives at exactly the right place with the right heading,
#          never leaves a drivable line, never counts a junction it can't see,
#          never spins onto a line too short to catch, and still works when
#          each stop/turn lands up to 14 mm early or late.
#   4. The hand-tuned GRAB routes are reproduced exactly (regression).
#   5. Which sensor offsets the whole table is safe for (so re-measuring the
#      robot can't silently break routes).
# If anything fails it prints the exact path, start heading and reason.

import sys

sys.path.insert(0, '.')
sys.path.insert(0, './mission')

import tableMap
from tableGraph import TableGraph
from routeBuilder import RouteBuilder

N, E, S, W = 0, 1, 2, 3
NAME = 'NESW'

import config
SENSOR_OFFSET_MM = config.SENSOR_OFFSET_MM   # the same values main gives the translator
MARGIN_MM = config.ROUTE_MARGIN_MM
ADVANCE_MS = config.JUNCTION_ADVANCE_MS
ADVANCE_SPEED = config.TURN_SPEED
REFERENCE_OFFSET_MM = 132    # the regression cases below were recorded at this offset

STOP_ERRORS_MM = (-14, 0, 14)  # how far early/late a turn or stop may land
TAPE_HALF_MM = 5               # half the tape width: a junction this close to the sensors is "under" them
LAND_TOLERANCE_MM = 12         # creep must put the axle this close to the junction

failures = []
checks = 0


def fail(message):
    failures.append(message)


def check(condition, message):
    global checks
    checks += 1
    if not condition:
        fail(message)


# ------------------------------------------------------------------ map -----
def buildAdjacency(edges):
    adj = {}
    for a, b, h, length, drivable in edges:
        adj.setdefault(a, []).append((b, h, length, drivable))
        adj.setdefault(b, []).append((a, (h + 2) % 4, length, drivable))
    return adj


ADJ = buildAdjacency(tableMap.EDGES)
DRIVABLE_NODES = sorted({n for a, b, h, l, d in tableMap.EDGES if d for n in (a, b)})


def testMap():
    for node, branches in ADJ.items():
        headings = [h for _, h, _, _ in branches]
        check(len(headings) == len(set(headings)), 'map: %s has two lines in the same direction' % node)
        for nb, h, length, d in branches:
            check(length > 0, 'map: zero/negative length %s-%s' % (node, nb))
    for layer, bays in tableMap.BAYS.items():
        check(len(bays) == tableMap.BAYS_PER_RACK, 'map: %s has %d bays' % (layer, len(bays)))
        for bay in bays:
            check(bay in ADJ, 'map: bay %s missing' % bay)
            check(len(ADJ.get(bay, [])) == 1, 'map: bay end %s is not a dead end' % bay)
    for pole, depots in tableMap.DEPOTS.items():
        for depot in depots:
            check(depot in ADJ, 'map: depot %s missing' % depot)
            check(len(ADJ.get(depot, [])) == 1, 'map: depot end %s is not a dead end' % depot)
    check(tableMap.START in ADJ, 'map: START missing')
    drivableEdges = [e for e in tableMap.EDGES if e[4]]
    check(len(drivableEdges) == len(DRIVABLE_NODES) - 1,
          'map: drivable lines are not a tree (%d nodes, %d edges)' % (len(DRIVABLE_NODES), len(drivableEdges)))
    seen = {tableMap.START}
    todo = [tableMap.START]
    while todo:
        n = todo.pop()
        for nb, h, l, d in ADJ[n]:
            if d and nb not in seen:
                seen.add(nb)
                todo.append(nb)
    check(seen == set(DRIVABLE_NODES), 'map: drivable lines are not all connected')


# -------------------------------------------------------- shortest path -----
def treePath(a, b):
    prev = {a: None}
    todo = [a]
    while todo:
        n = todo.pop(0)
        for nb, h, l, d in ADJ[n]:
            if d and nb not in prev:
                prev[nb] = n
                todo.append(nb)
    if b not in prev:
        return None
    path = [b]
    while prev[path[-1]] is not None:
        path.append(prev[path[-1]])
    return path[::-1]


def testShortestPath(graph):
    for a in DRIVABLE_NODES:
        for b in DRIVABLE_NODES:
            result = graph.shortestPath(a, b)
            if result is None:
                fail('shortestPath(%s, %s) returned None' % (a, b))
                continue
            path, dist = result[0], result[1]
            check(path[0] == a and path[-1] == b, 'shortestPath(%s, %s) ends wrong: %s' % (a, b, path))
            check(len(path) == len(set(path)), 'shortestPath(%s, %s) repeats a node' % (a, b))
            total = 0
            for x, y in zip(path, path[1:]):
                link = [e for e in ADJ[x] if e[0] == y]
                check(len(link) == 1 and link[0][3], 'shortestPath(%s, %s) uses non-existent/non-drivable %s-%s' % (a, b, x, y))
                if link:
                    total += link[0][2]
            check(total == dist, 'shortestPath(%s, %s) distance %s, edges sum to %s' % (a, b, dist, total))
            check(path == treePath(a, b), 'shortestPath(%s, %s) differs from the unique tree path' % (a, b))
    island = TableGraph(tableMap.EDGES + [('IslandA', 'IslandB', N, 100, True)])
    check(island.shortestPath('Start', 'IslandA') is None, 'shortestPath to an unreachable node should be None')
    boxOnly = graph.shortestPath('StartBF', 'RC')
    check(boxOnly is not None and 'StartBFR' not in boxOnly[0], 'shortestPath used the non-drivable box outline')


# --------------------------------------------- independent robot model -----
def sideLabel(node, heading):
    left = right = False
    for nb, h, l, d in ADJ[node]:
        rel = (h - heading) % 4
        if rel == 1:
            right = True
        elif rel == 3:
            left = True
    if left and right:
        return 'both'
    if left:
        return 'left'
    if right:
        return 'right'
    return None


def lineAhead(node, heading):
    # nodes straight ahead along `heading`, with cumulative distance and whether every piece is drivable
    out = []
    d = 0
    allDrivable = True
    while True:
        nxt = [e for e in ADJ[node] if e[1] == heading]
        if not nxt:
            return out
        nb, h, l, dr = nxt[0]
        d += l
        allDrivable = allDrivable and dr
        out.append((nb, d, allDrivable))
        node = nb


def drive(steps, startNode, startHeading, stopError):
    # Returns (finalNode, finalHeading, faceIntoStub) or raises AssertionError with a reason.
    node = startNode           # node the axle is on (within tolerance)
    heading = startHeading
    sensorsOn = None           # set after a follow: node the sensors stopped on
    for i, step in enumerate(steps):
        kind = step[0]
        where = 'step %d %s' % (i, step)
        if kind == 'follow':
            count, side = step[1], step[2]
            assert sensorsOn is None, where + ': follow straight after a follow'
            assert count >= 1, where + ': follow with count < 1 never ends'
            assert side in ('left', 'right', 'both', 'any'), where + ': bad side'
            sensorPos = SENSOR_OFFSET_MM + stopError
            seen = 0
            stopped = None
            for nb, d, drivable in lineAhead(node, heading):
                if d <= sensorPos + TAPE_HALF_MM:
                    continue                      # behind or under the sensors at the start: never counted
                assert drivable, where + ': drives along a non-drivable line to ' + nb
                if sideLabel(nb, heading) == side or (side == 'any' and sideLabel(nb, heading) is not None):
                    seen += 1
                    if seen == count:
                        stopped = nb
                        break
            assert stopped is not None, where + ': ran out of line before counting %d %s junctions' % (count, side)
            sensorsOn = stopped
        elif kind == 'turn':
            assert sensorsOn is not None, where + ': turn without a follow before it'
            node = sensorsOn                      # the turn's advance brings the axle onto the junction
            sensorsOn = None
            delta = 1 if step[1] == 'right' else 3
            heading = (heading + delta) % 4
            line = [e for e in ADJ[node] if e[1] == heading]
            assert line and line[0][3], where + ': no drivable line %s at %s' % (NAME[heading], node)
        elif kind == 'pivot':
            assert sensorsOn is None, where + ': pivot straight after a follow (axle not on the junction)'
            delta = 1 if step[1] == 'right' else 3
            heading = (heading + delta) % 4
            line = [e for e in ADJ[node] if e[1] == heading]
            assert line and line[0][3], where + ': no drivable line %s at %s' % (NAME[heading], node)
        elif kind == 'spin':
            assert sensorsOn is None, where + ': spin straight after a follow'
            heading = (heading + 2) % 4
            ahead = lineAhead(node, heading)
            assert ahead and ahead[0][2], where + ': no drivable line to spin onto at ' + node
            assert ahead[-1][1] >= SENSOR_OFFSET_MM + abs(stopError) + TAPE_HALF_MM, \
                where + ': line after the spin is too short for the sensors to catch'
        elif kind == 'drive':
            ms, speed = step[1], step[2]
            assert speed > 0, where + ': reversing is not part of a translated route'
            moved = ms * SENSOR_OFFSET_MM / ADVANCE_MS
            if sensorsOn is not None:
                # final advance after a follow: sensors were on the junction, axle comes up to it
                assert abs(moved - SENSOR_OFFSET_MM) <= LAND_TOLERANCE_MM, where + ': final advance is not one sensor offset'
                node = sensorsOn
                sensorsOn = None
            else:
                # creep: must land on a junction
                landed = None
                for nb, d, drivable in lineAhead(node, heading):
                    if abs(d - moved) <= LAND_TOLERANCE_MM:
                        assert drivable, where + ': creeps along a non-drivable line'
                        landed = nb
                        break
                    if d > moved + LAND_TOLERANCE_MM:
                        break
                assert landed is not None, where + ': creep of %.0f mm does not land on a junction' % moved
                node = landed
        else:
            raise AssertionError(where + ': unknown step type for a translated route')
    assert sensorsOn is None, 'route ends after a follow with no turn/advance (axle short of the junction)'
    return node, heading


# ------------------------------------------------------------- builder -----
def isStraightIntoDeadEnd(path):
    if len(path) < 3 or len(ADJ[path[-1]]) != 1:
        return False
    last = [e for e in ADJ[path[-2]] if e[0] == path[-1]][0][1]
    before = [e for e in ADJ[path[-3]] if e[0] == path[-2]][0][1]
    return last == before


def legitimateRefusal(path, startHeading, message, offset):
    # True if the translator was RIGHT to refuse this route (checked independently)
    if 'dead end' in message:
        return isStraightIntoDeadEnd(path)
    if 'U-turn' in message:
        first = [e for e in ADJ[path[0]] if e[0] == path[1]][0][1]
        if (first - startHeading) % 4 != 2:
            return False
        ahead = lineAhead(path[0], first)
        return (ahead[-1][1] if ahead else 0) < offset + MARGIN_MM
    return False


def testBuilder(builder):
    targets = set(DRIVABLE_NODES)
    built = 0
    refusedOk = 0
    for startNode in DRIVABLE_NODES:
        if len(ADJ[startNode]) == 1:
            continue                      # robot is never "standing on" a stub end between route pieces
        for _, startHeading, _, _ in ADJ[startNode]:
            for goal in sorted(targets):
                res = GRAPH.shortestPath(startNode, goal)
                path = res[0]
                where = 'build(%s .. %s, facing %s)' % (startNode, goal, NAME[startHeading])
                straightIntoDeadEnd = isStraightIntoDeadEnd(path)
                try:
                    steps, finalHeading = builder.build(path, startHeading)
                except ValueError as err:
                    if legitimateRefusal(path, startHeading, str(err), SENSOR_OFFSET_MM):
                        refusedOk += 1
                    else:
                        fail(where + ' raised: %s   path=%s' % (err, path))
                    continue
                except Exception as err:
                    fail(where + ' crashed with %s: %s   path=%s' % (type(err).__name__, err, path))
                    continue
                if straightIntoDeadEnd:
                    fail(where + ' should refuse (straight into a dead end) but built %s' % steps)
                    continue
                built += 1
                if len(path) < 2:
                    check(steps == [] and finalHeading == startHeading, where + ' should be empty')
                    continue
                for step in steps:
                    check(step[0] in ('follow', 'turn', 'pivot', 'spin', 'drive'), where + ' unknown step %s' % (step,))
                    if step[0] == 'follow':
                        check(isinstance(step[1], int) and step[1] >= 1, where + ' bad follow count %s' % (step,))
                    if step[0] == 'drive':
                        check(isinstance(step[1], int) and step[1] > 0, where + ' bad drive time %s' % (step,))
                isStub = len(ADJ[goal]) == 1
                expectNode = path[-2] if isStub else goal
                lastEdge = [e for e in ADJ[path[-2]] if e[0] == goal][0]
                expectHeading = lastEdge[1]
                check(finalHeading == expectHeading,
                      where + ' returned heading %s, expected %s' % (NAME[finalHeading], NAME[expectHeading]))
                for err in STOP_ERRORS_MM:
                    try:
                        endNode, endHeading = drive(steps, startNode, startHeading, err)
                        check(endNode == expectNode and endHeading == expectHeading,
                              where + ' with %+d mm stop error ends at %s facing %s, expected %s facing %s   steps=%s'
                              % (err, endNode, NAME[endHeading], expectNode, NAME[expectHeading], steps))
                    except AssertionError as reason:
                        fail(where + ' with %+d mm stop error: %s   steps=%s' % (err, reason, steps))
    return built, refusedOk


def testRegression(builder):
    # counts are of EVERY crossing ('any'), box outline included (since 1 Dec)
    cases = [
        (['Start', 'StartBR', 'RC', 'RD1', 'RD2', 'RB1', 'RB2', 'RB3', 'RB31'], E,
         [('follow', 2, 'any'), ('turn', 'left'), ('follow', 5, 'any'), ('turn', 'left')], W),
        (['RB3', 'RB2', 'RB1', 'RD2', 'RD21'], W,
         [('pivot', 'left'), ('follow', 2, 'any'), ('turn', 'right')], W),
        (['RD2', 'RD1', 'RC', 'StartBR', 'Start'], W,
         [('pivot', 'left'), ('follow', 2, 'any'), ('turn', 'right'), ('follow', 2, 'any'), ('drive', 860, 70)], W),
        (['RB1', 'RB2', 'RB21'], W,
         [('pivot', 'right'), ('drive', 619, 70), ('pivot', 'left')], W),   # 95 mm x 860 / 132
        (['Start', 'StartBL', 'LC', 'LD1', 'LD2', 'LB1', 'LB2', 'LB3', 'LB31'], W,
         [('follow', 2, 'any'), ('turn', 'right'), ('follow', 5, 'any'), ('turn', 'right')], E),
    ]
    for path, heading, expSteps, expHeading in cases:
        steps, final = builder.build(path, heading)
        check(steps == expSteps and final == expHeading,
              'regression %s..%s: got %s %s, expected %s %s' % (path[0], path[-1], steps, NAME[final], expSteps, NAME[expHeading]))


def testSimulatorCatchesMistakes():
    # The simulated drive must REJECT deliberately wrong routes, otherwise a pass means nothing.
    good = ([('follow', 1, 'left'), ('turn', 'left'), ('follow', 5, 'left'), ('turn', 'left')], 'Start', E, 'RB3', W)
    steps, node, heading, endNode, endHeading = good
    check(drive(steps, node, heading, 0) == (endNode, endHeading), 'simulator: the known-good GRAB piece should pass')
    wrong = [
        ([('follow', 1, 'left'), ('turn', 'left'), ('follow', 4, 'left'), ('turn', 'left')], 'count one short'),
        ([('follow', 2, 'left'), ('turn', 'left')], 'counting the start-box crossing as left'),
        ([('follow', 1, 'left'), ('turn', 'right')], 'turning onto a line that does not exist'),
        ([('follow', 1, 'any'), ('turn', 'left')], 'unsupported side'),
        ([('pivot', 'left'), ('drive', 500, 70)], 'creep that lands between junctions'),
        ([('follow', 1, 'left')], 'ending after a follow with the axle short of the junction'),
    ]
    for steps, why in wrong:
        try:
            result = drive(steps, 'Start', E, 0)
            check(result != (endNode, endHeading), 'simulator failed to catch: ' + why)
        except AssertionError:
            pass
    creepMs = int(round(95 * ADVANCE_MS / SENSOR_OFFSET_MM))
    creepHop = [('pivot', 'right'), ('drive', creepMs, ADVANCE_SPEED), ('pivot', 'left')]
    check(drive(creepHop, 'RB1', W, 0) == ('RB2', W), 'simulator: the %d ms creep should land on RB2' % creepMs)
    try:
        drive([('pivot', 'right'), ('follow', 1, 'left')], 'RB1', W, 0)
        fail('simulator failed to catch: following to a junction that is behind the sensors')
    except AssertionError:
        pass


def testEdgeCases(builder):
    check(builder.build([], N) == ([], N) or tuple(builder.build([], N)) == ([], N), 'empty path')
    check(tuple(builder.build(['RC'], E)) == ([], E), 'single-node path')
    for bad in (0, 2, 4, -1):
        try:
            builder._turnName(bad)
            fail('_turnName(%d) should raise' % bad)
        except ValueError:
            pass
    check(builder._turnName(1) == 'right' and builder._turnName(3) == 'left', '_turnName 1/3')


def offsetSweep():
    safe = []
    unsafe = {}
    for offset in range(100, 181):
        b = RouteBuilder(GRAPH, offset, MARGIN_MM, ADVANCE_MS, ADVANCE_SPEED)
        problem = None
        for startNode in DRIVABLE_NODES:
            if len(ADJ[startNode]) == 1:
                continue
            for _, h, _, _ in ADJ[startNode]:
                for goal in DRIVABLE_NODES:
                    path = GRAPH.shortestPath(startNode, goal)[0]
                    try:
                        b.build(path, h)
                    except ValueError as err:
                        if not legitimateRefusal(path, h, str(err), offset):
                            problem = '%s..%s facing %s: %s' % (startNode, goal, NAME[h], str(err) or 'junction in the ambiguous zone')
                            break
                if problem:
                    break
            if problem:
                break
        if problem:
            unsafe[offset] = problem
        else:
            safe.append(offset)
    return safe, unsafe


GRAPH = TableGraph(tableMap.EDGES)
BUILDER = RouteBuilder(GRAPH, SENSOR_OFFSET_MM, MARGIN_MM, ADVANCE_MS, ADVANCE_SPEED)

print('1. map ...')
testMap()
print('2. shortestPath, every pair of %d drivable nodes ...' % len(DRIVABLE_NODES))
testShortestPath(GRAPH)
print('3. build + simulated drive, every start, heading and goal, %d stop errors each ...' % len(STOP_ERRORS_MM))
built, refusedOk = testBuilder(BUILDER)
print('   %d routes built and driven, %d correctly refused (straight into a dead end, or a U-turn onto a line too short)' % (built, refusedOk))
print('4. regression against the tested GRAB routes (reference offset %d) ...' % REFERENCE_OFFSET_MM)
testRegression(RouteBuilder(GRAPH, REFERENCE_OFFSET_MM, MARGIN_MM, 860, 70))   # recorded at 132 mm, 860 ms, speed 70
testEdgeCases(BUILDER)
testSimulatorCatchesMistakes()
print('5. sensor offsets the whole table is safe for ...')
safe, unsafe = offsetSweep()
if safe:
    runs = []
    lo = prev = safe[0]
    for v in safe[1:] + [None]:
        if v is None or v != prev + 1:
            runs.append('%d-%d' % (lo, prev))
            if v is not None:
                lo = v
        if v is not None:
            prev = v
    print('   safe offsets (mm): ' + ', '.join(runs))
for offset in sorted(unsafe)[:3]:
    print('   e.g. offset %d refuses: %s' % (offset, unsafe[offset]))
check(SENSOR_OFFSET_MM in safe, 'the configured sensor offset %d is NOT safe on this table' % SENSOR_OFFSET_MM)

print()
print('%d checks' % checks)
if failures:
    print('%d FAILED:' % len(failures))
    for f in failures[:40]:
        print('  - ' + f)
    if len(failures) > 40:
        print('  ... and %d more' % (len(failures) - 40))
    sys.exit(1)
print('ALL PASSED')