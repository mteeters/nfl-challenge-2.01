"""Step 3.3: the virtual clock and the timed waits behave like the original's."""
import pytest

from conftest import ROOT
from nflchallenge.clock import START, Clock, ClockOverflow


def read_waits():
    games, game = {}, None
    for line in (ROOT / 'tests' / 'data' / 'clock_waits.txt').read_text().splitlines():
        if line.startswith('# R'):
            game = line[2:].strip()
            games[game] = []
        elif line.strip() and not line.startswith('#'):
            c, n, k = map(int, line.split())
            games[game].append((c, n, k))
    return games


WAITS = read_waits()


@pytest.mark.parametrize('game', sorted(WAITS))
def test_every_wait_of_the_reference_games(game):
    """Each wait of the oracle game, replayed from the counter value at its start: the
    model ends it after exactly as many clock reads as the original did."""
    for c, n, k in WAITS[game]:
        clock = Clock(c)
        clock.timer_start(n)
        ticks = 1
        while clock.timer_tick():
            ticks += 1
        assert ticks == k, 'wait at counter %d, n=%d: model %d tick reads, original %d' % (c, n, ticks, k)
        assert clock.counter == c + 1 + k


def test_wait_data_complete():
    assert len(WAITS) == 10
    assert sum(len(v) for v in WAITS.values()) == 23750


def test_read_dos_time():
    clock = Clock()
    assert clock.counter == START == 12 * 360000
    clock.read_dos_time()
    assert (clock.hours, clock.minutes, clock.seconds, clock.hundredths) == (12, 0, 0, 1)
    clock = Clock(13 * 360000 + 59 * 6000 + 59 * 100 + 98)
    clock.read_dos_time()
    assert (clock.hours, clock.minutes, clock.seconds, clock.hundredths) == (13, 59, 59, 99)
    clock.read_dos_time()
    assert (clock.hours, clock.minutes, clock.seconds, clock.hundredths) == (14, 0, 0, 0)
    clock = Clock(24 * 360000 - 1)                       # past midnight: hours wrap, counter does not
    clock.read_dos_time()
    assert (clock.hours, clock.minutes) == (0, 0) and clock.counter == 24 * 360000
    assert clock.reads == 1


def test_counter_limit():
    clock = Clock(6000 * 65536 - 2)
    clock.read_dos_time()
    with pytest.raises(ClockOverflow):
        clock.read_dos_time()


def test_reset():
    clock = Clock()
    for _ in range(5000):
        clock.read_dos_time()
    clock.reset()
    assert clock.counter == START


def test_wait_crossing_a_minute():
    """The minute rolls over during the wait: 600 tenths are taken off the start value."""
    clock = Clock(START + 5995)                          # 12:00:59.95
    clock.timer_start(2)                                 # read -> 59.96, tenths 599
    reads = 0
    while clock.timer_tick():
        reads += 1
    assert clock.minutes == 1 and clock.seconds == 0 and clock.hundredths == 10   # tenths 1 -> 2 elapsed


def test_timer_values():
    clock = Clock(START)
    clock.timer_start(1)                                 # 12:00:00.01, tenths 0
    assert [clock.timer_tick() for _ in range(9)] == [1] * 8 + [0]   # 0.10 reached on the 9th read
    assert clock.timer_left == 0 and clock.timer_tenths == 1


def test_key_ends_wait():
    clock = Clock()
    clock.timer_start(50)
    reads = clock.reads
    assert clock.timer_wait(key_pressed=True) == 0
    assert clock.reads == reads                          # no clock read when a key is waiting


def _delay_reads(n, **opt):
    clock = Clock()
    clock.delay(n, **opt)
    return clock.reads


def test_delay_options():
    assert _delay_reads(20) == 1 + 199                   # timer_start + 199 ticks (12:00:00.01 -> 02.00)
    assert _delay_reads(20, fast=True, no_delay=True) == 0
    assert _delay_reads(20, fast=True) == _delay_reads(3)
    assert _delay_reads(2, fast=True) == _delay_reads(2)
    assert _delay_reads(20, longer=True) == _delay_reads(25)    # 20 + 20 * 25 / 100
    assert _delay_reads(20, shorter=True) == _delay_reads(8)    # 20 + 20 * -60 / 100
    assert _delay_reads(7, shorter=True) == _delay_reads(3)     # 7 + (-420 / 100 = -4)
    assert _delay_reads(20, longer=True, shorter=True) == _delay_reads(25)   # longer wins
    assert _delay_reads(1) == 10                         # until the tenths change (12:00:00.10)
    assert _delay_reads(0) == 2                          # start + one tick that returns 0
