"""Step 3.4: the C-runtime pieces the loaders use behave like the game's runtime, not like
standard C (see the notes in nflchallenge.crt)."""
import os
import shutil
import subprocess
import sys

import pytest

from conftest import ORACLE, ROOT
from nflchallenge import crt, softfloat
from nflchallenge.crt import EOF, Stream

sys.path.insert(0, str(ORACLE / 'crt'))
import crt_cases  # noqa: E402
import crt_harness  # noqa: E402
import make_crt_cases as crt_make  # noqa: E402


def test_literal_counts_as_item():
    """A matched literal of the format is counted: the team reader depends on it."""
    assert crt.sscanf(b'6\'2"', b'%d\'%d"') == (4, [6, 2])
    line = b'   4   P    6\' 3"  201   1  4.8  50   50   50   50   89   John Kidd'
    n, v = crt.sscanf(line, b'%d %s %d\'%d" %d %d %d.%d %d %d %d %d %d %s %s %s %s')
    assert n == 18                      # 13 conversions + 3 literals + 2 name words
    assert v == [4, b'P', 6, 3, 201, 1, 4, 8, 50, 50, 50, 50, 89, b'John', b'Kidd']


def test_failed_conversion_still_stores():
    """%d stores its value (0) before it finds there were no digits; %s stores ''."""
    assert crt.sscanf(b'x', b'%d') == (0, [0])
    assert crt.sscanf(b'-x', b'%d') == (0, [0])
    assert crt.sscanf(b'12 ', b'%d %s') == (1, [12, b''])  # input ends inside %s: '' stored
    assert crt.sscanf(b'', b'%d') == (-1, [])


def test_numbers():
    assert crt.sscanf(b'+7 -3 70000', b'%d %d %d') == (3, [7, -3, 70000 - 65536])
    assert crt.sscanf(b'70000', b'%ld') == (1, [70000])
    assert crt.sscanf(b'70000', b'%D') == (1, [70000])  # upper-case letter = long
    assert crt.sscanf(b'1234', b'%2d%d') == (2, [12, 34])
    assert crt.sscanf(b'0x1F ff', b'%x %x') == (2, [31, 255])
    assert crt.sscanf(b'4.5', b'%d.%d') == (3, [4, 5])


def test_strings_and_suppression():
    assert crt.sscanf(b'Offense: 45', b'%*s %d') == (2, [45])  # a suppressed item counts too
    assert crt.sscanf(b'  Balanced', b'%1s') == (1, [b'B'])
    assert crt.sscanf(b'ab', b'%c') == (1, [b'a'])          # %c does not skip spaces
    assert crt.sscanf(b' ab', b'%c') == (1, [b' '])


def test_white_space_is_four_characters():
    assert crt.isspace(0x20) and crt.isspace(0x09) and crt.isspace(0x0A) and crt.isspace(0x0D)
    assert not crt.isspace(0x0B) and not crt.isspace(0x0C)
    assert crt.sscanf(b'\x0b5', b'%d') == (0, [0])


def read_all(s):
    out = []
    while True:
        c = s.getc()
        if c == EOF:
            return bytes(out)
        out.append(c)


def test_text_mode():
    assert read_all(Stream(b'a\r\nb\rc\r\r\n')) == b'a\nb\rc\r\n'
    assert read_all(Stream(b'ab\x1acd')) == b'ab'
    s = Stream(b'ab\x1acd')
    read_all(s)
    assert s.getc() == EOF                           # stays at the Ctrl-Z
    assert read_all(Stream(b'a\r\nb', text=False)) == b'a\r\nb'


def test_cr_at_end_of_file():
    """A CR followed by end of file reads as end of file, and leaves the look-ahead flag
    set, so a later CR is returned unchanged."""
    s = Stream(b'x\r')
    assert s.getc() == 0x78
    assert s.getc() == EOF
    assert s.cr_peek


def test_fscanf_leaves_next_character():
    s = Stream(b'10 5 1 7\r\nOffense: 45\r\n')
    assert crt.fscanf(s, b'%d %d %d %d') == (4, [10, 5, 1, 7])
    assert crt.fscanf(s, b'%d %d %d %d') == (0, [0])  # 'O' is not a digit; it is put back
    assert s.fgets(100) == b'Offense: 45\n'
    assert s.fgets(100) is None


def test_fgets_limit():
    s = Stream(b'abcdef\n')
    assert s.fgets(4) == b'abc'
    assert s.fgets(100) == b'def\n'


