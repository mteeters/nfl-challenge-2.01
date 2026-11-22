"""The C runtime's software floating point (root segment 13F3), bit for bit.

NFL.EXE has no 8087 code: every ``double`` operation calls a routine in segment 13F3
that works on IEEE bit patterns with 16-bit integer instructions. Those routines do
not behave like IEEE hardware: add, multiply and divide truncate instead of rounding,
the double-to-int conversions keep only the low 16 / 32 bits (and give 0 for huge
values), float stores round half away from zero and turn values that round up to a
power of two into +-6.8e38, there are no NaNs or infinities, and so on. Python floats
would differ in the last bits often enough to change a game, so the port does all
double arithmetic through this module.

Each function below is a literal transcription of one routine, done on 16-bit words
exactly as the 8086 code does them (including its wrap-arounds). Values are passed
as 64-bit IEEE bit patterns (``int``), floats as 32-bit patterns.

Operand order follows the FP stack: ``t`` is the value on top of the stack (pushed
last), ``d`` the one below it. The routine names in the original and what they
compute:

=====  =======  ===================================================
entry  here     result
=====  =======  ===================================================
02F1   add      t + d
02E8   sub      d - t
02DF   rsub     t - d
0426   mul      t * d
04EC   div      t / d
0244   neg      -x (only if the exponent field is non-zero)
05A7   eq       t == d          05AF  ne   t != d
05B7   gt       t >  d          05BF  ge   t >= d
05C7   lt       t <  d          05CF  le   t <= d
03E9   i2d      int -> double   03D8  l2d  long -> double
03C4   u2d      unsigned -> double    03B3  ul2d  unsigned long -> double
0254   d2i      double -> int   0294  d2l  double -> long
0648   ld32     float -> double
068E   st32     double -> float (and the double left on the stack)
=====  =======  ===================================================

See docs/engine/soft-float.md and docs/port/3.2-softfloat.md.
"""
from __future__ import annotations

import struct

M16 = 0xFFFF
M64 = (1 << 64) - 1
EXP = 0x7FF0          # exponent field in the top word
SIGN = 0x8000
TWO52 = 0x4330000000000000   # 2**52, used by d2i / d2l
TWO52_EXP = 0x4330

__all__ = [
    'add', 'sub', 'rsub', 'mul', 'div', 'neg',
    'eq', 'ne', 'gt', 'ge', 'lt', 'le', 'compare',
    'i2d', 'u2d', 'l2d', 'ul2d', 'd2i', 'd2l', 'ld32', 'st32',
    'from_float', 'to_float', 'from_float32', 'to_float32',
]


# --- bit patterns <-> words and Python floats ------------------------------------

def _words(x: int) -> list[int]:
    """64-bit pattern -> [w0, w1, w2, w3] (w3 = top word with sign and exponent)."""
    return [(x >> s) & M16 for s in (0, 16, 32, 48)]


def _join(w) -> int:
    return (w[0] & M16) | (w[1] & M16) << 16 | (w[2] & M16) << 32 | (w[3] & M16) << 48


def from_float(f: float) -> int:
    """Python float -> 64-bit pattern (exact; for constants and tests)."""
    return struct.unpack('<Q', struct.pack('<d', f))[0]


def to_float(x: int) -> float:
    """64-bit pattern -> Python float (for display; do not compute with it)."""
    return struct.unpack('<d', struct.pack('<Q', x & M64))[0]


def from_float32(f: float) -> int:
    return struct.unpack('<I', struct.pack('<f', f))[0]


def to_float32(x: int) -> float:
    return struct.unpack('<f', struct.pack('<I', x & 0xFFFFFFFF))[0]


# --- the unpacked format and the helpers 019B / 01C7 / 01E6 -----------------------
#
# Unpacked (12 bytes on the stack): [sign, exp, m0, m1, m2, m3]
#   sign = top & 0x8000, exp = top & 0x7FF0 (still shifted left by 4),
#   m0..m3 = mantissa little-endian, m3 = (top & 0xF) | 0x10 (hidden bit at bit 4).

def _unpack(x: int) -> list[int]:
    w = _words(x)
    return [w[3] & SIGN, w[3] & EXP, w[0], w[1], w[2], (w[3] & 0xF) | 0x10]


def _pack(u) -> int:
    top = (u[5] & 0xF) | (u[0] & M16) | (u[1] & M16)
    return _join((u[2], u[3], u[4], top))


