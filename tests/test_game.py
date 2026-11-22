"""Step 3.10: the game flow (root 0031: play_game, play_quarter, the breaks, the
statistics screen, overtime) gives the original's result for every piece of the ten
Color 0 reference games: the start of the game up to the first quarter, each quarter,
and each break from the end of a quarter to the next one (or to the end of the game).

tests/data/game_snaps.txt.gz was recorded from the original (oracle/game/check_trace.py
--record, combined by oracle/report/make_snaps.py) in the form of the step 3.7 data (see
test_report.py), one record per piece; the S line's first number is the piece (0 start,
1 quarter, 2 break). The pieces follow each other, so replayed in order they are the
whole game.
"""
import pytest

from conftest import ROOT
from nflchallenge import crt, game, pbp, softfloat
from nflchallenge.engine import Engine
from nflchallenge.gametime import DSClock
from nflchallenge.rng import Rng
from test_report import RNG_STATE, GameMemory, read_snaps

GAMES, IGNORED = read_snaps('game_snaps.txt.gz')
RUN = {0: game.game_start, 1: game.play_quarter, 2: game.game_between}


def test_data_complete():
    assert sorted(GAMES) == ['R%02d' % i for i in range(1, 11)]
    for g in GAMES.values():
        kinds = [s['call'] for s in g['snaps']]
        assert kinds[0] == 0 and kinds[1:] == [1, 2] * ((len(kinds) - 1) // 2)


@pytest.mark.parametrize('name', sorted(GAMES))
def test_game_pieces(name):
    g = GAMES[name]
    mem = GameMemory(g['load'])
    entries = []
    for n, s in enumerate(g['snaps']):
        for off, v in s['in'].items():
            mem.set_b(off, v)
        for off, v in s['far'].items():
            mem.far[off] = v
        before = bytes(mem.ds)
        rng = Rng()
        rng.state = s['rng']
        # the game starts on the clock the seeding set back to 12:00:00.00 (step 3.3)
        clk = DSClock(mem) if s['call'] == 0 else DSClock.from_memory(mem)
        e = Engine(mem, rng, clk)
        more = RUN[s['call']](e)
        where = '%s piece %d' % (name, n + 1)
        if s['call'] == 2:
            assert more == (n + 1 < len(g['snaps'])), where
        assert rng.state == s['rng_after'], where
        assert e.screen.log == s['text'], where
        changed = {o: mem.ds[o] for o in range(0x10000)
                   if mem.ds[o] != before[o] and o not in IGNORED and o not in RNG_STATE}
        assert changed == s['out'], where
        for o in IGNORED:
            mem.ds[o] = before[o]
        entries += [(h, lab, t) for (h, t), lab in zip(e.screen.log, e.screen.labels)]
    # the play-by-play is the reference run's (step 3.11), apart from its first line: the
    # opening coin toss, which the set-up before play_game shows
    want = (ROOT / 'reference' / 'color0' / 'R' / (name + '.pbp')).read_text(encoding='utf-8').splitlines()
    assert want[0].startswith('[toss] ')
    assert pbp.convert(entries) == want[1:]


def test_stats_screen_numbers():
    """The statistics screen's averages: the int ratio in soft float, stored as a float,
    printed by the runtime's "%1.1f" (step 3.10's printf)."""
    def avg(a, b):
        f = softfloat.st32(softfloat.div(softfloat.i2d(a), softfloat.i2d(b)))[0]
        return crt.sprintf(b'%1.1f', softfloat.ld32(f))
    assert avg(97, 23) == b'4.2'
    assert avg(1, 8) == b'0.1'          # 0.125 + 0.05, the digits cut after one place
    assert avg(-7, 2) == b'-3.5'
    assert avg(5, 20) == b'0.3'         # 0.25 + 0.05
    assert avg(1, 40) == b'0.0'         # (checked against the original's runtime)
