"""Step 3.12: whole sessions from nothing (nflchallenge.startup): the start-up, the coin
toss, the games, STATS.LOG and the way to the next game give the reference runs' files.

For each reference run the session is played in Python as the oracle's runner plays it
(NFL.EXE /l, Color 0, computer coaches, the home team defending to the right) and
compared with the run's files in reference/color0: the generator's sequence (the state
before every draw, the .rng trace's last column), the play-by-play (.pbp, the coin toss
included) and STATS.LOG. Needs the original game files (game/ or $NFL_GAME).

The field's images are checked too: every byte of them the game reads (recorded in
tests/data/game_snaps.txt.gz, step 3.10) is the one the port loaded.
"""
import pytest

from conftest import REFERENCE
from nflchallenge import loaders, pbp, rngsites, startup
from nflchallenge.memory import Memory
from nflchallenge.rng import Rng
from test_report import read_snaps

JOBS = {}
for sub, jobs in (('R', 'reference.txt'), ('sweepA', 'sweepA.txt')):
    for line in (REFERENCE.parent / 'oracle' / 'jobs' / jobs).read_text().splitlines():
        line = line.split('#')[0].strip()
        if line:
            name, seed, home, visitor = line.split()
            JOBS[name] = (sub, int(seed), home, visitor)

SWEEP = ['A01', 'A10', 'A11', 'A29']     # A10 and A29 have an overtime, A11 offsetting penalties (#17)


def read_rng(path):
    return [int(line.split()[3]) for line in path.read_text().splitlines() if not line.startswith('#')]


def read_sites(path):
    return [rngsites.oracle_site(*line.split()[1:3])
            for line in path.read_text().splitlines() if not line.startswith('#')]


def assert_sites(rec, path):
    """Every draw was made at the oracle's site, by the port's # RNG comments."""
    for i, ((_s, where, sites, _n), site) in enumerate(zip(rec.draws, read_sites(path))):
        assert site in sites, 'draw %d: %s says %s, the oracle drew at %s' % (i, where, sorted(sites), site)


def play(game, name, games, sub=None, args=(b'/l',)):
    sub0, seed, home, visitor = JOBS[name]
    sub = sub or sub0
    rec = rngsites.Recorder()
    s = startup.run_session(game, seed, home, visitor, games=games, color=0, args=args,
                            rng=Rng(on_draw=rec))
    ref = REFERENCE / 'color0' / sub
    assert rec.states == read_rng(ref / (name + '.rng'))
    assert_sites(rec, ref / (name + '.rng'))
    assert pbp.lines(s.e.screen) == (ref / (name + '.pbp')).read_text(encoding='utf-8').splitlines()
    assert bytes(s.e.files[b'STATS.LOG']) == (ref / name / 'STATS.LOG').read_bytes()
    return s


@pytest.mark.parametrize('name', ['R%02d' % i for i in range(1, 11)])
def test_reference_session(game, name):
    play(game, name, 1)


@pytest.mark.parametrize('name', SWEEP)
def test_two_game_session(game, name):
    """Two games: the second follows "Another game" and "pick new teams" (no), the depth
    charts are reset and the toss is made again (196D:0B24); the stream goes on."""
    s = play(game, name, 2)
    assert s.games == 2


def _first_reads():
    """R01's recorded data segment and far bytes, each at the game's first read."""
    games, _ignored = read_snaps('game_snaps.txt.gz')
    g = games['R01']
    ds, far = {}, {}
    for snap in g['snaps']:
        for off, v in snap['in'].items():
            ds.setdefault(off, v)
        for off, v in snap['far'].items():
            far.setdefault(off, v)
    return g['load'], ds, far


