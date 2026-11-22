"""Step 3.4: the data-file loaders fill game memory exactly as the original does.

The digests in tests/data/loaders.txt were taken from the original game in the oracle
(oracle/loaders: make_dumps.py, check_dumps.py), one per loader for 28 runs that load
every team once as home and once as visitor. Here the whole loading sequence runs in
Python from the game's initial data (nflchallenge/data/dgroup.txt) and each loader's
output must give the same digest.
"""
import shutil
import sys

import pytest

from conftest import ORACLE, ROOT
from nflchallenge import loaders as L
from nflchallenge.memory import Memory

sys.path.insert(0, str(ORACLE))
sys.path.insert(0, str(ORACLE / 'loaders'))
import runner  # noqa: E402
import spec  # noqa: E402


def read_digests():
    runs = {}
    for line in (ROOT / 'tests' / 'data' / 'loaders.txt').read_text().splitlines():
        if line.startswith('#') or not line.strip():
            continue
        color, run, home, visitor, loader, d = line.split()
        runs.setdefault((int(color), run, home, visitor), {})[loader] = d
    return runs


DIGESTS = read_digests()
RUNS0 = sorted(k for k in DIGESTS if k[0] == 0)


@pytest.fixture(scope='session')
def games(game, tmp_path_factory):
    """Copies of the game folder with CONFIG.NFL set to Color 0 and Color 1, as the
    oracle runs had them."""
    out = {}
    for color in (0, 1):
        d = tmp_path_factory.mktemp('game%d' % color)
        for f in game.iterdir():
            if f.is_file():
                shutil.copy(f, d / f.name)
        runner.set_color(str(d / 'CONFIG.NFL'), color)
        out[color] = d
    return out


def load_all(game_dir, home, visitor):
    mem = Memory.initial()
    got = {}
    L.load_game_data(mem, str(game_dir), home, visitor,
                     after=lambda step: got.__setitem__(step, spec.digest(mem, step)))
    return mem, got


def test_digest_file_complete():
    assert len(RUNS0) == 28
    teams = {k[2] for k in RUNS0}
    assert len(teams) == 28 and teams == {k[3] for k in RUNS0}
    for k in RUNS0:
        assert set(DIGESTS[k]) == {'config', 'league', 'selected', 'menus', 'pbp', 'plyb',
                                   'pls', 'curves', 'team1', 'team2'}


@pytest.mark.needs_game
@pytest.mark.parametrize('run', RUNS0, ids=[k[1] for k in RUNS0])
def test_loading_sequence_matches_original(games, run):
    _color, _name, home, visitor = run
    _mem, got = load_all(games[0], home, visitor)
    for loader, want in DIGESTS[run].items():
        assert got[loader] == want, '%s: %s differs from the original' % (run[1], loader)


@pytest.mark.needs_game
def test_config_color1(games):
    want = [d['config'] for k, d in DIGESTS.items() if k[0] == 1]
    assert len(want) == 28 and len(set(want)) == 1
    mem = Memory.initial()
    assert L.load_config(mem, str(games[1])) == 1
    assert spec.digest(mem, 'config') == want[0]
    assert mem.sw(L.CFG_COLOR) == 1 and mem.sw(L.CFG_DELAY) == 100


@pytest.fixture(scope='module')
def bills(games):
    mem, _got = load_all(games[0], 'Bills', 'Dolphins')
    return mem


@pytest.mark.needs_game
def test_values(bills):
    """A few values in readable form (also listed in docs/engine/data-structures.md)."""
    m = bills
    assert m.sw(L.PLAY_COUNT) == 97
    assert [m.sw(L.CURVE_COUNT + 2 * i) for i in range(20)] == \
        [22, 39, 52, 39, 33, 37, 29, 36, 47, 29, 19, 28, 25, 18, 16, 6, 6, 7, 17, 6]
    assert [m.sw(L.CURVE_FLAG + 2 * i) for i in range(20)] == \
        [0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1]
    assert [m.ub(L.CAT_WEIGHTS + i) for i in range(19)] == \
        [4, 7, 6, 6, 3, 4, 1, 4, 1, 6, 3, 3, 3, 3, 4, 4, 3, 3, 3]
    assert m.ul(L.PLS_DATE) == 860403                    # Rev. Date: 04/03/86
    assert m.sw(L.STRATEGY_ON) == 1
    assert (m.sw(L.STRATEGY_OFF_N), m.sw(L.STRATEGY_DEF_N)) == (45, 26)
    assert (m.cstr(L.NAME1), m.cstr(L.LONG1)) == (b'Bills', b'Buffalo Bills')
    assert (m.cstr(L.NAME2), m.cstr(L.LONG2)) == (b'Dolphins', b'Miami Dolphins')
    assert (m.sw(L.COACH1), m.sw(L.COACH2), m.sw(L.DIR1), m.sw(L.DIR2)) == (2, 2, 1, -1)
    # BILLS.NFL, first roster line: 4 P 6'3" 201 1 4.8 50 50 50 50 89 John Kidd
    p = L.TEAM1 + 2
    assert [m.ub(p + i) for i in range(11)] == [4, 9, 75, 51, 1, 48, 50, 50, 50, 50, 89]
    assert m.far_cstr(m.ul(p + 11)) == b'John Kidd'
    assert m.sw(L.ROSTER1) == 49
    assert m.far_cstr(m.ul(L.CENT_LABELS[0])) == b'5\x9b'
    # running curve: every y but the last lowered by 1 at load time
    first, n = m.sw(L.CURVE_FIRST + 2), m.sw(L.CURVE_COUNT + 2)
    assert first == 22 and m.sw(L.CURVE_Y + 2 * first) == -10       # file: -9
    assert m.sw(L.CURVE_Y + 2 * (first + n - 1)) == 100           # the last entry stays


