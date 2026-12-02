from utime import ticks_diff
from runLog import log


class Mission:
    # Decides what the robot does next. Each time a Runner finishes its route,
    # main calls next(runner, now); the Mission reads the results, updates what
    # it knows about the table, and returns the next route (a list of step
    # tuples), or None when the run is over.
    #
    # Pieces:
    #   pick    : [exit] + route to the next bay + [liftRack] approach, grip, identify
    #             -> block (polarity / dummy) or empty (approach reached the end of the line)
    #   deliver : [lift] + exit + route to the depot + toBox, lower, release
    # Lift heights: upper-deck blocks are gripped with the lift down, then lifted.
    # Lower-rack blocks sit higher: the lift goes to rack height BEFORE approach and the
    # block is carried at that height (no lift). A dummy / nothing gripped in a lower
    # rack is released at rack height (back on the shelf) and the lift is lowered only
    # after reversing out, so open jaws never come down inside the bay.
    #   home    : [exit] + route to Start
    # Every piece ends with the axle on a junction or inside a stub; stub exits retrace
    # the way in (the Runner records the wheel commands of approach/toBox; the exit plays
    # them backwards, negated, x EXIT_TIME_SCALE), done at the start of the following piece.

    def __init__(self, graph, builder, bays, depots, startNode, upperLayers, searchOrder, startHeading,
                 runLimitMs, homeFactor, minForHome, exitTimeScale, exitTimeScaleUpper=None,
                 lowerBackupMs=None, lowerBackupSpeed=None, lowerExitCreepMs=None, lowerExitCreepBlockMs=None,
                 carryTurnAdvanceMs=None, deckPivotMinMs=None, deckSearchFrac=None, rampSpeed=None,
                 parkAtStart=False, rampClimbMs=None, rampKick=None):
        self.graph = graph
        self.builder = builder
        self.bays = bays
        self.depots = depots
        self.startNode = startNode
        self.upperLayers = upperLayers
        self.searchOrder = searchOrder
        self.runLimitMs = runLimitMs
        self.homeFactor = homeFactor
        self.minForHome = minForHome
        self.exitTimeScale = exitTimeScale            # lower-rack bays and depots
        self.exitTimeScaleUpper = exitTimeScale if exitTimeScaleUpper is None else exitTimeScaleUpper   # deck bays
        # lower racks leave by turning round instead of retracing: back up lowerBackupMs at
        # lowerBackupSpeed, spin 180, follow the bay line out to the junction (None = retrace)
        self.lowerBackupMs = lowerBackupMs
        self.lowerBackupSpeed = lowerBackupSpeed
        self.depotUses = {}            # deliveries made into each depot this run
        # park instead of the deck (False = go up to the deck as normal): when the next target
        # would be a deck bay, go to Start, wait for green, turn to face the ramp - run over
        self.parkAtStart = parkAtStart
        self.deckSearchFrac = deckSearchFrac   # deck turns/pivots/spins: search speed fraction (None = normal)
        self.rampSpeed = rampSpeed             # line-follow speed for the climb up the ramp (None = normal)
        self.rampClimbMs = rampClimbMs         # climb: follow this long past the start box edge, then the kick
        self.rampKick = rampKick               # crest kick segments (None = climb in one follow, no kick)
        self.exitFromDeck = False
        self.deckPivotMinMs = deckPivotMinMs   # pivots ON the deck ignore lines longer (cross lines run both sides)
        self.carryTurnAdvanceMs = carryTurnAdvanceMs   # junction-turn creep while carrying (block sticks out; None = normal)
        self.lowerExitCreepMs = lowerExitCreepMs    # creep onto the junction after following out (None = normal advance)
        self.lowerExitCreepBlockMs = lowerExitCreepBlockMs   # the same when carrying a block (None = lowerExitCreepMs)

        self.upperBays = set()
        for layer in upperLayers:
            for bay in bays[layer]:
                self.upperBays.add(bay)
        self.deckNodes = set()            # junctions the deck bays branch off (where deck pivots happen)
        for bay in self.upperBays:
            for branch in graph.branches(bay):
                self.deckNodes.add(branch[0])

        self.node = startNode
        self.heading = startHeading
        self.bayState = {}
        for layer in bays:
            for bay in bays[layer]:
                self.bayState[bay] = 'unchecked'
        self.phase = 1
        self.delivered = 0
        self.carrying = None          # 'north'/'south' while a real block is in the jaws (for the red/green LED)
        self.targetLayer = None
        self.targetBay = None
        self.pending = None
        self.exit = None
        self.liftRaised = False       # lift at rack height (stays up between lower bays; lowered only when needed)
        self.runStart = 0
        self.mmDone = 0
        self.pieceMm = 0

    # ------------------------------------------------------------ public ----
    def start(self, now):
        self.runStart = now
        self.pieceMm = 0
        return self._searchOrHome(now)

    def next(self, runner, now):
        self.mmDone += self.pieceMm
        self.pieceMm = 0

        if self.pending == 'pick':
            if self.lowerBackupMs is not None:
                # every bay (lower racks AND deck): back up, spin 180, follow the bay line out
                self.exit = 'spinOut'
                self.exitFromDeck = self.targetBay in self.upperBays
                self.heading = (self.heading + 2) % 4     # comes out of the bay facing the other way
            elif self.targetBay in self.upperBays:
                self._setExit(runner, self.exitTimeScaleUpper)
            else:
                self._setExit(runner, self.exitTimeScale)
            if runner.objectOutcome != 'block':
                # approach reached the end of the line: the Runner stopped there, the jaws
                # never closed; the lift stays where it is for the next bay
                self.bayState[self.targetBay] = 'empty'
                return self._searchOrHome(now)
            if runner.polarity is None:
                # a dummy (or the end wall of a deck bay): open the jaws where we are
                self.bayState[self.targetBay] = 'dummy'
                return [('release',)] + self._searchOrHome(now)
            self.pending = 'deliver'
            self.carrying = runner.polarity
            depot = self._pickDepot(runner.polarity)
            if self.targetBay in self.upperBays:
                lift = [('lift',)]
            else:
                lift = []            # lower rack: already carrying at rack height
            onDeck = self.node in self.deckNodes
            route = (lift + self._exitSteps() + self._carryTurns(self._deckSteps(self._goTo(depot), onDeck, False))
                     + [('toBox',), ('lower',), ('release',)])
            self.liftRaised = False          # the delivery ends with the lift down
            return route

        if self.pending == 'deliver':
            self._setExit(runner, self.exitTimeScale)
            self.delivered += 1
            self.carrying = None
            self.bayState[self.targetBay] = 'delivered'
            if self.phase == 1 and self.delivered >= len(self.searchOrder):
                self.phase = 2
            if self.phase == 2:
                self._clearForNextBlock()
            return self._searchOrHome(now)

        return None   # pending == 'home': the run is over

    # ----------------------------------------------------------- choosing ---
    def _searchOrHome(self, now):
        exits = self._exitSteps()     # taken once: a refused bay below must not lose the reverse
        while True:
            choice = self._nextBay()
            if choice is None and self.phase == 1:
                # every bay looked at without finding all four: search again for missed blocks
                self.phase = 2
                self._clearForNextBlock()
                choice = self._nextBay()
            if choice is None:
                return self._home(exits)
            layer, bay = choice
            if bay in self.upperBays and self.parkAtStart:
                return self._park(exits)
            if self.delivered >= self.minForHome and not self._enoughTime(bay, now):
                return self._home(exits)
            savedNode, savedHeading, savedMm = self.node, self.heading, self.pieceMm
            try:
                # no long-range check (the ToF can't tell a block from the back of the
                # bay from the junction): drive in; approach stops at a block or at the
                # end of the line (= empty), and the pick branch below handles both
                lowerFirst = []
                if self.liftRaised and bay in self.upperBays:
                    lowerFirst = [('lower',)]         # deck blocks are gripped with the lift down
                onDeck = self.node in self.deckNodes
                route = (exits + lowerFirst + self._deckSteps(self._goTo(bay), onDeck, bay in self.upperBays)
                         + self._pickSteps(bay))
            except ValueError as err:
                log('route to %s refused (%s) - skipping it' % (bay, err))
                self.node, self.heading, self.pieceMm = savedNode, savedHeading, savedMm
                self.bayState[bay] = 'empty'
                continue
            self.targetLayer = layer
            self.targetBay = bay
            self.pending = 'pick'
            return route

    def _pickSteps(self, bay):
        # called only once the route to the bay is built, so the lift state stays true
        if bay in self.upperBays:
            self.liftRaised = False
            return [('approach',), ('grip',), ('identify',)]
        if self.liftRaised:
            return [('approach',), ('grip',), ('identify',)]     # already at rack height
        self.liftRaised = True
        return [('liftRack',), ('approach',), ('grip',), ('identify',)]

    def _deckSteps(self, steps, startsOnDeck, intoDeckBay):
        # Deck-only settings; lower-rack moves are left exactly as built.
        # - a pivot made while standing on the deck (before the first follow/turn takes the
        #   robot off it): deckPivotMinMs + deckSearchFrac
        # - the last turn of a route into a deck bay (it happens on the deck): split into the
        #   same forward creep + a pivot with the deck settings, so the neighbouring cross
        #   line (100 mm away, crossed ~53 deg into the turn) is ignored like on a deck hop
        # - the first follow after waitGreen (the climb up the ramp): rampSpeed; with a kick set,
        #   it is split: follow to the start box front edge, follow rampClimbMs more, play the
        #   kick (a retrace of fixed segments), then follow on for the rest of the count
        out = list(steps)
        if startsOnDeck and self.deckPivotMinMs is not None:
            for i, s in enumerate(out):
                if s[0] in ('follow', 'turn'):
                    break                   # from here the robot may have left the deck
                if s[0] == 'pivot':
                    out[i] = ('pivot', s[1], self.deckPivotMinMs, self.deckSearchFrac)
        if intoDeckBay and self.deckPivotMinMs is not None:
            turns = [i for i, s in enumerate(out) if s[0] == 'turn']
            if turns:
                i = turns[-1]
                out[i:i + 1] = [('drive', self.builder.advanceMs, self.builder.advanceSpeed),
                                ('pivot', out[i][1], self.deckPivotMinMs, self.deckSearchFrac)]
        if self.rampSpeed is not None:
            for i, s in enumerate(out):
                if s[0] == 'waitGreen':
                    for j in range(i + 1, len(out)):
                        if out[j][0] == 'follow':
                            n, side = out[j][1], out[j][2]
                            if self.rampKick and n >= 2:
                                out[j:j + 1] = [('follow', 1, side, self.rampSpeed),
                                                ('followFor', self.rampClimbMs, self.rampSpeed),
                                                ('retrace', tuple(self.rampKick)),
                                                ('follow', n - 1, side, self.rampSpeed)]
                            else:
                                out[j] = ('follow', n, side, self.rampSpeed)
                            break
                    break
        return out

    def _carryTurns(self, steps):
        # while carrying, junction turns creep less so the held block stays off the walls -
        # except the LAST turn, into the depot, which keeps the full creep so the robot
        # enters the depot straight
        if self.carryTurnAdvanceMs is None:
            return steps
        turns = [i for i, s in enumerate(steps) if s[0] == 'turn']
        last = turns[-1] if turns else None
        return [('turn', s[1], self.carryTurnAdvanceMs) + tuple(s[3:]) if s[0] == 'turn' and i != last else s
                for i, s in enumerate(steps)]

    def _nextBay(self):
        for layer in self.searchOrder:
            if self.phase == 1 and self._layerDone(layer):
                continue
            for bay in self.bays[layer]:
                if self.bayState[bay] == 'unchecked':
                    return (layer, bay)
        return None

    def _layerDone(self, layer):
        for bay in self.bays[layer]:
            if self.bayState[bay] == 'delivered':
                return True
        return False

    def _clearForNextBlock(self):
        for bay in self.bayState:
            if self.bayState[bay] != 'dummy':
                self.bayState[bay] = 'unchecked'

    def _home(self, exits):
        self.pending = 'home'
        lowerFirst = []
        if self.liftRaised:
            lowerFirst = [('lower',)]
            self.liftRaised = False
        route = exits + lowerFirst + self._goTo(self.startNode)
        if not route:
            return None       # already standing on Start: nothing to do
        return route

    def _park(self, exits):
        # the final piece instead of the deck: Start, wait for green, turn to face the ramp,
        # and that is the end of the run
        self.pending = 'home'
        lowerFirst = []
        if self.liftRaised:
            lowerFirst = [('lower',)]
            self.liftRaised = False
        route = exits + lowerFirst + self._route(self.startNode) + [('waitGreen',)]
        toDeck = self.graph.shortestPath(self.startNode, min(self.deckNodes))[0]
        rampHeading = self.graph.edge(toDeck[0], toDeck[1])[0]
        delta = (rampHeading - self.heading) % 4
        if delta == 1:
            route.append(('pivot', 'right'))
        elif delta == 3:
            route.append(('pivot', 'left'))
        elif delta == 2:
            route.append(('spin', 'right'))
        self.heading = rampHeading
        return route

    # -------------------------------------------------------------- time ----
    def _enoughTime(self, bay, now):
        elapsed = ticks_diff(now, self.runStart)
        if elapsed <= 0 or self.mmDone <= 0:
            return True
        speed = self.mmDone / elapsed                      # mm per ms, includes every stop so far
        mouth = self.graph.branches(bay)[0][0]
        if bay in self.upperBays and not self._onDeck(self.node):
            toBay = self._dist(self.node, self.startNode) + self._dist(self.startNode, mouth)
        else:
            toBay = self._dist(self.node, mouth)
        worst = 0
        for pole in self.depots:
            depot = self.depots[pole][0]
            trip = self._dist(mouth, depot) + self._dist(depot, self.startNode)
            if trip > worst:
                worst = trip
        needMs = self.homeFactor * (toBay + worst) / speed
        return self.runLimitMs - elapsed >= needMs

    def _dist(self, a, b):
        if a == b:
            return 0
        return self.graph.shortestPath(a, b)[1]

    # ------------------------------------------------------------ routes ----
    def _goTo(self, goal):
        if goal in self.upperBays and not self._onDeck(self.node):
            # going up to the deck: wait in the start box for the green light first
            return self._route(self.startNode) + [('waitGreen',)] + self._route(goal)
        return self._route(goal)

    def _route(self, goal):
        if goal == self.node:
            return []
        result = self.graph.shortestPath(self.node, goal)
        if result is None:
            raise ValueError('no path from %s to %s' % (self.node, goal))
        path, mm = result[0], result[1]
        steps, heading = self.builder.build(path, self.heading)
        self.pieceMm += mm
        if len(self.graph.branches(goal)) == 1:
            self.node = path[-2]       # stopped at the stub mouth, facing in
        else:
            self.node = goal
        self.heading = heading
        return steps

    def _onDeck(self, node):
        return node.startswith('FB')

    # ------------------------------------------------------------- exits ----
    def _setExit(self, runner, scale):
        # retrace the way in: the recorded wheel commands, last first, negated, time-scaled
        path = getattr(runner, 'entryPath', None)
        if not path:
            self.exit = None
        else:
            self.exit = tuple((-l, -r, int(round(ms * scale))) for l, r, ms in reversed(path))

    def _pickDepot(self, pole):
        # the least-used depot of that colour (first one on a tie): fills each box once
        # before putting a second block in any of them
        best = None
        for depot in self.depots[pole]:
            if best is None or self.depotUses.get(depot, 0) < self.depotUses.get(best, 0):
                best = depot
        self.depotUses[best] = self.depotUses.get(best, 0) + 1
        return best

    def _lowerExitCreep(self):
        if self.carrying and self.lowerExitCreepBlockMs is not None:
            return self.lowerExitCreepBlockMs     # a held block sticks out in front: stop short of the wall
        if self.lowerExitCreepMs is not None:
            return self.lowerExitCreepMs
        return self.builder.advanceMs

    def _exitSteps(self):
        steps = []
        if self.exit == 'spinOut':
            spin = ('spin', 'right')
            if self.exitFromDeck and self.deckSearchFrac is not None:
                spin = ('spin', 'right', None, self.deckSearchFrac)
            steps += [('drive', self.lowerBackupMs, -self.lowerBackupSpeed), spin,
                      ('follow', 1, 'any'),
                      ('drive', self._lowerExitCreep(), self.builder.advanceSpeed)]
            self.exit = None
        elif self.exit is not None:
            steps.append(('retrace', self.exit))
            self.exit = None
        return steps