"""The game clock and the timed waits, on the data segment (root 0AAB, 130A).

nflchallenge.clock (step 3.3) models NFL_DET's virtual clock and the timer routines;
DSClock keeps the values those routines store in the data segment there, so a game in
nflchallenge.memory and the clock stay one state:

    DS:6701 hours  DS:670F minutes  DS:670B seconds  DS:670D hundredths
    DS:4118 tenths still to wait  DS:6727 tenths at the last read  DS:6729 its minute

The counter itself lives in NFL_DET's code (clock.asm); DSClock.from_memory rebuilds it
from the time of day stored at the last read (the counter is one hundredth per read from
12:00:00.00, so it stays within the day for any game).

The game clock (minutes and seconds left in the quarter) is DS:6719 / DS:6717.
"""
from . import clock as clockmod
from .rng import to_int16
from .screen import itoa

HOURS, MINUTES, SECONDS, HUNDREDTHS = 0x6701, 0x670F, 0x670B, 0x670D
TIMER_LEFT, TIMER_TENTHS, TIMER_MINUTE = 0x4118, 0x6727, 0x6729
OPT_FAST, OPT_NO_DELAY, OPT_LONGER, OPT_SHORTER = 0x44B2, 0x44B0, 0x44AC, 0x44AE

QUARTER = 0x57EA
OFFENSE = 0x57EC
CLOCK_MIN, CLOCK_SEC = 0x6719, 0x6717
CLOCK_RUNNING = 0x66FF
PLAY_CLOCK = 0x6715
TWO_MINUTE = 0x6721             # set when the two-minute warning has been given
WARNED_Q2, WARNED_Q4, WARNED_OT = 0x671B, 0x671D, 0x671F
STATS_TEAM1, STATS_TEAM2 = 0x57C0, 0x5796
UNDO = 0x41C1                   # replaying an undone play


class DSClock(clockmod.Clock):
    """clock.Clock whose stored values are the data segment's."""

    _FIELDS = {'hours': HOURS, 'minutes': MINUTES, 'seconds': SECONDS,
               'hundredths': HUNDREDTHS, 'timer_left': TIMER_LEFT,
               'timer_tenths': TIMER_TENTHS, 'timer_minute': TIMER_MINUTE}

    def __init__(self, mem, counter=clockmod.START):
        object.__setattr__(self, 'mem', mem)
        self.counter = counter
        self.reads = 0

    def __getattr__(self, name):
        if name in DSClock._FIELDS:
            return self.mem.sw(DSClock._FIELDS[name])
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name in DSClock._FIELDS:
            self.mem.set_w(DSClock._FIELDS[name], value)
        else:
            object.__setattr__(self, name, value)

    @classmethod
    def from_memory(cls, mem):
        """The clock as left by the last read stored in memory."""
        c = ((mem.sw(HOURS) * 60 + mem.sw(MINUTES)) * 6000
             + mem.sw(SECONDS) * 100 + mem.sw(HUNDREDTHS))
        return cls(mem, c)


def delay(mem, clk, n):
    """130A:0755 with the game's delay options."""
    clk.delay(n, fast=mem.sw(OPT_FAST) != 0, no_delay=mem.sw(OPT_NO_DELAY) != 0,
              longer=mem.sw(OPT_LONGER) != 0, shorter=mem.sw(OPT_SHORTER) != 0)


def clock_left_sec(mem):
    """0AAB:0BF4: seconds left in the quarter (at least 0)."""
    t = to_int16(mem.sw(CLOCK_MIN) * 0x3C + mem.sw(CLOCK_SEC))
    return t if t >= 0 else 0


def show_seconds(mem, screen):
    """0AAB:0642: ":SS" at row 1, column 3."""
    screen.set_color(0x70)
    s = itoa(mem.sw(CLOCK_SEC) + 0x64)
    screen.print_at(b':' + s[1:], 1, 3)


def show_minutes(mem, screen):
    """0AAB:0689: the minutes (two columns) at row 1, column 1."""
    screen.set_color(0x70)
    s = itoa(mem.sw(CLOCK_MIN) + 0x64)
    if mem.sw(CLOCK_MIN) < 0xA:
        s = s[:1] + b' ' + s[2:]
    screen.print_at(s[1:], 1, 1)


def add_possession_time(mem, secs):
    """0AAB:0C1D: the offense's time of possession (team statistics +0x28)."""
    st = STATS_TEAM1 if mem.sw(OFFENSE) == 1 else STATS_TEAM2
    if mem.sw(UNDO) == 0:
        mem.set_w(st + 0x28, mem.sw(st + 0x28) + secs)


def run_clock(mem, screen, secs):
    """0AAB:0AF7: take secs off the game clock, stopping at 0 and at the two-minute
    warning (2:00 in quarters 2, 4 and overtime, once each); show the clock and add the
    time to the offense's time of possession."""
    if mem.sw(CLOCK_MIN) == 0 and mem.sw(CLOCK_SEC) <= 0:
        return
    if mem.sw(TWO_MINUTE) != 0:
        return
    before = to_int16(mem.sw(CLOCK_MIN) * 0x3C + mem.sw(CLOCK_SEC))
    left = to_int16(before - secs)
    if left < 0:
        left = 0
        secs = before
    mem.set_w(CLOCK_MIN, left // 0x3C)
    mem.set_w(CLOCK_SEC, left % 0x3C)
    if left <= 0x78 and mem.sw(TWO_MINUTE) == 0:
        q = mem.sw(QUARTER)
        if ((q == 2 and mem.sw(WARNED_Q2) == 0) or (q == 4 and mem.sw(WARNED_Q4) == 0)
                or (q == 5 and mem.sw(WARNED_OT) == 0)):
            mem.set_w(TWO_MINUTE, 1)
            if before > 0x78:
                mem.set_w(CLOCK_MIN, 2)
                mem.set_w(CLOCK_SEC, 0)
                secs = to_int16(secs - (0x78 - left))
            else:
                secs = 0
    show_seconds(mem, screen)
    show_minutes(mem, screen)
    add_possession_time(mem, secs)
