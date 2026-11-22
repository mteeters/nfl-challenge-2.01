"""Step 3.5: curve(), curve_interp(), get_player_ratings() and the field-position helpers
give the original's results on the calls of the ten Color 0 reference games.

tests/data/curve_calls.txt was recorded from the original (oracle/curves/check_trace.py
--record): every curve call with its random-number state and the field position, every
distinct get_player_ratings call, and every distinct yards_to_goal / yards_to_gain input.
"""
import pytest

from conftest import ROOT
from nflchallenge import curves, field, loaders
from nflchallenge.memory import Memory
from nflchallenge.rng import Rng


def read_calls():
    games, cur = {}, None
    for line in (ROOT / 'tests' / 'data' / 'curve_calls.txt').read_text().splitlines():
        if line.startswith('# R'):
            p = line[2:].split()
            cur = games.setdefault(p[0], {'home': p[1], 'visitor': p[2], 'C': [], 'P': [], 'Y': []})
        elif line.strip() and not line.startswith('#'):
            cur[line[0]].append(line[2:].split())
    return games


GAMES = read_calls()


def test_data_complete():
    assert sorted(GAMES) == ['R%02d' % i for i in range(1, 11)]
    assert sum(len(g['C']) for g in GAMES.values()) > 5000


@pytest.mark.parametrize('name', sorted(GAMES))
def test_field_helpers(name):
    for kind, off, d1, d2, ball, ltg, want in GAMES[name]['Y']:
        mem = Memory()
        for addr, v in ((field.OFFENSE, off), (field.DIR_TEAM1, d1), (field.DIR_TEAM2, d2),
                        (field.BALL_ON, ball), (field.LINE_TO_GAIN, ltg)):
            mem.set_w(addr, int(v))
        got = field.yards_to_goal(mem) if kind == 'goal' else field.yards_to_gain(mem)
        assert got == int(want), (kind, off, d1, d2, ball, ltg)
        assert field.team_dir(mem, 1) == int(d1) and field.team_dir(mem, 2) == int(d2)


@pytest.fixture(scope='module')
def loaded(game, tmp_path_factory):
    """Game memory after loading, per reference game (Color 0)."""
    import shutil
    import sys
    from conftest import ORACLE
    sys.path.insert(0, str(ORACLE))
    import runner
    d = tmp_path_factory.mktemp('game')
    for f in game.iterdir():
        if f.is_file():
            shutil.copy(f, d / f.name)
    runner.set_color(str(d / 'CONFIG.NFL'), 0)
    out = {}
    for name, g in GAMES.items():
        mem = Memory.initial()
        loaders.load_game_data(mem, str(d), g['home'], g['visitor'])
        out[name] = mem
    return out


@pytest.mark.needs_game
@pytest.mark.parametrize('name', sorted(GAMES))
def test_curve_calls(loaded, name):
    mem = loaded[name]
    for cid, state, off, d1, d2, ball, want, state_after in GAMES[name]['C']:
        for addr, v in ((field.OFFENSE, off), (field.DIR_TEAM1, d1), (field.DIR_TEAM2, d2),
                        (field.BALL_ON, ball)):
            mem.set_w(addr, int(v))
        rng = Rng()
        rng.state = int(state, 16)
        got = curves.curve(mem, rng, int(cid))
        assert (got, rng.state) == (int(want), int(state_after, 16)), (name, cid, state)


@pytest.mark.needs_game
@pytest.mark.parametrize('name', sorted(GAMES))
def test_player_ratings(loaded, name):
    mem = loaded[name]
    for team, slot, player, *want in GAMES[name]['P']:
        t = loaders.TEAM1 if team == '1' else loaders.TEAM2
        s = int(slot) if 0 <= int(slot) <= 0x15 else 0
        s = s - 0xB if s > 0xA else s
        mem.set_b(t + 0x303 + s, int(player))           # the lineup at the time of the call
        assert curves.get_player_ratings(mem, t, int(slot)) == [int(x) for x in want], (name, team, slot, player)


def test_interp_first_entry():
    """At a curve's first entry curve_interp returns y without interpolating."""
    mem = Memory()
    mem.set_w(loaders.CURVE_FIRST + 2, 5)
    mem.set_w(loaders.CURVE_Y + 2 * 5, -9)
    assert curves.curve_interp(mem, 1, 5, 1234) == -9
