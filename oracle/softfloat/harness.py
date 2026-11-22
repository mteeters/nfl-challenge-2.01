"""Run test cases through the ORIGINAL soft-float routines of NFL.EXE.

SFH.COM (built by build.py from your NFL.EXE) runs in the emu2 emulator: it reads
records from IN.BIN, calls the routine in a copy of segment 13F3 the way the game does
(operands pushed on the CPU stack, far call), and writes what the routine left behind
to OUT.BIN. Used by tests/test_softfloat.py and make_cases.py.

    from harness import run, OPS
    run([('add', t_bits, d_bits, 0), ('i2d', 0, 0, -12), ...]) -> [(r64, f32), ...]

r64 is the value left on the stack (a double; for compares / d2i the low 16 bits, for d2l
the low 32 bits), f32 the float written to memory by st32.
"""
import os
import shutil
import struct
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BUILD = os.path.join(ROOT, 'oracle', 'build')
EMU2 = os.environ.get('EMU2', os.path.join(BUILD, 'emu2'))
SFH = os.path.join(BUILD, 'SFH.COM')

OPS = ['add', 'sub', 'rsub', 'mul', 'div', 'neg', 'eq', 'ne', 'gt', 'ge', 'lt', 'le',
       'i2d', 'u2d', 'l2d', 'ul2d', 'd2i', 'd2l', 'ld32', 'st32']
WIDTH = dict.fromkeys(('eq', 'ne', 'gt', 'ge', 'lt', 'le', 'd2i'), 0xFFFF)
WIDTH['d2l'] = 0xFFFFFFFF


def available():
    return os.path.isfile(EMU2) and os.path.isfile(SFH)


def run(records):
    """records: (op, t, d, i) with t, d 64-bit patterns, i a 16/32-bit integer or float
    pattern -> list of (r64, f32), r64 masked to the width of the result."""
    tmp = tempfile.mkdtemp()
    try:
        shutil.copy(SFH, os.path.join(tmp, 'SFH.COM'))
        with open(os.path.join(tmp, 'IN.BIN'), 'wb') as f:
            for op, t, d, i in records:
                f.write(struct.pack('<HQQIH', OPS.index(op), t, d, i & 0xFFFFFFFF, 0))
        subprocess.run([EMU2, 'SFH.COM'], cwd=tmp, check=True, capture_output=True, timeout=3600)
        out = [n for n in os.listdir(tmp) if n.lower() == 'out.bin'][0]   # emu2 lower-cases new names
        data = open(os.path.join(tmp, out), 'rb').read()
        if len(data) != 16 * len(records):
            raise RuntimeError('harness wrote %d bytes for %d records' % (len(data), len(records)))
        res = []
        for k, (op, _t, _d, _i) in enumerate(records):
            r64, f32 = struct.unpack_from('<QI', data, 16 * k)
            res.append((r64 & WIDTH.get(op, (1 << 64) - 1), f32))
        return res
    finally:
        shutil.rmtree(tmp)
