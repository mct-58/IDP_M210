# M210 AGV - main program.
# Builds every part from config, then loops forever: wait in the start box for a
# button press, run one 5-minute mission, stop (on a second press, at the end of
# the mission, or at the backstop time), and wait for the next press.
# Each run gets a fresh Mission; each route piece gets a fresh Runner.

import config
from utime import ticks_ms, ticks_diff, sleep_ms
import runLog
from runLog import log
from hardware.motorClass import Motor
from hardware.driveTrainClass import DriveTrain
from hardware.lineSensorsClass import LineSensors
from hardware.servoClass import Servo
from hardware.gripperClass import Grip
from hardware.lifterClass import Lift
from hardware.ledClass import LED
from hardware.startButton import Button
from hardware.tof import ToF
from hardware.magnetSensor import MagnetSensor
from hardware.irReceiverClass import IrReceiver
from behaviour.lineFollow import LineFollower
from behaviour.junctionDetector import JunctionDetector
from behaviour.turn import Turn
from behaviour.packageHandler import PackageHandler
from behaviour.flasher import Flasher
from behaviour.buttonPress import ButtonPress
from behaviour.proximityDetector import ProximityDetector
from behaviour.poleVote import PoleVote
from behaviour.greenDetector import GreenDetector
from mission.routeRunner import Runner
from mission.tableGraph import TableGraph
from mission.routeBuilder import RouteBuilder
from mission.mission import Mission
from mission import tableMap, routes

# ---------------------------------------------------------------- build ----
powerLed = LED(config.POWER_AMBER_LED_PIN, config.LED_ON_VALUE)
powerLed.on()                                   # steady amber whenever powered
flashingLed = LED(config.FLASHING_AMBER_LED_PIN, config.LED_ON_VALUE)
redLed = LED(config.RED_LED_PIN, config.LED_ON_VALUE)
greenLed = LED(config.GREEN_LED_PIN, config.LED_ON_VALUE)

driveTrain = DriveTrain(
    Motor(config.LEFT_MOTOR_DIR_PIN, config.LEFT_MOTOR_PWM_PIN, config.MOTOR_PWM_FREQ_HZ,
          config.LEFT_MOTOR_REVERSED, config.LEFT_MOTOR_MIN_SPEED),
    Motor(config.RIGHT_MOTOR_DIR_PIN, config.RIGHT_MOTOR_PWM_PIN, config.MOTOR_PWM_FREQ_HZ,
          config.RIGHT_MOTOR_REVERSED, config.RIGHT_MOTOR_MIN_SPEED))
lineSensors = LineSensors(config.LINE_OUTER_LEFT_PIN, config.LINE_INNER_LEFT_PIN, config.LINE_INNER_RIGHT_PIN,
                          config.LINE_OUTER_RIGHT_PIN, config.LINE_DETECTED_VALUE)
gripper = Grip(Servo(config.GRIP_SERVO_PIN, config.GRIP_MIN_ANGLE, config.GRIP_MAX_ANGLE),
               config.GRIP_CLOSED_ANGLE, config.GRIP_OPEN_ANGLE)
lifter = Lift(Servo(config.LIFT_SERVO_PIN, config.LIFT_MIN_ANGLE, config.LIFT_MAX_ANGLE),
              config.LIFT_UP_ANGLE, config.LIFT_DOWN_ANGLE, config.LIFT_RACK_ANGLE)
frontTof = ToF(config.TOF_FRONT_BUS, config.TOF_FRONT_SDA_PIN, config.TOF_FRONT_SCL_PIN, config.TOF_FRONT_OFFSET_MM)
magnet = MagnetSensor(config.MAGNET_PIN, config.MAGNETIC_DEAD_BAND_MV, config.MAGNET_INVERT)
irReceiver = IrReceiver(config.IR_RECEIVER_PIN)
startButton = Button(config.START_BUTTON_PIN, config.BUTTON_PRESSED_VALUE)

buttonPress = ButtonPress(config.BUTTON_DEBOUNCE_MS)
flasher = Flasher(config.AMBER_FLASH_PERIOD_MS)
graph = TableGraph(tableMap.EDGES)
builder = RouteBuilder(graph, config.SENSOR_OFFSET_MM, config.ROUTE_MARGIN_MM,
                       config.JUNCTION_ADVANCE_MS, config.TURN_SPEED)   # end creep = the turn creep (TURN_SPEED)

gripper.release()
lifter.lower()
print('calibrating magnet sensor - keep blocks away')
magnet.calibrate()


def makeRunner(route, now):
    runner = Runner(route,
                    LineFollower(config.BASE_SPEED, config.TURN_BIAS_FRACTION, config.LOST_TURN_FRACTION),
                    JunctionDetector(config.JUNCTION_CONFIRM_MS),
                    Turn(config.TURN_SPEED, config.JUNCTION_ADVANCE_MS, config.TURN_MIN_MS,
                         config.TURN_TIMEOUT_MS, config.SPIN_MIN_MS, config.PIVOT_MIN_MS, config.TURN_SEARCH_FRACTION),
                    config.LINE_END_MS,
                    PackageHandler(config.GRIP_MOVE_MS, config.LIFT_MOVE_MS),
                    ProximityDetector(config.ENTRANCE_DETECT_MM, config.BLOCK_CONFIRM_READINGS),
                    ProximityDetector(config.BLOCK_DETECT_MM, config.BLOCK_CONFIRM_READINGS),
                    PoleVote(), config.MAGNET_READ_MS,
                    GreenDetector(config.GREEN_BURST_GAP_MS, config.GREEN_BURSTS_NEEDED, config.GREEN_MAX_SPAN_MS),
                    config.GREEN_TIMEOUT_MS,
                    config.APPROACH_SPEED_FRACTION, config.CHECK_WINDOW_MS, config.LOG_STEPS,
                    config.APPROACH_END_CREEP_MS, config.APPROACH_FAST_FRACTION, config.APPROACH_SLOW_MM)
    runner.start(now)
    return runner