def _mant(u) -> int:
    return u[2] | u[3] << 16 | u[4] << 32 | u[5] << 48


def _set_mant(u, m: int) -> None:
    m &= M64
    u[2], u[3], u[4], u[5] = m & M16, (m >> 16) & M16, (m >> 32) & M16, m >> 48


def _normalize(u) -> None:
    """01E6: zero -> sign 0, exp 0; else shift until the top word is 000x 0001 xxxx.

    Right shifts truncate. The exponent is adjusted in steps of 0x10 with 16-bit
    wrap-around and no range check.
    """
    m = _mant(u)
    if m == 0:
        u[0] = 0
        u[1] = 0
        return
    while (m >> 48) & 0xFFE0:
        m >>= 1
        u[1] = (u[1] + 0x10) & M16
    while not (m >> 48) & 0x10:
        m = (m << 1) & M64
        u[1] = (u[1] - 0x10) & M16
    _set_mant(u, m)


# --- add / sub (02DF, 02E8, 02F1) --------------------------------------------------

def _add_tail(t: int, d: int) -> int:
    """02F4: the common body of add / sub / rsub (signs already flipped)."""
    tw, dw = _words(t), _words(d)
    if not tw[3] & EXP:
        res = dw                              # t is zero: result d
    elif not dw[3] & EXP:
        res = tw                              # d is zero: result t
    else:
        a = _unpack(t)                        # at sp       (si)
        b = _unpack(d)                        # at bp-0x0C  (di)
        si, di = a, b
        diff = (si[1] - di[1]) & M16
        if diff:
            if diff & 0x8000:                 # jns not taken
                si, di = di, si
                diff = (-diff) & M16
            di[1] = (di[1] + diff) & M16
            # shift di's mantissa right by diff >> 4 bits, truncating
            _set_mant(di, _mant(di) >> (diff >> 4) if (diff >> 4) < 64 else 0)
        if not (di[0] ^ si[0]) & 0x8000:
            _set_mant(di, _mant(di) + _mant(si))          # carry out dropped
        else:
            m = (_mant(di) - _mant(si)) & M64             # borrow dropped
            if m >> 63:
                m = (-m) & M64
                di[0] ^= 0x8000
            _set_mant(di, m)
        _normalize(di)
        res = _words(_pack(di))
    res = list(res)
    if not res[3] & EXP:                      # 03A1: zero exponent -> top word 0
        res[3] = 0
    return _join(res)


def add(t: int, d: int) -> int:
    """02F1: t + d."""
    return _add_tail(t, d)


def sub(t: int, d: int) -> int:
    """02E8: d - t (flips the sign of t, whatever its value, then adds)."""
    return _add_tail(t ^ (1 << 63), d)


def rsub(t: int, d: int) -> int:
    """02DF: t - d (flips the sign of d, then adds)."""
    return _add_tail(t, d ^ (1 << 63))


def neg(x: int) -> int:
    """0244: flips the sign bit only when the exponent field is non-zero."""
    if (x >> 48) & EXP:
        return x ^ (1 << 63)
    return x


# --- mul (0426) ------------------------------------------------------------------

# cs:04C5, 13 triples (byte offsets from the accumulator base): source 1, source 2,
# destination of the 32-bit product. Offsets 0x10..0x16 are t's mantissa words,
# 0x1C..0x22 are d's; 0x00..0x0B is the accumulator (later: sign, exp, m0..m3).
_MUL_TABLE = bytes.fromhex(
    '22160a 201608 221408 201406 1e1606 1e1404 1e1202 221206 201204'
    '1c1604 1c1402 221004 201002')


def mul(t: int, d: int) -> int:
    """0426: t * d, 13 partial products of 16x16 bits; the low bits are dropped."""
    tw, dw = _words(t), _words(d)
    if not dw[3] & EXP:
        return d                              # d is zero: result d, unchanged
    if not tw[3] & EXP:
        return t                              # t is zero: result t
    # The routine's stack frame as a byte-addressed scratch area (offset = from si):
    #   0x00..0x0B accumulator, 0x0C..0x17 unpacked t, 0x18..0x23 unpacked d.
    mem = [0] * 0x12                           # 18 words
    a, b = _unpack(t), _unpack(d)
    mem[6:12] = a
    mem[12:18] = b
    for k in range(13):
        s1, s2, dst = _MUL_TABLE[3 * k: 3 * k + 3]
        x = mem[s1 >> 1]
        if not x:
            continue
        p = x * mem[s2 >> 1]
        i = dst >> 1
        lo = mem[i] + (p & M16)
        mem[i] = lo & M16
        hi = mem[i + 1] + (p >> 16) + (lo >> 16)
        mem[i + 1] = hi & M16
        if hi >> 16:
            i += 2
            while True:
                mem[i] = (mem[i] + 1) & M16
                if mem[i]:
                    break
                i += 1
    acc = mem[0:6]
    acc[1] = (b[1] - 0x4030 + a[1]) & M16     # [bp-0x22]: exponent
    acc[0] = b[0] ^ a[0]                      # [bp-0x24]: sign
    _normalize(acc)
    return _pack(acc)


