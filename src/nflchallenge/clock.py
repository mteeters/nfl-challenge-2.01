"""The time of day and the timed waits (port step 3.3).

NFL.EXE reads the time of day in exactly one place, read_dos_time (0AAB:0D38). In
NFL_DET.EXE that routine is replaced by a virtual clock (oracle/seedpatch/clock.asm): a
counter of hundredths of a second since midnight that advances by one on every read.
Everything time-related in the game - every delay, the play clock and the game clock
while plays are being chosen - is built on that routine, so the port must make exactly
the same reads in the same order (docs/engine/time-model.md).

Original code (EXE-relative addresses):

    0AAB:0D38  read_dos_time   counter += 1; store hours / minutes / seconds / hundredths
                               in DS:6701 / 670F / 670B / 670D           (clock.asm)
    1553:000B  (generator init) also resets the counter to 12:00:00.00    (init.asm)
    0AAB:0C64  timer_start(n)  DS:4118 = n tenths; read the clock; remember the tenths
                               within the minute (DS:6727) and the minute (DS:6729)
    0AAB:0C9C  timer_wait()    if a key is waiting: 0; else timer_tick()
    0AAB:0CC4  timer_tick()    read the clock; subtract the tenths that passed from DS:4118
                               (never below 0) and return it
    130A:0755  delay(n)        option adjustments, timer_start(n), timer_wait() until 0

All values are 16-bit ints in the original; the ones here stay far inside that range.
"""

START = 4_320_000          # 12:00:00.00 in hundredths (clock.asm t_hi:t_lo = 0x0041:EB00)
STEP = 1                   # hundredths per read (clock.asm `step`)
_DIV_LIMIT = 6000 * 65536  # clock.asm divides the counter by 6000 into a 16-bit quotient


class ClockOverflow(RuntimeError):
    """The counter reached 65536 minutes (about 45 hours after 00:00): the original's
    16-bit division in clock.asm would fault (divide overflow)."""


class Clock:
    """NFL_DET's virtual clock plus the game's timer variables.

    Attributes named after the data segment variables they mirror:
        hours, minutes, seconds, hundredths   DS:6701, DS:670F, DS:670B, DS:670D
        timer_left                            DS:4118  tenths still to wait
        timer_tenths                          DS:6727  seconds * 10 + hundredths / 10 at the last read
        timer_minute                          DS:6729  minute at the last read
    reads counts calls of read_dos_time (useful for comparing with the oracle).
    """

    def __init__(self, counter: int = START):
        self.counter = counter
        self.hours = self.minutes = self.seconds = self.hundredths = 0
        self.timer_left = 0
        self.timer_tenths = 0
        self.timer_minute = 0
        self.reads = 0

    # --- the clock itself --------------------------------------------------------

    def reset(self) -> None:
        """init.asm: back to 12:00:00.00. Done at every seeding of the generator (the
        game seeds twice at start-up, see docs/port/3.1-rng.md)."""
        self.counter = START

    def read_dos_time(self) -> None:
        """0AAB:0D38 (clock.asm): advance the counter, store the time of day."""
        t = (self.counter + STEP) & 0xFFFFFFFF
        if t >= _DIV_LIMIT:
            raise ClockOverflow(t)
        self.counter = t
        minutes, rest = divmod(t, 6000)            # div bx (6000)
        self.minutes = minutes % 60                # div bx (60)
        self.hours = (minutes // 60) % 24          # div bx (24)
        self.seconds, self.hundredths = divmod(rest, 100)   # div bl (100)
        self.reads += 1

    def tenths(self) -> int:
        """seconds * 10 + hundredths / 10, as timer_start / timer_tick compute it."""
        return self.seconds * 10 + self.hundredths // 10

    # --- timed waits -------------------------------------------------------------

    def timer_start(self, n: int) -> int:
        """0AAB:0C64: start a wait of n tenths of a second. Returns the minute (AX)."""
        self.timer_left = n
        self.read_dos_time()
        self.timer_tenths = self.tenths()
        self.timer_minute = self.minutes
        return self.minutes

    def timer_tick(self) -> int:
        """0AAB:0CC4: read the clock and count down; returns the tenths still to wait."""
        self.read_dos_time()
        now = self.tenths()
        if self.minutes != self.timer_minute:      # the minute rolled over
            self.timer_tenths -= 600
            self.timer_minute = self.minutes
        self.timer_left -= now - self.timer_tenths
        if self.timer_left < 0:
            self.timer_left = 0
        self.timer_tenths = now
        return self.timer_left

    def timer_wait(self, key_pressed: bool = False) -> int:
        """0AAB:0C9C: 0 at once if a key is waiting (the key is not taken), else
        timer_tick(). The simulation has no keyboard, so key_pressed stays False."""
        if key_pressed:
            return 0
        return self.timer_tick()

    def delay(self, n: int, fast: bool = False, no_delay: bool = False,
              longer: bool = False, shorter: bool = False) -> None:
        """130A:0755: wait n tenths of a second.

        Options (game state): fast = opt_fast (DS:44B2), no_delay = opt_no_delay
        (DS:44B0), longer / shorter = DS:44AC / DS:44AE.
          fast and no_delay  -> no wait at all (no clock read)
          fast               -> at most 3 tenths
          longer             -> n + n * 25 / 100 (C division, truncates toward zero)
          shorter            -> n + n * -60 / 100
        """
        if no_delay and fast:
            return
        if fast:
            if n > 3:
                n = 3
        else:
            extra = 0
            if longer:
                extra = _cdiv(n * 25, 100)
            elif shorter:
                extra = _cdiv(n * -60, 100)
            n = _int16(extra + n)
        self.timer_start(n)
        while self.timer_wait():
            pass


def _int16(x: int) -> int:
    x &= 0xFFFF
    return x - 0x10000 if x & 0x8000 else x


def _cdiv(a: int, b: int) -> int:
    """16-bit C division: truncates toward zero."""
    a, b = _int16(a), _int16(b)
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q
