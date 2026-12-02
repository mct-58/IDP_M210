# ----------------------------------------------------------------- PINS -----
# Drive motors (12 V connectors: left = motor 3/J39, right = motor 4/J40)
LEFT_MOTOR_DIR_PIN = 4
LEFT_MOTOR_PWM_PIN = 5
RIGHT_MOTOR_DIR_PIN = 7
RIGHT_MOTOR_PWM_PIN = 6

# Line sensors, left to right across the front
LINE_OUTER_LEFT_PIN = 16
LINE_INNER_LEFT_PIN = 18
LINE_INNER_RIGHT_PIN = 20
LINE_OUTER_RIGHT_PIN = 22

# Servos (PicoBot servo connectors: J35 = GP13, J36 = GP15)
GRIP_SERVO_PIN = 15
LIFT_SERVO_PIN = 13

# Front distance sensor (I2C0)
TOF_FRONT_BUS = 0
TOF_FRONT_SDA_PIN = 28
TOF_FRONT_SCL_PIN = 9

# Magnetic sensor - must be an ADC pin (26, 27 or 28)
MAGNET_PIN = 27

# Start button, LEDs (via opto-isolators), IR receiver (TSOP4438, 38 kHz)
START_BUTTON_PIN = 17         # TODO confirm wiring
POWER_AMBER_LED_PIN = 'LED'       # TODO
FLASHING_AMBER_LED_PIN = 19  # TODO: onboard LED as a stand-in until the real one is wired
RED_LED_PIN = 14               # TODO
GREEN_LED_PIN = 12            # TODO
IR_RECEIVER_PIN = 10


# ------------------------------------------------------- MOTORS & DRIVING ---
MOTOR_PWM_FREQ_HZ = 1000
LEFT_MOTOR_REVERSED = True
RIGHT_MOTOR_REVERSED = True
LEFT_MOTOR_MIN_SPEED = 25     # deadband: lowest speed % that reliably turns the wheel
RIGHT_MOTOR_MIN_SPEED = 29

BASE_SPEED = 85               # line-following speed, 0-100 (creeps use TURN_SPEED, approach uses the fraction below)
TURN_SPEED = 80               # speed during creep and pivots, 0-100


# ------------------------------------------------ LINE SENSING & FOLLOWING ---
LINE_DETECTED_VALUE = 1       # what a line sensor reads over the white line
TURN_BIAS_FRACTION = 0.5      # inner wheel = BASE_SPEED x this when correcting
LOST_TURN_FRACTION = 0.2      # inner wheel fraction when both inner sensors lose the line


# ---------------------------------------------------- JUNCTIONS & TURNS -----
JUNCTION_CONFIRM_MS = 70     # outer sensor must see a line this long to count
JUNCTION_ADVANCE_MS = 710     # creep after a junction so the axle reaches it (= one sensor offset)
TURN_MIN_MS = 750            # 90 deg turns at a junction: ignore line sensors this long
PIVOT_MIN_MS = 700            # pivots on the spot (start, after reversing out): ignore line sensors this long
DECK_PIVOT_MIN_MS = 850      # pivots made ON the deck (cross lines both sides): ignore longer. Lower racks use PIVOT_MIN_MS
DECK_TURN_SEARCH_FRACTION = 0.7   # deck turns/pivots/spins: search speed fraction (lower racks use TURN_SEARCH_FRACTION)
RAMP_SPEED = 100              # line-follow speed for the climb up the ramp only
RAMP_CLIMB_MS = 4000          # ramp: line-follow this long after the start box front edge, then kick (aim: just before the crest)
RAMP_KICK = ((100, -100, 80), (-100, 100, 80), (100, 100, 300))   # crest kick: (left, right, ms) segments played in order -
                              # a quick wiggle (left/right, heading back where it was) then a full-power push. None = no kick
TURN_SEARCH_FRACTION = 0.5    # turns/pivots/spins: once past their ignore time, rotate at TURN_SPEED x this
SPIN_MIN_MS = 1600            # 180 deg spins: ignore line sensors this long
TURN_TIMEOUT_MS = 5000        # give up on any turn after this long
LINE_END_MS = 100             # both inner sensors off this long = end of line


# ------------------------------------------------- ROUTE TRANSLATOR ---------
SENSOR_OFFSET_MM = 125        # measured: axle centre -> line sensors. Must stay within 120-150
ROUTE_MARGIN_MM = 20          # junctions this close to the sensor offset are refused as ambiguous


# -------------------------------------------------- START BUTTON & LEDS -----
BUTTON_PRESSED_VALUE = 0      # pin value when pressed (1 = wired to 3.3 V, 0 = wired to ground)
BUTTON_DEBOUNCE_MS = 30
LED_ON_VALUE = 1              # pin value that lights an LED through the opto (TODO: check wiring)
AMBER_FLASH_PERIOD_MS = 500   # one full on+off cycle while operating


