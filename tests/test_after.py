"""Step 3.8: after_play (root 010E:32C3: injuries, the roster screen's substitutions,
injured players' returns) gives the original's result after every snap of the ten
Color 0 reference games.

tests/data/after_snaps.txt.gz was recorded from the original (oracle/after/check_trace.py
--record, combined by oracle/report/make_snaps.py) in the form of the step 3.7 data (see
test_report.py): per snap the bytes after_play reads that changed (I), the far bytes it
reads first (F), and the expected generator state, text lines (T) and data segment
changes (O) at its return.
"""
import pytest

from nflchallenge import after
from nflchallenge.engine import Engine
from nflchallenge.gametime import DSClock
from nflchallenge.rng import Rng
from test_report import RNG_STATE, GameMemory, read_snaps

GAMES, IGNORED = read_snaps('after_snaps.txt.gz')


def test_data_complete():
    assert sorted(GAMES) == ['R%02d' % i for i in range(1, 11)]
    assert sum(len(g['snaps']) for g in GAMES.values()) == 1873
    # the snaps with an injury print its window
    assert sum(1 for g in GAMES.values() for s in g['snaps'] if s['text']) > 50


@pytest.mark.parametrize('name', sorted(GAMES))
def test_after_snaps(name):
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
        after.after_play(e)
        where = '%s snap %d' % (name, n + 1)
        assert rng.state == s['rng_after'], where
        assert e.screen.log == s['text'], where
        changed = {o: mem.ds[o] for o in range(0x10000)
                   if mem.ds[o] != before[o] and o not in IGNORED and o not in RNG_STATE}
        assert changed == s['out'], where
        for o in IGNORED:
            mem.ds[o] = before[o]
