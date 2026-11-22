"""Step 3.7: run_play (root 010E:0000 up to the statistics) and stats_update (010E:19DA)
give the original's result on every snap of the ten Color 0 reference games.

tests/data/report_snaps.txt.gz was recorded from the original (oracle/report/check_trace.py
--record, combined by make_snaps.py). Per game the test keeps one data segment, starting
from the game's initial one, and one far memory (heap names and fonts), starting empty.
Per snap it sets the data segment bytes the snap reads that changed since the last one (I)
and the far bytes it reads for the first time (F), runs run_play and stats_update with the
original's generator state, and expects the generator state after them, the text lines (T)
in order, and exactly the data segment changes of the original (O): no other byte may
change, except the screen-only bytes of the X line.
"""
import gzip
import re

import pytest

from conftest import ROOT
from nflchallenge import report, stats
from nflchallenge.engine import Engine
from nflchallenge.gametime import DSClock
from nflchallenge.memory import DSEG, Memory
from nflchallenge.rng import Rng

RNG_STATE = range(0xB2D0, 0xB2D4)


def _bytes(field, width=4):
    out = {}
    for part in field.split():
        off, hexs = part.split(':')
        for k, v in enumerate(bytes.fromhex(hexs)):
            out[int(off, 16) + k] = v
    return out


def _unescape(s):
    return re.sub(r'\\x([0-9A-F]{2})', lambda m: chr(int(m.group(1), 16)), s).encode('latin-1')


def read_snaps(name='report_snaps.txt.gz'):
    """{game: {'load', 'snaps'}}, and the ignored offsets, of a recorded snaps file."""
    games, cur, ignored = {}, None, set()
    text = gzip.decompress((ROOT / 'tests' / 'data' / name).read_bytes()).decode('ascii')
    for line in text.splitlines():
        tag, _, rest = line.partition(' ')
        if tag == 'X':
            for r in rest.split():
                a, b = (int(x, 16) for x in r.split('-'))
                ignored.update(range(a, b + 1))
        elif tag == '#' and rest.startswith('R'):
            cur = games.setdefault(rest.split()[0], {'snaps': []})
        elif tag == 'L':
            cur['load'] = int(rest, 16)
        elif tag == 'S':
            call, rin, rout = rest.split()
            cur['snaps'].append({'call': int(call), 'rng': int(rin, 16), 'rng_after': int(rout, 16),
                                 'far': {}, 'text': []})
        elif tag == 'I':
            cur['snaps'][-1]['in'] = _bytes(rest)
        elif tag == 'F':
            cur['snaps'][-1]['far'] = _bytes(rest)
        elif tag == 'O':
            cur['snaps'][-1]['out'] = _bytes(rest)
        elif tag == 'T':
            hook, _, t = rest.partition(' ')
            cur['snaps'][-1]['text'].append((int(hook), _unescape(t)))
    return games, ignored


GAMES, IGNORED = read_snaps()


class GameMemory(Memory):
    """The data segment, and far memory by linear address as the traced game had it."""

    def __init__(self, load):
        super().__init__(Memory.initial().ds)
        self.dseg = (DSEG + load) & 0xFFFF
        self.far = bytearray(0x100000)

    def _block(self, ptr):
        seg, off = ptr >> 16, ptr & 0xFFFF
        if seg == self.dseg:
            return self.ds, off
        return self.far, seg * 16 + off


def test_data_complete():
    assert sorted(GAMES) == ['R%02d' % i for i in range(1, 11)]
    calls = {s['call'] for g in GAMES.values() for s in g['snaps']}
    assert calls == {1, 2, 3, 5, 6, 10, 12, 17, 18, 20, 21}
    assert sum(len(g['snaps']) for g in GAMES.values()) == 1873


@pytest.mark.parametrize('name', sorted(GAMES))
def test_report_snaps(name):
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
        report.run_play(e)
        stats.stats_update(e)
        where = '%s snap %d (call %d)' % (name, n + 1, s['call'])
        assert rng.state == s['rng_after'], where
        assert e.screen.log == s['text'], where
        changed = {o: mem.ds[o] for o in range(0x10000)
                   if mem.ds[o] != before[o] and o not in IGNORED and o not in RNG_STATE}
        assert changed == s['out'], where
        for o in IGNORED:                     # the next snap starts from the original's
            mem.ds[o] = before[o]