# ------------------------------------------------------ MAGNETIC SENSOR -----
MAGNETIC_DEAD_BAND_MV = 150   # TODO: between the no-block and block readings (checkMagnet)
MAGNET_INVERT = True         # flip if north and south come out swapped
MAGNET_READ_MS = 300          # identify: collect readings this long, then take the majority


# ------------------------------------------------------- DISTANCE (ToF) -----
TOF_FRONT_OFFSET_MM = 0       # TODO: subtracted from readings (ruler calibration)
ENTRANCE_DETECT_MM = 400      # check step - anything closer than this at the bay mouth = a block (TODO: confirm vs neighbouring bays)
BLOCK_DETECT_MM = 40          # TODO: approach step - stop and grip at this front reading
BLOCK_CONFIRM_READINGS = 3    # consecutive new readings needed for either detection
CHECK_WINDOW_MS = 200         # check step: how long to look before calling the bay empty
APPROACH_SPEED_FRACTION = 0.41 # approach drives at BASE_SPEED x this (0.41 x 85 = 35)
APPROACH_FAST_FRACTION = 0.8  # approach starts at BASE_SPEED x this (68) ...
APPROACH_SLOW_MM = 150        # ... until the ToF sees anything this close, then APPROACH_SPEED_FRACTION
APPROACH_END_CREEP_MS = 800   # approach: drive straight on this long after the bay line ends (stops early at a block)


# ----------------------------------------------------- GRIPPER & LIFT -------
GRIP_MIN_ANGLE = 30
GRIP_MAX_ANGLE = 95
GRIP_OPEN_ANGLE = 60          # TODO
GRIP_CLOSED_ANGLE = 85        # what worked on the table (82 was being clamped to the max of 75)

LIFT_MIN_ANGLE = 0
LIFT_MAX_ANGLE = 60
LIFT_UP_ANGLE = 10           # TODO (carrying height: block <= 30 mm off the ground)
LIFT_DOWN_ANGLE = 50          # TODO
LIFT_RACK_ANGLE = LIFT_UP_ANGLE + 10   # lower racks: grip AND carry at this height (upper deck: grip down, then LIFT_UP)

GRIP_MOVE_MS = 900            # TODO: time for the gripper to finish moving
LIFT_MOVE_MS = 1000           # TODO: time for the lift to finish moving


# -------------------------------------------------------- TRAFFIC LIGHT -----
GREEN_BURST_GAP_MS = 250      # IR edges closer than this belong to the same burst
GREEN_BURSTS_NEEDED = 2       # bursts that confirm green (TODO: check with a demonstrator)
GREEN_MAX_SPAN_MS = 2000      # bursts must arrive within this, else the first was a glitch
GREEN_TIMEOUT_MS = 20000      # give up waiting and go anyway


# -------------------------------------------------------------- MISSION -----
SEARCH_ORDER = ['lowerLeft', 'lowerRight', 'upperLeft', 'upperRight']   # lower racks first, then the deck
PARK_INSTEAD_OF_DECK = False  # after the lower racks: go to Start, wait for green, turn to face the ramp, end (False = go up to the deck)
START_HEADING = 0             # 0 = N: place the robot in the start box facing the ramp
RUN_LIMIT_MS = 300000         # the 5-minute run
HOME_FACTOR = 1.2             # go home when time left < this x estimated time for one more block
MIN_FOR_HOME = 3              # only consider going home once this many are delivered
EXIT_TIME_SCALE = 0.9         # scale the retrace out of a depot (tune so the axle lands on the junction)
EXIT_TIME_SCALE_UPPER = 0.7   # unused while bays exit by spinning (kept for the retrace fallback)
BAY_EXIT_BACKUP_MS = 1104    # every bay (lower + deck): back up this long, spin 180, follow the bay line out
BAY_EXIT_BACKUP_SPEED = 35
CARRY_TURN_ADVANCE_MS = 430   # junction turns while carrying a block: shorter creep before turning
BAY_EXIT_CREEP_BLOCK_MS = 430   # the same creep when carrying a block
BAY_EXIT_CREEP_MS = 530     # after following out of a bay: creep this long onto the junction (shorter = clear of the wall)


# --------------------------------------------------------------- GENERAL ----
LOOP_PERIOD_MS = 10
RUN_TIME_MS = 350000          # backstop: stop if a run lasts longer than this
LOG_STEPS = True              # print every step start/end (for diagnosing runs)
TEST_ROUTE = None          # None = full Mission; or the name of a route in mission/routes.py to run just that