def test_helpers():
    assert crt.atol(b' -123x') == -123
    assert crt.atol(b'860403') == 860403
    assert crt.strupr(b'Starters\x9b') == b'STARTERS\x9b'
    assert crt.tolower(ord('B')) == ord('b') and crt.tolower(0xC1) == 0xC1


# ---- against the game's own runtime (oracle/crt: CRTH.EXE runs the runtime's code)

def read_recorded(name='crt_cases.txt'):
    lines = (ROOT / 'tests' / 'data' / name).read_text().splitlines()
    head = next(l for l in lines if l.startswith('n '))
    _, n, _, seed, _, block = head.split()
    blocks = [l.split() for l in lines if l[:1].isdigit()]
    return int(n), int(seed), int(block), {int(i): d for i, d in blocks}


def test_recorded_cases():
    """50,000 generated cases: the model's results digest like the original's did."""
    n, seed, block, want = read_recorded()
    cs = crt_cases.generate(n, seed)
    assert len(want) == n // block
    for i in range(0, n, block):
        got = crt_make.block_digest([crt_harness.model(c) for c in cs[i:i + block]])
        assert got == want[i], 'cases %d-%d differ from the original' % (i, i + block - 1)


@pytest.mark.needs_oracle
def test_against_original_runtime():
    """Fresh cases (a different seed each run) through the original runtime."""
    if not crt_harness.available():
        pytest.skip('oracle/build/CRTH.EXE not built (sh oracle/setup.sh)')
    seed = int.from_bytes(os.urandom(4), 'little')
    cs = crt_cases.generate(3000, seed)
    for b in crt_harness.batches(cs):
        for c, got in zip(b, crt_harness.run(b)):
            assert crt_harness.model(c) == got, 'seed %d: %r' % (seed, c[:3])


def test_recorded_printf_cases():
    """100,000 generated sprintf cases: the model's text digests like the original's."""
    n, seed, block, want = read_recorded('printf_cases.txt')
    cs = crt_cases.generate_printf(n, seed)
    assert len(want) == n // block
    for i in range(0, n, block):
        got = crt_make.block_digest([crt_harness.model(c) for c in cs[i:i + block]])
        assert got == want[i], 'sprintf cases %d-%d differ from the original' % (i, i + block - 1)


@pytest.mark.needs_oracle
def test_printf_against_original_runtime():
    """Fresh sprintf cases through the original runtime."""
    if not crt_harness.available():
        pytest.skip('oracle/build/CRTH.EXE not built (sh oracle/setup.sh)')
    seed = int.from_bytes(os.urandom(4), 'little')
    cs = crt_cases.generate_printf(3000, seed)
    for b in crt_harness.batches(cs):
        for c, got in zip(b, crt_harness.run(b)):
            assert crt_harness.model(c) == got, 'seed %d: %r' % (seed, c)


def test_printf_quirks():
    """The runtime's printf where it is not C's (seen in the original, oracle/crt)."""
    d = softfloat.from_float
    assert crt.sprintf(b'%1.1f', d(3.25)) == b'3.3'
    assert crt.sprintf(b'%.0f', d(2.5)) == b'3'
    assert crt.sprintf(b'%e', d(12345.678)) == b'1.234568E+004'
    assert crt.sprintf(b'%g|%g', d(0.0001234), d(123456.0)) == b'0.000123|1.234560E+005'
    assert crt.sprintf(b'%.2d|%.0d|%.2d', 1234, -5, 5) == b'12.34|-5.|0.05'
    assert crt.sprintf(b'%x|%X', 0xBEEF, 0x1BEEF) == b'BEEF|1BEEF'
    assert crt.sprintf(b'%08.2f|%-05d|', d(-1.5), 7) == b'-0001.50|70000|'
    assert crt.sprintf(b'%02d:%02d', 3, 7) == b'03:07'
    assert crt.sprintf(b'%%|%q') == b'%|q'


def test_harness_binary_matches_source(tmp_path):
    """oracle/crt/crth.bin is crth.asm assembled (needs nasm; skipped otherwise)."""
    if not shutil.which('nasm'):
        pytest.skip('nasm not installed')
    out = tmp_path / 'crth.bin'
    subprocess.run(['nasm', '-f', 'bin', str(ORACLE / 'crt' / 'crth.asm'), '-o', str(out)], check=True)
    assert out.read_bytes() == (ORACLE / 'crt' / 'crth.bin').read_bytes()
