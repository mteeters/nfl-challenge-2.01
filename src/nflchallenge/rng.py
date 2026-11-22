"""The game's random-number generator (port step 3.1).

Original code (EXE-relative addresses, see docs/engine/overview.md):

    1553:000B  init      generator constants: taps 5 and 24, 50 shifts per call,
                         divisor 65536.0 (NFL_DET's init.asm also resets the virtual clock)
    1553:00A3  seed      state = the number in SEED.NFL (NFL_DET.EXE), then init
    1553:0124  rand      50 shifts of a 24-bit LFSR on a 32-bit state; returns
                         (state >> 16) / 65536.0, a double in [0, 1)
    0A77:0008  rand10000 (int)(rand() * 10000.0) + 1         -> 1..10000
    130A:0272  random_n  (int)(rand() * (double)n)            -> 0..n-1 (n > 0)

The arithmetic in rand10000 / random_n goes through the runtime's software floating
point, but every value involved is exact: rand() is k / 65536 with k < 2**16, and
k * 10000 or k * n (|n| < 2**15) needs at most 31 bits, so the products and the divide
are exactly representable and the soft-float results equal the integer formulas used
here (checked against every logged multiply and divide in tests/data/fp_vectors.txt).

The game seeds twice at start-up: once in the setup overlay (ov10 196D:0033) before the
coin toss, which draws twice, and again in main (0000:0000) afterwards. A second game in
the same session continues the stream; there is no reseed. See tests/test_rng.py.
"""

MASK32 = 0xFFFFFFFF

TAP_A = 5          # DS:B2D4
TAP_B = 24         # DS:B2D6
ROUNDS = 50        # DS:B2E0
_BIT_A = 1 << (TAP_A - 1)      # DS:B2D8 = 1 << 4
_BIT_B = 1 << (TAP_B - 1)      # DS:B2DC = 1 << 23

SEED_FILE_MAX = 15             # seed.asm reads at most 15 bytes


def parse_seed_file(data: bytes):
    """Seed value from the contents of SEED.NFL, as NFL_DET's seed.asm (1553:00A3) reads it.

    The file must start with a decimal digit; digits are read until the first non-digit
    or the 15th byte, and the value wraps modulo 2**32. Returns None when the file does
    not start with a digit (the patched game then seeds from the BIOS clock instead).
    """
    data = data[:SEED_FILE_MAX]
    if not data or not 0x30 <= data[0] <= 0x39:
        return None
    value = 0
    for b in data:
        if not 0x30 <= b <= 0x39:
            break
        value = (value * 10 + (b - 0x30)) & MASK32
    return value


def to_int16(n: int) -> int:
    """Wrap to a signed 16-bit int (the game's int)."""
    n &= 0xFFFF
    return n - 0x10000 if n & 0x8000 else n


class Rng:
    """The generator state (DS:B2D0, 32 bits) and the three ways the game draws from it.

    on_draw, if set, is called as on_draw(state_before) at every call of rand() - the
    same value the oracle's .rng trace records - so a caller can log draws for comparison.
    """

    __slots__ = ('state', 'on_draw')

    def __init__(self, seed: int = 0, on_draw=None):
        self.on_draw = on_draw
        self.state = 0
        self.seed(seed)

    def seed(self, value: int) -> None:
        """1553:00A3 with SEED.NFL present: the state becomes the seed (mod 2**32)."""
        self.state = value & MASK32

    def _step(self) -> int:
        """1553:0124 without the final division: advance the state, return state >> 16."""
        s = self.state
        if self.on_draw is not None:
            self.on_draw(s)
        for _ in range(ROUNDS):
            bit = (1 if s & _BIT_B else 0) ^ (1 if s & _BIT_A else 0)
            s = ((s << 1) + bit) & MASK32
        k = s >> 16                     # taken before the zero check below
        if s == 0:                      # an all-zero state would stay zero for ever
            s = MASK32
        self.state = s
        return k

    def rand(self) -> float:
        """1553:0124: a double in [0, 1) with 16 significant bits (exact)."""
        return self._step() / 65536.0

    def rand10000(self) -> int:
        """0A77:0008: 1..10000."""
        return (self._step() * 10000 >> 16) + 1

    def random_n(self, n: int) -> int:
        """130A:0272: (int)(rand() * n), truncated toward zero; n is a 16-bit int."""
        n = to_int16(n)
        k = self._step()
        p = k * abs(n) >> 16
        return -p if n < 0 else p
