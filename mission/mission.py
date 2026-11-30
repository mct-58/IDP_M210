from tracemalloc import start
from turtle import home


class Mission:
    def __init__(self, graph, builder, bays, depots, startNode, upperLayers, searchOrder, startHeading, 
    runLimitMs, homeFactor, minForHome, exitTimeScale):
        self.graph = graph
        self.builder = builder
        self.bays = bays
        self.depots = depots
        self.startNode = startNode
        self.upperLayers = upperLayers
        self.searchOrder = searchOrder
        self.startHeading  startHeading
        self.runLimitMs = runLimitMs
        self.homeFactor = homeFactor
        self.minForHome = minForHome
        self.exitTimeScale = exitTimeScale

        self.node = None
        self.heading = None
        self.bayState = {}
        self.phase = 1
        self.delivered = 0
        self.targetLayer = None
        self.targetBay = None
        self.pending = None
        self.exit = None
        self.runStart = 0
        self.mmDone = 0
        self.pieceMm = 0

    def start(self, now):
        self.runStart = now
        return self._searchOrHome(now)

    def next(self, runner, now):
        self.mmDone += self.pieceMm
        
        if self.pending == 'search':
            read = runner.objectOutcome()
            if read == 'empty':
                self.bayState[self.targetBay] = 'empty'
                return self._searchOrHome(now)
            if read == 'block':
                self.pending = 'pick'
                return ('approach', 'grip', 'identify')

        if self.pending == 'pick':
            self.exit = (runner.entryMs * self.exitTimeScale, runner.entrySpeed)
            read = runner.polarity
            if read is None:
                self.bayState[self.targetBay] = 'dummy'
                return ('release',), self._searchOrHome(now)
            if read == 'north':
                self.pending = 'deliver'
                return ('lift',), ('exitSteps'), self._goTo(self.depots['north']), 'toBox', 'lower', 'release'
            if read == 'south':
                self.pending = 'deliver'
                return ('lift',), ('exitSteps'), self._goTo(self.depots['south']), 'toBox', 'lower', 'release'

        if self.pending == 'deliver':

        if self.pending == 'home':
            return None

    def _exitSteps(self):

    def _goTo(self, goal):

    def _nextBay(self):

    def _searchOrHome(self, now):

    def _enoughTime(self, bay, now):