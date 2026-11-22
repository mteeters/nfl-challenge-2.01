"""Step 3.2: the soft-float library matches the game's own routines bit for bit."""
import os
import random
import sys

import pytest

from conftest import ROOT
from nflchallenge import softfloat as sf

sys.path.insert(0, str(ROOT / 'oracle' / 'softfloat'))
import cases  # noqa: E402
import harness  # noqa: E402

F = sf.from_float
CMPS = ('eq', 'ne', 'gt', 'ge', 'lt', 'le')


def model(op, t, d, i):
    """The module's answer in the harness's format: (r64 masked to the result width, f32)."""
    if op in ('add', 'sub', 'rsub', 'mul', 'div') or op in CMPS:
        r, f = getattr(sf, op)(t, d), 0
    elif op == 'neg':
        r, f = sf.neg(t), 0
    elif op in ('i2d', 'u2d', 'l2d', 'ul2d', 'ld32'):
        r, f = getattr(sf, op)(i), 0
    elif op in ('d2i', 'd2l'):
        r, f = getattr(sf, op)(t), 0
    elif op == 'st32':
        f, r = sf.st32(t)
    return r & harness.WIDTH.get(op, (1 << 64) - 1), f


def first_mismatch(recs, results):
    for (op, t, d, i), (r, f) in zip(recs, results):
        if model(op, t, d, i) != (r, f):
            return '%s t=%x d=%x i=%x: original %x %x, module %x %x' % ((op, t, d, i, r, f) + model(op, t, d, i))
    return None


# --- recorded results of the original routines (no game files needed) -------------

def read_cases():
    recs, res = [], []
    for line in (ROOT / 'tests' / 'data' / 'softfloat_cases.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        op, t, d, i, _arrow, r, f = line.split()
        recs.append((op, int(t, 16), int(d, 16), int(i, 16)))
        res.append((int(r, 16), int(f, 16)))
    return recs, res


def test_recorded_cases():
    """20,000 cases (1,000 per routine) run through the original code by the harness."""
    recs, res = read_cases()
    assert len(recs) == 20000
    assert {r[0] for r in recs} == set(harness.OPS)
    assert first_mismatch(recs, res) is None


def test_game_vectors():
    """The calls logged while the original played R01 (tests/data/fp_vectors.txt)."""
    n = 0
    for line in (ROOT / 'tests' / 'data' / 'fp_vectors.txt').read_text().splitlines():
        p = line.split()
        if not p or p[0].startswith('#'):
            continue
        op = p[0]
        if op in ('add', 'sub', 'mul', 'div'):
            got, want = getattr(sf, op)(int(p[1], 16), int(p[2], 16)), int(p[4], 16)
        elif op in CMPS:
            got, want = getattr(sf, op)(int(p[1], 16), int(p[2], 16)), int(p[4])
        elif op == 'neg':
            got, want = sf.neg(int(p[1], 16)), int(p[3], 16)
        elif op in ('d2i', 'd2l'):
            got, want = getattr(sf, op)(int(p[1], 16)), int(p[3])
        else:                                            # i2d, l2d
            got, want = getattr(sf, op)(int(p[1])), int(p[3], 16)
        assert got == want, line
        n += 1
    assert n == 13951


# --- fresh random cases against the original code (needs the oracle build) -----------

@pytest.mark.needs_oracle
def test_random_against_original(game):
    """New random cases every run (seed printed on failure; set NFL_SF_SEED to repeat)."""
    if not harness.available():
        pytest.skip('oracle/build/emu2 and SFH.COM missing (run sh oracle/setup.sh)')
    seed = int(os.environ.get('NFL_SF_SEED', random.randrange(1 << 30)))
    recs = cases.cases(seed, 500, harness.OPS)
    assert first_mismatch(recs, harness.run(recs)) is None, 'seed %d' % seed


# --- the quirks, spelled out (values checked on the original code) -------------------

def test_truncation_not_rounding():
    assert sf.div(F(1.0), F(3.0)) == 0x3FD5555555555554        # IEEE: ...555
    assert sf.mul(F(3.0), F(0.1)) == 0x3FD3333333333333        # IEEE: ...334
    assert sf.add(F(1.5), F(2.25)) == F(3.75)


def test_operand_order():
    assert sf.sub(F(1.0), F(5.0)) == F(4.0)                    # d - t
    assert sf.rsub(F(1.0), F(5.0)) == F(-4.0)                  # t - d
    assert sf.div(F(6.0), F(3.0)) == F(2.0)                    # t / d
    assert sf.gt(F(2.0), F(1.0)) == 1 and sf.lt(F(2.0), F(1.0)) == 0


def test_conversions():
    assert sf.d2i(F(-7.9)) == -7                               # toward zero
    assert sf.d2i(F(40000.0)) == -25536                        # wraps to 16 bits
    assert sf.d2i(0x47FFFFFFE0000000) == 0                     # 6.8e38 -> 0
    assert sf.d2l(F(-123456.9)) == -123456
    assert sf.i2d(-32768) == F(-32768.0)
    assert sf.l2d(-2 ** 31) == F(-2.0 ** 31)
    assert sf.ul2d(0xFFFFFFFF) == F(4294967295.0)


def test_float_store():
    assert sf.st32(F(0.1))[0] == 0x3DCCCCCD
    assert sf.st32(F(2151.5001220703125))[0] == 0x45067801     # tie rounds away from zero
    assert sf.st32(F(63.999999999999986))[0] == 0x7FFFFFFF     # rounds up to 64: overflow bug
    assert sf.st32(F(-0.4999999999999999))[0] == 0xFFFFFFFF
    assert sf.st32(F(1e39))[0] == 0x7FFFFFFF                   # too large
    assert sf.st32(F(1e-39))[0] == 0                           # too small
    assert sf.st32(F(-1e-39))[0] == 0                          # ... loses the sign


def test_float_load():
    assert sf.ld32(0x3DCCCCCD) == 0x3FB99999A0000000
    assert sf.to_float(sf.ld32(0x7FFFFFFF)) == 6.805646932770577e+38
    assert sf.ld32(0x00000001) == 0                            # zero exponent -> +0
    assert sf.ld32(0x80000000) == 0xB800000000000000           # -0.0 is read as -2**-127


def test_zero_and_signs():
    assert sf.lt(F(-0.0), F(0.0)) == 1 and sf.eq(F(-0.0), F(0.0)) == 0
    assert sf.neg(F(0.0)) == F(0.0)                            # zero keeps its sign
    assert sf.neg(F(2.0)) == F(-2.0)
    assert sf.add(F(0.0), F(-2.5)) == F(-2.5)
    assert sf.div(F(5.0), F(0.0)) == 0x7FFFFFFFFFFFFFFF        # x / 0
    assert sf.div(F(-5.0), F(-0.0)) == 0xFFFFFFFFFFFFFFFF


def test_harness_shell_matches_source(tmp_path):
    """oracle/softfloat/sfh_shell.bin is sfh.asm assembled (needs nasm; skipped otherwise)."""
    import shutil
    import subprocess
    if not shutil.which('nasm'):
        pytest.skip('nasm not installed')
    src = ROOT / 'oracle' / 'softfloat'
    out = tmp_path / 'shell.bin'
    subprocess.run(['nasm', '-f', 'bin', str(src / 'sfh.asm'), '-o', str(out)], check=True, cwd=src)
    assert out.read_bytes() == (src / 'sfh_shell.bin').read_bytes()
