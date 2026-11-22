"""Step 3.6: resolve_play (root 046C and the kicking game of overlay 7) gives the original's
result on every play of the ten Color 0 reference games.

tests/data/resolve_calls.txt was recorded from the original (oracle/resolve/check_trace.py
--record). Per game the test keeps one data segment, starting from the game's initial one;
per call it sets the bytes resolve_play reads that changed since the last call (I), runs
the call with the original's generator state, and expects the result, the generator state
after the call and exactly the changes of the original (O) - no other byte may change.
"""
import pytest

from conftest import ROOT
from nflchallenge import play
from nflchallenge.memory import Memory
from nflchallenge.rng import Rng

SCREEN = range(0x5033, 0x5054)       # written by the hurry-up indicator, not ported


def _bytes(field):
    out = {}
    for part in field.split():
        off, hexs = part.split(':')
        for k, v in enumerate(bytes.fromhex(hexs)):
            out[int(off, 16) + k] = v
    return out


def _changes(old, new):
    """{offset: new byte} where the two data segments differ (by 256-byte blocks)."""
    out = {}
    for base in range(0, len(new), 256):
        if old[base:base + 256] != new[base:base + 256]:
            for o in range(base, base + 256):
                if old[o] != new[o]:
                    out[o] = new[o]
    return out


def read_calls():
    games, cur = {}, None
    for line in (ROOT / 'tests' / 'data' / 'resolve_calls.txt').read_text().splitlines():
        if line.startswith('# R'):
            cur = games.setdefault(line[2:].split()[0], [])
        elif line.startswith('C '):
            kind, outs, rin, ax, rout = line[2:].split()
            cur.append({'kind': int(kind), 'outs': tuple(int(o, 16) for o in outs.split(',')),
                        'rng': int(rin, 16), 'ax': int(ax), 'rng_after': int(rout, 16)})
        elif line.startswith('I'):
            cur[-1]['in'] = _bytes(line[1:])
        elif line.startswith('O'):
            cur[-1]['out'] = _bytes(line[1:])
    return games


GAMES = read_calls()


def test_data_complete():
    assert sorted(GAMES) == ['R%02d' % i for i in range(1, 11)]
    kinds = {c['kind'] for g in GAMES.values() for c in g}
    assert kinds == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 20}
    assert sum(len(g) for g in GAMES.values()) > 2000


@pytest.mark.parametrize('name', sorted(GAMES))
def test_resolve_calls(name):
    mem = Memory.initial()
    for n, c in enumerate(GAMES[name]):
        for off, v in c['in'].items():
            mem.set_b(off, v)
        before = bytes(mem.ds)
        rng = Rng()
        rng.state = c['rng']
        y = play.resolve_play(mem, rng, c['kind'], c['outs'])
        where = '%s call %d (kind %d)' % (name, n + 1, c['kind'])
        assert (y, rng.state) == (c['ax'], c['rng_after']), where
        changed = {o: v for o, v in _changes(before, mem.ds).items() if o not in SCREEN}
        assert changed == c['out'], where


def test_frame_catches_stray_index():
    """An index outside the local arrays is an error, not a silent read."""
    f = play.Frame((-0x10, 4))
    f.set_w(-0x10, 1)
    assert f.sw(-0x10) == 1
    with pytest.raises(IndexError):
        f.sw(-0x0C)
    with pytest.raises(ValueError):
        f.sw(-0x0E)