@pytest.mark.needs_game
def test_team_file_name_built_after_drive(bills):
    """12CA:008A appends ".nfl" after the whole string at DS:514A, drive letters included."""
    assert bills.cstr(L.DRIVE) == b'c:Dolphins.nfl'


# ---- edited and damaged files (oracle/loaders/variants.py, tests/data/loader_variants.txt)
import variants  # noqa: E402

STEP_ORDER = ['config', 'league', 'selected', 'menus', 'pbp', 'plyb', 'pls', 'curves', 'team1', 'team2']


def read_variants():
    runs = {}
    for line in (ROOT / 'tests' / 'data' / 'loader_variants.txt').read_text().splitlines():
        if line.startswith('#') or not line.strip():
            continue
        p = line.split()
        r = runs.setdefault(p[3], {'home': p[1], 'visitor': p[2], 'digests': {}})
        if p[4] == 'stop':
            r['stop'] = None if p[5] == '-' else p[5]
            r['text'] = b'' if p[6] == '-' else bytes.fromhex(p[6])
        else:
            r['digests'][p[4]] = p[5]
    return runs


VARIANT_RUNS = read_variants()
CHECKED = sorted(v for v in VARIANT_RUNS if v not in variants.EXPECTED_DIFFERENCE)


def test_variant_file_complete():
    assert set(VARIANT_RUNS) == set(variants.VARIANTS)


@pytest.mark.needs_game
@pytest.mark.parametrize('variant', CHECKED)
def test_variant_matches_original(game, tmp_path, variant):
    """The loaders on an edited / damaged copy of the game files: every loader the original
    finished gives the same output, and where the original stops with an error message
    Python stops in the same loader with the same text."""
    r = VARIANT_RUNS[variant]
    d = tmp_path / 'game'
    shutil.copytree(game, d)
    runner.set_color(str(d / 'CONFIG.NFL'), 0)
    variants.VARIANTS[variant][1](str(d))
    mem = Memory.initial()
    got = {}
    py_stop = None
    try:
        L.load_game_data(mem, str(d), r['home'], r['visitor'],
                         after=lambda step: got.__setitem__(step, spec.digest(mem, step)))
    except L.LoadError:
        py_stop = next(st for st in STEP_ORDER if st not in got)
    for step, want in r['digests'].items():
        assert got.get(step) == want, '%s: %s differs from the original' % (variant, step)
    if r['text']:
        assert py_stop == r['stop'] and bytes(mem.console) == r['text']
    else:
        assert mem.console == b''
        if py_stop:                     # the original waits for keys there; not earlier
            assert r['stop'] and STEP_ORDER.index(py_stop) >= STEP_ORDER.index(r['stop'])


def test_speed_without_tenths():
    """A speed written "5" instead of "5.0": the runtime's scanf stops at the missing ".",
    so the tenths, the five ratings and the name keep the previous line's values (the name
    is left empty: the count of items read is too small). Checked against the original by
    the variants team_speed_whole and team_speeds_whole."""
    mem = Memory.initial()
    fr = L._PlayerFrame()
    rec1, rec2 = L.TEAM1 + 2, L.TEAM1 + 2 + 0xF
    L._read_player(mem, b'   4   P    6\' 3"  201   1  4.8  50   60   70   80   89   John Kidd', rec1, fr)
    L._read_player(mem, b'   10  QB   6\' 3"  192   3  5    77   50   50   80   50   Matt Kofler', rec2, fr)
    assert mem.ub(rec2) == 10                         # number, height, weight, years: his own
    assert mem.ub(rec2 + 5) == 5 * 10 + 8             # speed 5, tenths 8 from the line above
    assert [mem.ub(rec2 + 6 + i) for i in range(5)] == [50, 60, 70, 80, 89]   # Kidd's ratings
    assert mem.far_cstr(mem.ul(rec2 + 0xB)) == b''    # no name
