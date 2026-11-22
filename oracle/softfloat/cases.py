"""Test cases for the soft-float routines: random bit patterns plus the edge cases that
matter (zero and huge exponents, values next to powers of two, cancellation, equal and
opposite operands for compares, small integers, game-like magnitudes)."""
import random, struct

M64 = (1 << 64) - 1


def D(x):
    return struct.unpack('<Q', struct.pack('<d', x))[0]


def rand_double(r):
    k = r.random()
    if k < 0.10:                                  # any bit pattern
        return r.getrandbits(64)
    if k < 0.15:                                  # zero exponent, garbage mantissa / sign
        return (r.getrandbits(1) << 63) | r.getrandbits(52)
    if k < 0.20:                                  # extreme exponents
        e = r.choice([1, 2, 0x7FE, 0x7FF, 0x400, 0x3FF, r.randrange(0x780, 0x800), r.randrange(1, 0x80)])
        return (r.getrandbits(1) << 63) | (e << 52) | r.getrandbits(52)
    if k < 0.35:                                  # near powers of two (rounding edges)
        e = r.randrange(0x3C0, 0x440)
        m = r.choice([0, 1, 2, (1 << 52) - 1, (1 << 52) - 2, (1 << 52) - (1 << 29), (1 << 52) - (1 << 28),
                      (1 << 28), (1 << 28) - 1, (1 << 29) - 1, r.getrandbits(52) | ((1 << 52) - (1 << 30))])
        return (r.getrandbits(1) << 63) | (e << 52) | m
    if k < 0.55:                                  # small integers and halves
        v = r.randrange(-40000, 40000) / r.choice([1, 2, 4, 10, 100, 1000])
        return D(v)
    if k < 0.75:                                  # game-like magnitudes
        return D(r.uniform(-1e5, 1e5) * 10 ** r.randrange(-6, 2))
    return (r.getrandbits(1) << 63) | (r.randrange(0x380, 0x480) << 52) | r.getrandbits(52)


def rand_int(r, bits):
    k = r.random()
    if k < 0.3:
        return r.choice([0, 1, -1, 2, -2, (1 << (bits - 1)) - 1, -(1 << (bits - 1)), 0x7F, 0x80, 0xFF, 10000, -10000])
    return r.getrandbits(bits)


def rand_float32(r):
    k = r.random()
    if k < 0.3:
        return r.getrandbits(32)
    if k < 0.4:
        return (r.getrandbits(1) << 31) | r.getrandbits(23)      # zero exponent
    v = struct.unpack('<I', struct.pack('<f', r.uniform(-1e4, 1e4) * 10 ** r.randrange(-6, 3)))[0]
    return v


def cases(seed, n_per_op, ops):
    """n_per_op cases for each op, reproducible from seed."""
    r = random.Random(seed)
    out = []
    for op in ops:
        for _ in range(n_per_op):
            t, d, i = rand_double(r), rand_double(r), 0
            if op in ('eq', 'ne', 'gt', 'ge', 'lt', 'le') and r.random() < 0.25:
                d = t if r.random() < 0.5 else t ^ (1 << 63)     # equal / opposite sign
            if op in ('add', 'sub', 'rsub') and r.random() < 0.25:
                d = (t ^ (1 << 63)) if r.random() < 0.5 else (t + r.randrange(-3, 4)) & M64   # cancellation
            if op in ('i2d', 'u2d'):
                i = rand_int(r, 16) & 0xFFFF
            elif op in ('l2d', 'ul2d'):
                i = rand_int(r, 32) & 0xFFFFFFFF
            elif op == 'ld32':
                i = rand_float32(r)
            out.append((op, t, d, i))
    return out
