"""The reference sets are complete and well-formed (no game files needed)."""
import re

import pytest

from conftest import ORACLE, REFERENCE

pytestmark = pytest.mark.skipif(not REFERENCE.exists(), reason='reference/ is not in the public release')

SETS = {
    'color0/R': ('reference.txt', 1),
    'color0/sweepA': ('sweepA.txt', 2),
    'color1/R': ('reference.txt', 1),
    'color1/sweepA': ('sweepA.txt', 2),
}


def jobs(name):
    out = []
    for line in (ORACLE / 'jobs' / name).read_text().splitlines():
        line = line.split('#')[0].strip()
        if line:
            out.append(line.split()[0])
    return out


@pytest.mark.parametrize('ref_set', sorted(SETS))
def test_every_run_present(ref_set):
    job_file, games = SETS[ref_set]
    d = REFERENCE / ref_set
    for name in jobs(job_file):
        assert (d / (name + '.rng')).is_file(), name
        assert (d / (name + '.pbp')).is_file(), name
        stats = (d / name / 'STATS.LOG').read_bytes()
        assert stats.count(b'Results from Game') == games, name
        assert b'\r\n' in stats, 'STATS.LOG must keep its CRLF line ends'


@pytest.mark.parametrize('ref_set', sorted(SETS))
def test_trace_format(ref_set):
    """Every trace line: index, return address, caller, 32-bit generator state."""
    for f in sorted((REFERENCE / ref_set).glob('*.rng')):
        n = 0
        for line in f.read_text().splitlines():
            if line.startswith('#') or not line.strip():
                continue
            p = line.split()
            assert re.fullmatch(r'[0-9A-F]{4}:[0-9A-F]{4}', p[1]) and re.fullmatch(r'[0-9A-F]{4}:[0-9A-F]{4}', p[2]), line
            assert 0 <= int(p[3]) < 2 ** 32, line
            n += 1
        assert n > 1000, f.name
