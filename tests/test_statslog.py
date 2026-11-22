"""Step 3.11: the STATS.LOG writer (overlay 9, 2091:0000) writes the original's file.

tests/data/statslog_snaps.txt.gz was recorded from the original (oracle/statslog/check_trace.py
--record): per game, the data segment bytes and the far bytes the writer reads at its
call, and the SHA-256 and length of the STATS.LOG the original left. The games are the
ten Color 0 reference games and the 17 shutouts of the 900 parity games, eight of which
stop in the writer (issue #3: "WRITE", exit code 142, the file cut at a 2 KB boundary).

Two more, P0523 and P0592, stop too in the port: on DOS they do (DOSBox-X, P0523), the
oracle's emulator does not, because of its own interrupt vector table (issue #36). Their
expected files are the emulator's cut at the last full 2 KB block, which is what
DOSBox-X left in both games.
"""
import gzip
import hashlib

import pytest

from conftest import ROOT
from nflchallenge import statslog
from nflchallenge.engine import Engine
from nflchallenge.gametime import DSClock
from nflchallenge.rng import Rng
from test_report import GameMemory, _bytes


def read_games():
    games, cur = {}, None
    text = gzip.decompress((ROOT / 'tests' / 'data' / 'statslog_snaps.txt.gz').read_bytes()).decode('ascii')
    for line in text.splitlines():
        tag, _, rest = line.partition(' ')
        if tag == '#' and rest[:1] in 'RP':
            cur = games.setdefault(rest.split()[0], {'far': {}})
        elif tag == 'L':
            cur['load'] = int(rest, 16)
        elif tag == 'I':
            cur['in'] = _bytes(rest)
        elif tag == 'F':
            cur['far'] = _bytes(rest)
        elif tag == 'H':
            digest, n, code = rest.split()
            cur['sha'], cur['len'], cur['code'] = digest, int(n), int(code)
    return games


GAMES = read_games()


def run(g):
    mem = GameMemory(g['load'])
    for off, v in g['in'].items():
        mem.set_b(off, v)
    for off, v in g['far'].items():
        mem.far[off] = v
    e = Engine(mem, Rng(), DSClock.from_memory(mem))
    e.files = {}
    code = 0
    try:
        statslog.write_logs(e)
    except statslog.ProgramExit as x:
        code = x.code
    return bytes(e.files.get(b'STATS.LOG', b'')), code


def test_data_complete():
    assert sorted(k for k in GAMES if k[0] == 'R') == ['R%02d' % i for i in range(1, 11)]
    assert sum(1 for g in GAMES.values() if g['code'] == 0x8E) == 10


@pytest.mark.parametrize('name', sorted(GAMES))
def test_stats_log(name):
    g = GAMES[name]
    log, code = run(g)
    assert code == g['code']
    assert len(log) == g['len']
    assert hashlib.sha256(log).hexdigest() == g['sha']


@pytest.mark.parametrize('name', ['R%02d' % i for i in range(1, 11)])
def test_reference_file(name):
    """The reference set's own STATS.LOG, byte for byte."""
    log, _code = run(GAMES[name])
    assert log == (ROOT / 'reference' / 'color0' / 'R' / name / 'STATS.LOG').read_bytes()


DOSBOX = {   # STATS.LOG as DOSBox-X left it: "WRITE", 4,096 bytes (issue #36)
    'P0523': 'd176b8b85e0ace0b7c8e27a67d11c970ba1fc0f30151fe09aa2b8e0f01cd99c1',
    'P0592': 'b19c598d86002512dd6b5219272861cdf9ede29345ea76dd7552483c0e2c43cd',
}


@pytest.mark.parametrize('name', sorted(DOSBOX))
def test_as_dosbox(name):
    """The games where the oracle's emulator goes on and DOS stops, as DOSBox-X ran them."""
    log, code = run(GAMES[name])
    assert code == 0x8E
    assert len(log) == 4096
    assert hashlib.sha256(log).hexdigest() == DOSBOX[name]


def test_cut_files_end_on_a_block():
    for g in GAMES.values():
        if g['code'] == 0x8E:
            assert g['len'] % 2048 == 0


def test_log_file_buffering():
    disk = bytearray()
    f = statslog.LogFile(disk)
    f.write(b'a\n' * 1000)                   # 3,000 bytes on the disk side
    assert len(disk) == 2048 and disk[:4] == b'a\r\na'
    f.close()
    assert len(disk) == 3000


def test_log_file_appending():
    """Opened for appending, the first block fills only to the next 2 KB boundary (#45)."""
    disk = bytearray(b'x' * 3000)
    f = statslog.LogFile(disk)
    f.write(b'a' * 2000)
    assert len(disk) == 4096                 # 1,096 bytes up to the boundary
    f.write(b'a' * 2048)
    assert len(disk) == 6144
    f.close()
    assert len(disk) == 5000 + 2048

