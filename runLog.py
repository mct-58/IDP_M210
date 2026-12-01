# Run log: everything a run reports is printed (as before) AND kept in memory, then
# saved to runlog.txt on the Pico when the run ends (button stop, run complete, a
# failure or the backstop). The previous run's log is kept as runlog_prev.txt.
# Writing to flash only happens after the robot has stopped, so it never delays the
# control loop.
# Read it back over USB in the REPL:   print(open('runlog.txt').read())
# or download it from the Pico in MicroPico's file view.

MAX_LINES = 3000       # a 5-minute run logs a few hundred lines; this caps memory use

lines = []


def log(text):
    print(text)
    if len(lines) < MAX_LINES:
        lines.append(text)


def save(path='runlog.txt', previous='runlog_prev.txt'):
    import os
    try:
        os.remove(previous)
    except OSError:
        pass
    try:
        os.rename(path, previous)
    except OSError:
        pass
    try:
        with open(path, 'w') as f:
            for line in lines:
                f.write(line)
                f.write('\n')
        print('log saved to %s (%d lines)' % (path, len(lines)))
    except OSError as e:
        print('could not save the log:', e)
    del lines[:]
