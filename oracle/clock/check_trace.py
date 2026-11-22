"""Check nflchallenge.clock against every clock read of an oracle game.

Needs two traces of read_dos_time from runs of the same job (the game does not change
when traced, so two runs give the same reads):
  COUNTER  EMU2_TRACE_AT=+0AAB:0D38 EMU2_TRACE_MEM=+0AAB:0D82   the virtual clock counter
  LEFT     EMU2_TRACE_AT=+0AAB:0D38 EMU2_TRACE_MEM=+23D6:4118   DS:4118, the tenths a wait
                                                                still has to run
Each trace line: index, return address of the read, caller, value before the read.
docs/port/3.3-clock.md shows the wrapper scripts.

    python3 check_trace.py COUNTER LEFT [--dump OUT]

Checks, read by read:
- the counter goes up by exactly one per read, or is reset to 12:00:00.00 at a seeding;
- every timer_start reads the clock at the same moment as the original (its argument n is
  DS:4118 at its read);
- every timer_tick returns what the original stored in DS:4118 (seen at the next read);
- every wait ends after exactly as many tick reads as the original's.
--dump appends one line per wait (counter before timer_start, n, tick reads) to OUT,
the format of tests/data/clock_waits.txt.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'src'))
from nflchallenge.clock import START, Clock  # noqa: E402

START_RET = '0AAB:0C73'      # the read inside timer_start (0AAB:0C64)
TICK_RET = '0AAB:0CCF'       # the read inside timer_tick (0AAB:0CC4)


def read_trace(path):
    rows = []
    for line in open(path):
        if line.startswith('#') or not line.strip():
            continue
        p = line.split()
        rows.append((p[1], p[2], int(p[3])))
    return rows


def int16(x):
    x &= 0xFFFF
    return x - 0x10000 if x & 0x8000 else x


def check(counter_path, left_path, dump=None):
    rows = read_trace(counter_path)
    left = [int16(v) for _r, _c, v in read_trace(left_path)]
    if len(rows) != len(left):
        raise AssertionError('traces differ in length: %d / %d' % (len(rows), len(left)))
    clock = Clock()
    resets = waits = ticks = 0
    timers = []
    i = 0
    while i < len(rows):
        ret, caller, before = rows[i]
        if i and before != clock.counter:
            if before != START:
                raise AssertionError('read %d: counter %d, model %d' % (i, before, clock.counter))
            clock.reset()
            resets += 1
        if ret == START_RET:
            n = left[i]
            clock.timer_start(n)
            j = i + 1
            while True:
                if j >= len(rows) or rows[j][0] != TICK_RET:
                    raise AssertionError('read %d: wait (%s, n=%d) ended after %d tick reads, model still at %d'
                                         % (i, caller, n, j - i - 1, clock.timer_left))
                got = clock.timer_tick()
                # DS:4118 after this tick is seen at the next read - unless that read is a
                # timer_start, which stores its own n first
                want = left[j + 1] if j + 1 < len(left) and rows[j + 1][0] != START_RET else None
                if want is not None and got != want:
                    raise AssertionError('read %d: timer_tick %d, original %d' % (j, got, want))
                j += 1
                if got == 0:
                    break
            if j < len(rows) and rows[j][0] == TICK_RET and rows[j][1] == rows[j - 1][1] and rows[j][2] == clock.counter \
                    and left[j] == 0:
                raise AssertionError('read %d: original kept waiting after the model stopped' % j)
            timers.append((before, n, j - i - 1))
            waits += 1
            ticks += j - i - 1
            i = j
            continue
        if ret == TICK_RET:
            raise AssertionError('read %d: timer_tick outside a wait (%s)' % (i, caller))
        clock.read_dos_time()
        i += 1
    if dump:
        with open(dump, 'a') as f:
            for c, n, k in timers:
                f.write('%d %d %d\n' % (c, n, k))
    return len(rows), resets, waits, ticks


if __name__ == '__main__':
    dump = sys.argv[sys.argv.index('--dump') + 1] if '--dump' in sys.argv else None
    n, resets, waits, ticks = check(sys.argv[1], sys.argv[2], dump)
    print('%s: %d reads, %d resets, %d waits, %d timer_tick reads - all agree'
          % (sys.argv[1], n, resets, waits, ticks))