# --- div (04EC) ------------------------------------------------------------------

def div(t: int, d: int) -> int:
    """04EC: t / d, restoring division producing 53 quotient bits (truncated)."""
    tw, dw = _words(t), _words(d)
    if not tw[3] & EXP:
        return t                              # 0 / d: result t
    if not dw[3] & EXP:                       # t / 0: 0xFFFF.. with d's top | 0x7FFF
        return _join((M16, M16, M16, dw[3] | 0x7FFF))
    a = _unpack(t)
    b = _unpack(d)
    rem = _mant(a)                            # bp-8 .. bp-2
    quo = 0                                   # bp-0x10 .. bp-0x0A
    bm = _mant(b)                             # bp-0x1C .. bp-0x16
    for _ in range(0x35):
        if bm <= rem:                         # compare from the top word; equal -> subtract
            rem = (rem - bm) & M64
            bit = 1
        else:
            bit = 0
        # rcl over 8 words: quotient (low 64 bits) then remainder
        v = ((rem << 64) | quo) << 1 | bit
        quo = v & M64
        rem = (v >> 64) & M64
    q = [a[0] ^ b[0], (a[1] - ((b[1] - 0x3FF0) & M16)) & M16, 0, 0, 0, 0]
    _set_mant(q, quo)
    _normalize(q)
    return _pack(q)


# --- compares (05A7 .. 05CF) -----------------------------------------------------

def _signed8(b: int) -> int:
    return b - 0x100 if b & 0x80 else b


def compare(mask: int, t: int, d: int) -> int:
    """05D5: the common body. mask = the routine's ax (al: bits for t<d / t==d /
    t>d = 1 / 2 / 4 when both are non-negative; ah: used when both are negative)."""
    al, ah = mask & 0xFF, mask >> 8
    ch = (t >> 56) & 0xFF                     # sign byte of t
    dh = (d >> 56) & 0xFF                     # sign byte of d
    if (ch | dh) & 0x80:
        if not (ch ^ dh) & 0x80:
            al = ah                           # both negative: reversed bits
        else:                                 # different signs
            return 1 if al & (1 if _signed8(dh) >= _signed8(ch) else 4) else 0
    tw, dw = _words(t), _words(d)
    for k in (3, 2, 1, 0):
        if tw[k] != dw[k]:
            return 1 if al & (4 if tw[k] > dw[k] else 1) else 0
    return 1 if al & 2 else 0


def eq(t: int, d: int) -> int:
    return compare(0x202, t, d)


def ne(t: int, d: int) -> int:
    return compare(0x505, t, d)


def gt(t: int, d: int) -> int:
    return compare(0x104, t, d)


def ge(t: int, d: int) -> int:
    return compare(0x306, t, d)


def lt(t: int, d: int) -> int:
    return compare(0x401, t, d)


def le(t: int, d: int) -> int:
    return compare(0x603, t, d)


# --- integer conversions ---------------------------------------------------------

def _from_magnitude(sign: int, lo: int, hi: int) -> int:
    """0408: [sign, 0x4330, lo, hi, 0, 0], normalized and packed."""
    u = [sign, TWO52_EXP, lo & M16, hi & M16, 0, 0]
    _normalize(u)
    return _pack(u)


def l2d(n: int) -> int:
    """03D8: signed 32-bit -> double."""
    n &= 0xFFFFFFFF
    sign = 0
    if n & 0x80000000:
        n = (-n) & 0xFFFFFFFF
        sign = SIGN
    return _from_magnitude(sign, n & M16, n >> 16)


def i2d(n: int) -> int:
    """03E9: signed 16-bit -> double."""
    n &= M16
    return l2d(n - 0x10000 if n & 0x8000 else n)


