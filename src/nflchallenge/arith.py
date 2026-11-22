"""Arithmetic helpers shared by the engine modules: the game's int division, its float
locals, the double constants in the data segment and its rounding routine.

    cdiv      C's int division (idiv: truncates toward zero)
    flt       a double stored into a float variable (soft-float st32): the 32-bit pattern
    const     a double constant in the data segment (64-bit pattern at DS:addr)
    round_d   130A:0204, the game's "round to nearest int" of a double

Float variables are kept as their 32-bit patterns and read back with softfloat.ld32,
as the original does: every store rounds to float, every load widens again.
"""
from . import softfloat as sf
from .rng import to_int16


def cdiv(a, b):
    """a / b for 16-bit ints as the 8086 idiv computes it (toward zero), wrapped to 16 bits."""
    q = abs(a) // abs(b)
    return to_int16(q if (a < 0) == (b < 0) else -q)


def flt(x):
    """st32: the double x stored as a float (its 32-bit pattern)."""
    return sf.st32(x)[0]


def const(mem, addr):
    """The double at DS:addr (its 64-bit pattern)."""
    return mem.ul(addr) | mem.ul(addr + 4) << 32


ROUND_ZERO, ROUND_POS, ROUND_NEG = 0x44FA, 0x4502, 0x450A     # 0.0, +0.5, -0.5


def round_d(mem, x):
    """130A:0204: (int)(x + 0.5) when 0.0 < x, else (int)(x + -0.5) (double x)."""
    if sf.lt(const(mem, ROUND_ZERO), x):
        return sf.d2i(sf.add(const(mem, ROUND_POS), x))
    return sf.d2i(sf.add(const(mem, ROUND_NEG), x))
