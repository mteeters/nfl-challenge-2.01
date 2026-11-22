"""Step 3.1: the generator reproduces every draw of every reference game."""
import pytest

from conftest import ORACLE, REFERENCE
from nflchallenge.oracle_trace import read_jobs, read_trace
from nflchallenge.rng import MASK32, Rng, parse_seed_file, to_int16

JOBS = {**read_jobs(ORACLE / 'jobs' / 'reference.txt'), **read_jobs(ORACLE / 'jobs' / 'sweepA.txt')}
TRACES = sorted(REFERENCE.glob('*/*/*.rng'))
COIN_TOSS_DRAWS = 2      # the setup overlay seeds, the coin toss draws twice, main reseeds


@pytest.mark.parametrize('path', TRACES, ids=lambda p: '%s/%s' % (p.parent.relative_to(REFERENCE), p.stem))
def test_trace(path):
    """Every generator state in the trace equals the model's, draw for draw."""
    seed = JOBS[path.stem][0]
    draws = read_trace(path)
    seen = []
    rng = Rng(seed, on_draw=seen.append)
    for _ in range(COIN_TOSS_DRAWS):
        rng.rand()
    rng.seed(seed)
    for _ in range(len(draws) - COIN_TOSS_DRAWS):
        rng.rand()
    expected = [d.state for d in draws]
    first = next((i for i, (a, b) in enumerate(zip(seen, expected)) if a != b), None)
    assert first is None, 'draw %d (%s): model %d, oracle %d' % (first, draws[first].site, seen[first], expected[first])
    assert len(seen) == len(expected)


def test_coin_toss_sites():
    """The two draws before the reseed are the coin toss (ov10 196D:5967, 196D:0B0B)."""
    for path in TRACES:
        d = read_trace(path)
        assert [x.caller for x in d[:2]] == ['196D:5967', '196D:0B0B'], path


def test_parse_seed_file():
    assert parse_seed_file(b'12345\r\n') == 12345
    assert parse_seed_file(b'4000000000') == 4000000000
    assert parse_seed_file(b'4294967296') == 0              # wraps modulo 2**32
    assert parse_seed_file(b'4294967297\n') == 1
    assert parse_seed_file(b'007') == 7
    assert parse_seed_file(b'') is None
    assert parse_seed_file(b' 12') is None                  # must start with a digit
    assert parse_seed_file(b'x12') is None
    assert parse_seed_file(b'1234567890123456789') == int(b'123456789012345') % 2 ** 32  # 15 bytes read


def test_zero_state():
    """An all-zero state yields 0 once, then continues from all ones."""
    rng = Rng(0)
    assert rng.rand() == 0.0
    assert rng.state == MASK32


def test_wrappers_ranges():
    rng = Rng(12345)
    vals = [rng.rand10000() for _ in range(20000)]
    assert min(vals) >= 1 and max(vals) <= 10000
    rng = Rng(999)
    for n in (1, 2, 7, 37, 100, 32767):
        assert all(0 <= rng.random_n(n) < n for _ in range(500))
    assert rng.random_n(0) == 0
    assert all(-5 < rng.random_n(-5) <= 0 for _ in range(500))   # truncates toward zero


def test_wrappers_match_float_formulas():
    """The integer formulas equal the original's double arithmetic for every k."""
    for k in range(0, 65536, 7):
        r = k / 65536.0
        assert (k * 10000 >> 16) + 1 == int(r * 10000.0) + 1
        for n in (2, 11, 37, 100, -3):
            p = k * abs(n) >> 16
            assert (-p if n < 0 else p) == int(r * n)


def test_to_int16():
    assert to_int16(0x7FFF) == 32767 and to_int16(0x8000) == -32768 and to_int16(-1) == -1