def ul2d(n: int) -> int:
    """03B3: unsigned 32-bit -> double."""
    n &= 0xFFFFFFFF
    return _from_magnitude(0, n & M16, n >> 16)


def u2d(n: int) -> int:
    """03C4: unsigned 16-bit -> double."""
    return _from_magnitude(0, n & M16, 0)


def _d2_common(x: int):
    sign = (x >> 48) & SIGN
    mag = x & ~(1 << 63) & M64
    return sign, _words(add(TWO52, mag))      # t = 2**52 (pushed last), d = |x|


def d2i(x: int) -> int:
    """0254: double -> signed 16-bit, by adding 2**52 and taking the low word.

    Truncates toward zero; anything too large wraps or gives 0 (no range check).
    Returns a Python int in -32768..32767.
    """
    sign, w = _d2_common(x)
    r = w[0]
    if sign:
        r = (-r) & M16
    return r - 0x10000 if r & 0x8000 else r


def d2l(x: int) -> int:
    """0294: double -> signed 32-bit (low two words after adding 2**52)."""
    sign, w = _d2_common(x)
    r = w[0] | w[1] << 16
    if sign:
        r = (-r) & 0xFFFFFFFF
    return r - 0x100000000 if r & 0x80000000 else r


# --- float loads and stores ------------------------------------------------------

def ld32(f: int) -> int:
    """0648: float pattern -> double pattern.

    Shifts the float right 3 bits (arithmetic), keeps sign + 11 bits, adds 0x3800 to
    the top word. A result whose top word (sign, exponent, top mantissa bits) is 0
    becomes +0.0 entirely.
    """
    hi, lo = (f >> 16) & M16, f & M16
    v = (hi << 32 | lo << 16)                 # ax:dx:bx, bx = 0
    if hi & 0x8000:
        v |= 0xFFFF << 48                     # sign for the arithmetic shift
    v >>= 3
    ax, dx, bx = (v >> 32) & M16, (v >> 16) & M16, v & M16
    ax &= 0x8FFF
    if not ax:
        return 0
    ax = (ax + 0x3800) & M16
    return _join((0, bx, dx, ax))


def st32(x: int) -> tuple[int, int]:
    """068E: double -> float pattern, rounded; returns (float, double left on stack).

    The routine rounds the double in place on the FP stack and leaves it there; the
    second return value is that double. (Every one of the game's 190 calls drops it
    with "add sp, 8", so the game never sees the modified value.)

    Rounding adds half a float ulp (0x1000 in w1, i.e. mantissa bit 28; the bits
    below it are ignored, so exact ties round away from zero) and carries into the 4
    mantissa bits of the top word. If that carries into the hidden bit (the value
    rounds up to the next power of two), the mantissa is shifted right and then:
    - if any of the exponent bits 0x7800 are set - which is the case for every
      normal-sized number - the result is the overflow pattern (see below);
    - otherwise the original adds 0x10 to w1 where the exponent should have been
      incremented (a bug with no visible effect: such tiny values underflow to 0).
    Exponents too large (and the case above) give the float 0x7FFFFFFF with the sign
    of the double: about +-6.8e38 when this runtime reads it back with ld32.
    Exponents too small give +0.
    """
    w = _words(x)
    di = w[3] & 0xF
    s = w[1] + 0x1000
    w[1] = s & M16
    s = w[2] + (s >> 16)
    w[2] = s & M16
    di += s >> 16
    overflow = False
    if di & 0x10:
        di -= 0x10
        v = (di << 32 | w[2] << 16 | w[1]) >> 1   # shr di / rcr w2 / rcr w1
        di, w[2], w[1] = v >> 32, (v >> 16) & M16, v & M16
        if w[3] & 0x7800:
            overflow = True
        else:
            w[1] = (w[1] + 0x10) & M16
    if not overflow:
        w[3] = (w[3] & 0xFFF0) | di
        e = ((w[3] & EXP) - 0x3FF0) & M16
        e = e - 0x10000 if e & 0x8000 else e
        if e >= 0x7F0:
            overflow = True
        elif e <= -0x7F0:
            return 0, _join(w)
        else:
            ax = (w[3] - 0x3800) & M16
            if ax & 0x8000:
                ax |= 0x1000
            v = ((ax << 32 | w[2] << 16 | w[1]) << 3) >> 16
            return v & 0xFFFFFFFF, _join(w)
    ax = w[3] | 0x7FFF
    return (ax << 16) | 0xFFFF, _join(w)