def makeMission():
    return Mission(graph, builder, tableMap.BAYS, tableMap.DEPOTS, tableMap.START, tableMap.UPPER_LAYERS,
                   config.SEARCH_ORDER, config.START_HEADING, config.RUN_LIMIT_MS, config.HOME_FACTOR,
                   config.MIN_FOR_HOME, config.EXIT_TIME_SCALE, config.EXIT_TIME_SCALE_UPPER,
                   config.BAY_EXIT_BACKUP_MS, config.BAY_EXIT_BACKUP_SPEED, config.BAY_EXIT_CREEP_MS,
                   config.BAY_EXIT_CREEP_BLOCK_MS, config.CARRY_TURN_ADVANCE_MS, config.DECK_PIVOT_MIN_MS,
                   config.DECK_TURN_SEARCH_FRACTION, config.RAMP_SPEED,
                   config.PARK_BACKUP_MS if config.PARK_INSTEAD_OF_DECK else None,
                   config.PARK_ROTATE_MS if config.PARK_INSTEAD_OF_DECK else None)


def doPackageCommand(command):
    if command == 'grip':
        gripper.grip()
    elif command == 'release':
        gripper.release()
    elif command == 'lift':
        lifter.lift()
    elif command == 'lower':
        lifter.lower()
    elif command == 'liftRack':
        lifter.rack()


def stopEverything():
    driveTrain.stop()
    flashingLed.off()
    redLed.off()
    greenLed.off()


def waitForPress():
    # idle in the start box: flashing amber off, keep the IR edge counter empty
    while True:
        now = ticks_ms()
        irReceiver.takeEdges()
        if buttonPress.update(startButton.read(), now):
            return
        sleep_ms(config.LOOP_PERIOD_MS)


def describe(route):
    # route for the log, with a retrace shown as its size instead of every segment
    out = []
    for s in route:
        if s[0] == 'retrace':
            out.append("('retrace', %d segments, %d ms)" % (len(s[1]), sum(seg[2] for seg in s[1])))
        else:
            out.append(str(s))
    return '[' + ', '.join(out) + ']'


def runOnce():
    runStart = ticks_ms()
    log('RUN  route=%s  BASE %d TURN %d  advance %d  confirm %d  turnMin %d pivotMin %d  exit x%.2f  blockDetect %d'
        % (config.TEST_ROUTE or 'MISSION', config.BASE_SPEED, config.TURN_SPEED, config.JUNCTION_ADVANCE_MS,
           config.JUNCTION_CONFIRM_MS, config.TURN_MIN_MS, config.PIVOT_MIN_MS, config.EXIT_TIME_SCALE,
           config.BLOCK_DETECT_MM))
    if config.TEST_ROUTE:
        mission = None
        route = getattr(routes, config.TEST_ROUTE)
    else:
        mission = makeMission()
        route = mission.start(runStart)
    if not route:
        return
    if mission:
        log('%7d ms  PIECE %s %s  %s' % (0, mission.pending, mission.targetBay, describe(route)))
    runner = makeRunner(route, runStart)
    flasher.start(runStart)

    while True:
        now = ticks_ms()
        if buttonPress.update(startButton.read(), now):
            log('%7d ms  stopped by button' % ticks_diff(now, runStart))
            return

        ol, il, ir, orr = lineSensors.read()
        frontNew = frontTof.update()
        left, right = runner.update(ol, il, ir, orr, now,
                                    frontNew, frontTof.latestReading,
                                    magnet.read(), irReceiver.takeEdges())
        doPackageCommand(runner.packageCommand)
        driveTrain.drive(left, right)

        waiting = not runner.finished and runner.route[runner.stepIndex][0] == 'waitGreen'
        flashingLed.set(False if waiting else flasher.update(now))   # amber off while waiting in the start box
        polarity = runner.polarity or (mission.carrying if mission else None)
        redLed.set(polarity == 'north')
        greenLed.set(polarity == 'south')

        if runner.failed:
            log('%7d ms  run stopped: %s' % (ticks_diff(now, runStart), runner.failed))
            return

        if runner.finished:
            route = mission.next(runner, now) if mission else None
            if route is None:
                log('%7d ms  run complete' % ticks_diff(now, runStart))
                return
            log('%7d ms  PIECE %s %s  %s' % (ticks_diff(now, runStart), mission.pending, mission.targetBay, describe(route)))
            runner = makeRunner(route, now)

        if ticks_diff(now, runStart) > config.RUN_TIME_MS:
            log('%7d ms  backstop time reached' % ticks_diff(now, runStart))
            return
        elapsed = ticks_diff(ticks_ms(), now)
        if elapsed < config.LOOP_PERIOD_MS:
            sleep_ms(config.LOOP_PERIOD_MS - elapsed)


# ----------------------------------------------------------------- loop ----
try:
    while True:
        stopEverything()
        print('ready - press the button to start')
        waitForPress()
        try:
            runOnce()
        finally:
            stopEverything()
            flasher.stop()
            runLog.save()       # robot is stopped: safe to write to flash now
finally:
    stopEverything()