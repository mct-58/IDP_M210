# Short routes for tuning ONE behaviour at a time on the table.
# Run one by setting TEST_ROUTE in config.py to its name (TEST_ROUTE = None runs the full Mission).
#
# Every route starts like a real run: robot in the start box, axle on the front line,
# FACING THE RAMP (config.START_HEADING). The driving parts are BUILT HERE from the table
# map with the same translator and the same config values (SENSOR_OFFSET_MM,
# ROUTE_MARGIN_MM, JUNCTION_ADVANCE_MS, BASE_SPEED) that the Mission uses, so they are
# exactly what a real run sends and never go stale when those values are tuned.
# Only the stub steps (check, approach, grip, ...) are written by hand.
#
# Each route stops after the behaviour it tests - lift the robot back to the box to repeat.

import config
import mission.tableMap as tableMap
from mission.tableGraph import TableGraph
from mission.routeBuilder import RouteBuilder

_graph = TableGraph(tableMap.EDGES)
_builder = RouteBuilder(_graph, config.SENSOR_OFFSET_MM, config.ROUTE_MARGIN_MM,
                        config.JUNCTION_ADVANCE_MS, config.BASE_SPEED)


def _leg(start, goal, heading):
    # driving steps from start (axle on it, facing heading) to goal; goal may be a stub
    # end, in which case the robot ends turned to face into the stub (stub not driven)
    path = _graph.shortestPath(start, goal)[0]
    return _builder.build(path, heading)


_toRD2, _ = _leg('Start', 'RD2', config.START_HEADING)
_toBay3, _atBay3 = _leg('Start', 'RB31', config.START_HEADING)
_bay3to4, _ = _leg('RB3', 'RB41', _atBay3)
_toDepot, _ = _leg('Start', 'RD21', config.START_HEADING)
_toCorner, _atCorner = _leg('Start', 'RC', config.START_HEADING)
_cornerHome, _ = _leg('RC', 'Start', _atCorner)
_toDeck1, _ = _leg('Start', 'FB1', config.START_HEADING)
_toDeckBay3, _ = _leg('Start', 'FB3L', config.START_HEADING)

# ------------------------------------------------------------------ lines ----
# Start -> right front corner -> up the right edge line to the upper green depot junction,
# axle on it. Tunes: follow counting, the turn's creep and the final creep
# (JUNCTION_ADVANCE_MS - both must put the axle on the junction), BASE_SPEED.
FOLLOW_TURN = _toRD2

# --------------------------------------------------------------- lower bay ---
# Start -> lower-right bay 3 mouth, facing in -> check.
# Tunes: ENTRANCE_DETECT_MM, CHECK_WINDOW_MS. Try with and without a block (and a dummy) in bay 3.
BAY_CHECK = _toBay3 + [('check',)]

# Start -> bay 3 (lower rack) -> liftRack, approach, grip, identify. Put a block in bay 3 first.
# Tunes: LIFT_RACK_ANGLE, BLOCK_DETECT_MM, APPROACH_SPEED_FRACTION, GRIP angles, move times, the magnet.
# The log prints entryMs: reverse that long at -entrySpeed to check EXIT_TIME_SCALE by hand.
BAY_PICK = _toBay3 + [
    ('liftRack',),               # lower rack: raise to LIFT_RACK_ANGLE at the mouth, BEFORE driving in
    ('approach',),
    ('grip',),
    ('identify',),               # no lift afterwards: lower-rack blocks are carried at rack height
]

# Start -> check bay 3 -> hop to bay 4 and check it (a creep: drive + pivot, no line to count).
# Tunes: the creep distance - the axle must land on bay 4's junction.
NEXT_BAY = BAY_CHECK + _bay3to4 + [('check',)]

# ------------------------------------------------------------------ depot ----
# Put a block in the open jaws in the start box. Grip + lift, drive to the upper green
# depot, drive into the box, lower, release.
# Tunes: toBox stopping, lower/release, and where the robot ends up for the exit.
DEPOT = [('grip',), ('lift',)] + _toDepot + [('toBox',), ('lower',), ('release',)]

# ------------------------------------------------------------------- home ----
# Start -> right front corner -> spin -> back to Start.
# Tunes: the spin, and where the robot parks (whole robot must be inside the start box).
HOME = _toCorner + _cornerHome

# ------------------------------------------------------------ upper deck -----
# Wait for green in the start box, then up the ramp to the first deck junction.
# Tunes: the IR thresholds (GREEN_*), the amber staying off while waiting, the ramp.
GREEN = [('waitGreen',)] + _toDeck1

# Wait for green, then up to upper-left bay 3 and check it.
# Tunes: deck counting, the deck bays, ENTRANCE_DETECT_MM on the deck.
UPPER_BAY = [('waitGreen',)] + _toDeckBay3 + [('check',)]
