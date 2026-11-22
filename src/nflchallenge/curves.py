"""The result curves of CURVES.NFL and the player-rating lookup (root segment 0A77).

    curve               0A77:0147   draw a result from curve id (yards, a slot, ...)
    curve_interp        0A77:0225   linear interpolation between two entries (soft float)
    get_player_ratings  0A77:0035   the eight ratings of the player in a lineup slot

The curve tables are the ones the loaders filled (nflchallenge.loaders.load_curves):
count, flag and first entry per curve, then y (result) and x (cumulative threshold out of
10000) per entry.
"""
from . import softfloat as sf
from .field import yards_to_goal
from .loaders import CURVE_COUNT, CURVE_FIRST, CURVE_FLAG, CURVE_X, CURVE_Y
from .rng import to_int16

FIELD_GOAL = 8                 # the curve that is a table lookup on the kick distance


def curve(mem, rng, cid):
    """0A77:0147. r = rand10000() (1..10000), except for curve 8 where r = yards to the goal
    + 17 (the kick distance) and nothing is drawn. The result is y of the first entry whose
    x is above r (the last entry if none), interpolated when the curve's flag is set."""
    if cid == FIELD_GOAL:
        r = to_int16(yards_to_goal(mem) + 0x11)
    else:
        r = rng.rand10000()                              # RNG 0A77:0159
    count = mem.sw(CURVE_COUNT + 2 * cid)
    i = mem.sw(CURVE_FIRST + 2 * cid)
    idx = to_int16(count + i - 1)
    for _ in range(max(count, 0)):
        if mem.sw(CURVE_X + 2 * i) > r:
            idx = i
            break
        i += 1
    if mem.sw(CURVE_FLAG + 2 * cid) == 0:
        return mem.sw(CURVE_Y + 2 * idx)
    return curve_interp(mem, cid, idx, r)


def curve_interp(mem, cid, idx, r):
    """0A77:0225: y[idx] - (int)(f * dy) with f = (x[idx] - r) / dx, dy = y[idx] - y[idx-1],
    dx = x[idx] - x[idx-1], each stored as a float first (soft float, truncating). At the
    curve's first entry: y[idx]."""
    y = mem.sw(CURVE_Y + 2 * idx)
    if mem.sw(CURVE_FIRST + 2 * cid) == idx:
        return y
    y0 = mem.sw(CURVE_Y + 2 * (idx - 1))
    dy, _ = sf.st32(sf.l2d(to_int16(y - y0)))                    # LE
    x = mem.sw(CURVE_X + 2 * idx)
    dx, _ = sf.st32(sf.l2d(to_int16(x - mem.sw(CURVE_X + 2 * (idx - 1)))))    # LA
    f, _ = sf.st32(sf.div(sf.i2d(to_int16(x - r)), sf.ld32(dx)))   # L12
    return to_int16(y - sf.d2i(sf.mul(sf.ld32(f), sf.ld32(dy))))


def get_player_ratings(mem, team, slot):
    """0A77:0035: for the team record at DS:team, the player in lineup slot `slot` (0-21;
    11-21 are taken as 0-10: the caller passes the defending team; out of range = 0).
    Returns the eight words the original writes to its output: weight - 150 (unsigned
    byte), years, speed, run, receive, block, pass, kick (signed bytes); the original
    also returns the last one in AX."""
    if slot < 0 or slot > 0x15:
        slot = 0
    if slot > 0xA:
        slot -= 0xB
    player = mem.sb(team + 0x303 + slot)
    p = team + 2 + to_int16(player * 0xF)
    return [mem.ub(p + 3)] + [mem.sb(p + k) for k in range(4, 11)]
