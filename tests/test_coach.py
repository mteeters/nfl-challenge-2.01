"""Step 3.9: select_plays (root 0CB9:0008: the play-call windows, the select loop with
the game and play clocks, the computer coaches' choices and timeouts, their injury
substitutions) gives the original's result before every snap of the ten Color 0
reference games.

tests/data/coach_snaps.txt.gz was recorded from the original (oracle/coach/check_trace.py
--record, combined by oracle/report/make_snaps.py) in the form of the step 3.7 data (see
test_report.py), one record per call of select_plays from the quarter loop.
"""
import pytest

from nflchallenge import coach
from nflchallenge.engine import Engine
from nflchallenge.gametime import DSClock
from nflchallenge.rng import Rng
from test_report import RNG_STATE, GameMemory, read_snaps

GAMES, IGNORED = read_snaps('coach_snaps.txt.gz')


def test_data_complete():
    assert sorted(GAMES) == ['R%02d' % i for i in range(1, 11)]
    # 1,873 snaps, and in R03, R09 and R10 one selection during which the quarter's
    # clock ran out (no snap follows it)
    assert sum(len(g['snaps']) for g in GAMES.values()) == 1876


@pytest.mark.parametrize('name', sorted(GAMES))
def test_coach_snaps(name):
    g = GAMES[name]
    mem = GameMemory(g['load'])
    for n, s in enumerate(g['snaps']):
        for off, v in s['in'].items():
            mem.set_b(off, v)
        for off, v in s['far'].items():
            mem.far[off] = v
        before = bytes(mem.ds)
        rng = Rng()
        rng.state = s['rng']
        e = Engine(mem, rng, DSClock.from_memory(mem))
        coach.select_plays(e)
        where = '%s call %d' % (name, n + 1)
        assert rng.state == s['rng_after'], where
        assert e.screen.log == s['text'], where
        changed = {o: mem.ds[o] for o in range(0x10000)
                   if mem.ds[o] != before[o] and o not in IGNORED and o not in RNG_STATE}
        assert changed == s['out'], where
        for o in IGNORED:
            mem.ds[o] = before[o]