def test_images(game):
    load, ds, far = _first_reads()
    s = startup.Session(game, 12345, 'Bills', 'Dolphins', color=0)
    s.start()
    mem = s.e.mem
    recs = [0xA43A, 0xA442] + [0xA660 + 8 * k for k in range(0xF3)]
    checked = 0
    for rec in recs:
        if rec + 4 not in ds:
            continue
        for k in range(4):                      # the size bytes the game read
            if rec + k in ds:
                assert mem.ub(rec + k) == ds[rec + k], hex(rec + k)
        b = [ds.get(rec + k, 0) for k in range(8)]   # (bytes not recorded: still 0)
        off, seg = b[4] | b[5] << 8, b[6] | b[7] << 8
        for i in range(mem.uw(rec) * mem.uw(rec + 2)):
            lin = seg * 16 + off + i
            if lin in far:
                assert mem.far_ub(mem.ul(rec + 4), i) == far[lin], (hex(rec), i)
                checked += 1
    assert checked > 1000


def test_switches():
    mem = Memory.initial()
    startup.parse_switches(mem, [b'/L', b'/a', b'x', b'/d', b'/I'])
    assert mem.sw(startup.SW_LOG) == 1 and mem.sw(startup.SW_REPLAY) == 1
    assert mem.sw(startup.ADVANCED1) == 1 and mem.sw(startup.ADVANCED2) == 1
    mem = Memory.initial()
    startup.parse_switches(mem, [b'/r7', b'/s'])
    assert mem.sw(startup.RESUME) == 1 and mem.sw(startup.RESUME_SLOT) == 7
    assert mem.sw(startup.SEASON) == 0               # /s after /r is ignored


def test_special_teams_pick(game):
    """196D:097B gives the special teams the original had at the start of R01."""
    _load, ds, _far = _first_reads()
    mem = Memory.initial()
    loaders.load_game_data(mem, str(game), 'Bills', 'Dolphins')
    for off in range(loaders.SPECIAL_TEAMS, loaders.SPECIAL_TEAMS + 0x28):
        if off in ds:
            assert mem.ub(off) == ds[off], hex(off)


@pytest.mark.parametrize('name', ['R%02d' % i for i in range(1, 11)])
def test_advanced_session(game, name):
    """Step 3.13: both coaches Advanced (/A), reference/color0/advR."""
    play(game, name, 1, sub='advR', args=(b'/l', b'/A'))


@pytest.mark.parametrize('name', ['A01', 'A20'])
def test_advanced_two_games(game, name):
    """Two games with Advanced coaches; A20 stops with WRITE in its second game (#3, #45)."""
    from nflchallenge import statslog
    sub, seed, home, visitor = JOBS[name]
    if name == 'A20':
        rec = rngsites.Recorder()
        s = startup.Session(game, seed, home, visitor, args=(b'/l', b'/A'), color=0,
                            rng=Rng(on_draw=rec))
        with pytest.raises(statslog.ProgramExit) as x:
            s.start()
            while s.more() and s.games < 2:
                s.play(last=s.games + 1 == 2)
        assert x.value.code == 0x8E
        ref = REFERENCE / 'color0' / 'advA'
        assert rec.states == read_rng(ref / 'A20.rng')
        assert_sites(rec, ref / 'A20.rng')
        assert pbp.lines(s.e.screen) == (ref / 'A20.pbp').read_text(encoding='utf-8').splitlines()
        assert bytes(s.e.files[b'STATS.LOG']) == (ref / 'A20' / 'STATS.LOG').read_bytes()
    else:
        play(game, name, 2, sub='advA', args=(b'/l', b'/A'))


def test_overlay_residency():
    from nflchallenge import overlays
    mem = Memory.initial()
    assert overlays.enter(mem, 7) is False        # ov7 in memory at the first game
    assert overlays.enter(mem, 0) is True
    assert overlays.enter(mem, 8) is True         # a child of ov7 brings ov7 back
    assert overlays.enter(mem, 7) is False



def test_rng_sites():
    """oracle_site, and python_site for a line without a comment."""
    assert rngsites.oracle_site('0A77:001E', '0A77:0159') == '0A77:0159'
    assert rngsites.oracle_site('130A:0285', '196D:009F') == '196D:009F'
    assert rngsites.oracle_site('20EA:0222', '20EA:0100') == '20EA:0222'
    rec = rngsites.Recorder()
    Rng(1, on_draw=rec).rand10000()
    (_state, where, sites, n), = rec.draws
    assert where.endswith('test_session.py:%d' % (test_rng_sites.__code__.co_firstlineno + 6))
    assert sites == frozenset() and n == 0
