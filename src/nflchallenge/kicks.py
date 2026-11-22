"""The kicking game (overlay 7, segment 1C22): punts, field goals, kickoffs and their
returns. Called by play.resolve_play; the state they read and write is play's.

    punt             1C22:0003      onside_kick       1C22:0F7B
    punt_return      1C22:011F      onside_recovery   1C22:0FA8
    punt_bounce      1C22:05CA      squib_kick        1C22:1053
    coffin_punt      1C22:063C      squib_return      1C22:1080
    coffin_return    1C22:070D      free_kick         1C22:10E0
    field_goal       1C22:089F
    kickoff          1C22:0A67
    kickoff_return   1C22:0AFD
"""
from . import overlays as _overlays
from . import softfloat as sf
from .arith import cdiv, const, flt, round_d
from .curves import curve, get_player_ratings
from .loaders import TEAM1, TEAM2
from .play import (BALL_CARRIER, KICK_DISTANCE, KICK_YARDS_TO_GOAL, OUT_OF_BOUNDS, PASS_RESULT,
                   PENALTY_CODE, PENALTY_SPOT_YARDS, PLAY_KIND, TACKLER, TEAM_WITH_BALL_SLOT,
                   TURNOVER, YARDS_TO_GOAL_AT_SNAP, _teams, fumble_check, kick_fumble_check)
from .rng import to_int16 as i16

ld = sf.ld32
KICK = 7                       # index of the kick rating in get_player_ratings' result


def _kicker_rating(mem):
    team = TEAM1 if mem.sw(TEAM_WITH_BALL_SLOT) == 1 else TEAM2
    return get_player_ratings(mem, team, 0xA)[KICK]


def _clamp(v, lo, hi):
    if v > hi:
        v = hi
    if v < lo:
        v = lo
    return v


def _return_penalty(mem, r):
    """Penalties on the kicking team during a punt return (spot: the kick's length)."""
    if r < 0x252E:
        mem.set_w(PENALTY_CODE, 0)
        return
    if r < 0x2642:
        code = 0x33
    elif r < 0x2687:
        code = 0x34
    elif r < 0x26CC:
        code = 0x4B
    else:
        code = 0x4C
    mem.set_w(PENALTY_CODE, code)
    mem.set_w(PENALTY_SPOT_YARDS, mem.sw(KICK_DISTANCE))


def _blocking(mem, ret_team, kick_team, divisor, lo, lo_v, hi, hi_v):
    """(returning team's block ratings in slots 11-20 - kicking team's run ratings in
    slots 0-9) / divisor, clamped (float)."""
    block = 0
    for s in range(11, 0x15):
        block = i16(get_player_ratings(mem, ret_team, s)[5] + block)
    run = 0
    for s in range(0xA):
        run = i16(get_player_ratings(mem, kick_team, s)[3] + run)
    K = lambda a: const(mem, a)
    v = flt(sf.div(sf.i2d(i16(block - run)), K(divisor)))
    if sf.lt(K(lo), ld(v)):
        v = flt(K(lo_v))
    if sf.gt(K(hi), ld(v)):
        v = flt(K(hi_v))
    return v


def punt(mem, rng):
    """1C22:0003: 99.3% a kick of curve 5 + (kick - 89) / 3; else blocked (pass_result 6,
    curve 7), turnover with rand10000() from 5001."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w = mem.set_w
    w(PLAY_KIND, 7)
    kick = _kicker_rating(mem)
    if rng.rand10000() < 0x26CB:                         # RNG 1C22:006A
        w(PASS_RESULT, 0)
        c = curve(mem, rng, 5)
        adj = flt(sf.div(sf.i2d(i16(kick - 0x59)), const(mem, 0x490F)))
        y = i16(sf.d2l(sf.add(ld(adj), sf.l2d(c))))
    else:
        w(PASS_RESULT, 6)
        y = curve(mem, rng, 7)
        w(TURNOVER, 0 if rng.rand10000() < 0x1389 else 1)  # RNG 1C22:00F1
    w(BALL_CARRIER, 0xA)
    w(TACKLER, -1)
    return y


def punt_return(mem, rng):
    """1C22:011F: return (play_kind 8), fair catch (9), downed / bounce (10) or out of
    bounds (11). A kick shorter than 30 yards is 11; one that comes down within 6 yards
    of the goal line bounces."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w, sw = mem.set_w, mem.sw
    K = lambda a: const(mem, a)
    w(PASS_RESULT, 0)
    off, dfn = _teams(mem)
    receive = get_player_ratings(mem, off, 0x15)[4]
    w(BALL_CARRIER, 0x15)
    w(TACKLER, rng.random_n(10))                         # RNG 1C22:01BB
    _return_penalty(mem, rng.rand10000())                # RNG 1C22:01C7
    dist = sw(KICK_DISTANCE)
    if dist < 0x1E:
        w(PLAY_KIND, 0xB)
        return 0
    left = i16(sw(KICK_YARDS_TO_GOAL) - dist)          # where the ball came down
    if left <= 6:
        w(PLAY_KIND, 0xA)
        return punt_bounce(mem, rng)
    r = rng.rand10000()                                  # RNG 1C22:025A
    if r < 0x1B2D:
        w(PLAY_KIND, 8)
        c = curve(mem, rng, 6)
        skill = flt(sf.mul(sf.i2d(i16(_clamp(receive, 0x44, 0x5A) - 0x54)), K(0x491F)))
        block = _blocking(mem, off, dfn, 0x4927, 0x492F, 0x4937, 0x493F, 0x4947)
        t = round_d(mem, ld(skill))
        y = i16(sf.d2l(sf.add(ld(block), sf.l2d(i16(t + c)))))
        if c > 0 and y < 0:
            y = 0
        if y < -0xB:
            y = -0xB
        if y < 0 and left < 0xC:
            w(PLAY_KIND, 9)
            y = 0
        else:
            if rng.rand10000() < 0x5DD:                  # RNG 1C22:043C
                w(OUT_OF_BOUNDS, 1)
            if sw(PENALTY_CODE) == 0:
                spot = rng.random_n(6) + 3               # RNG 1C22:0461
                if y > 0:
                    spot = min(spot, cdiv(y, 2))
                r2 = rng.rand10000()                     # RNG 1C22:0499
                if r2 < 0x21FE:
                    w(PENALTY_CODE, 0)
                elif r2 < 0x26DF:
                    w(PENALTY_CODE, 0x49 if r2 < 0x253F else 0x47 if r2 < 0x2677 else 0x4A)
                    w(PENALTY_SPOT_YARDS, spot)
                else:
                    y = 0
                    w(PASS_RESULT, 5)
                    w(PENALTY_CODE, 56)
                    w(PENALTY_SPOT_YARDS, 0)
        if sw(PENALTY_CODE) != 0x38:
            kick_fumble_check(mem, rng)
        return y
    if r < 0x2045:
        w(PLAY_KIND, 9)
        if sw(PENALTY_CODE) != 0:
            fumble_check(mem, rng, 0x2559, 0x26B8)
        elif rng.rand10000() < 0x26DF:                   # RNG 1C22:0537
            w(PENALTY_CODE, 0)
            fumble_check(mem, rng, 0x2559, 0x26B8)
        else:
            w(PASS_RESULT, 5)
            w(PENALTY_CODE, 56)
            w(PENALTY_SPOT_YARDS, 0)
        return 0
    if r < 0x23F3:
        w(PLAY_KIND, 0xA)
        return punt_bounce(mem, rng)
    w(PLAY_KIND, 0xB)
    return 0


def punt_bounce(mem, rng):
    """1C22:05CA: the roll of a punt nobody fields: -3..3, -4..6 or -7..13 yards."""
    land = i16(mem.sw(KICK_DISTANCE) + 0xD)
    if land < 0x28:
        return rng.random_n(7) + 1 - 4
    if land < 0x33:
        return rng.random_n(0xB) + 1 - 5                 # RNG 1C22:0610
    return rng.random_n(0x15) + 1 - 8                    # RNG 1C22:0628


def coffin_punt(mem, rng):
    """1C22:063C: a punt aimed at the corner: the yards from the goal line it stops at
    are drawn from curves 13 / 14 by field position."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w = mem.set_w
    w(PLAY_KIND, 0x10)
    w(BALL_CARRIER, 10)
    w(TACKLER, -1)
    g = mem.sw(KICK_YARDS_TO_GOAL)
    if g < 0x1B:
        n = -(rng.random_n(5) + 1)
    elif g < 0x2A:
        n = curve(mem, rng, 0xD)
        if n > 1:
            n = i16(sf.d2l(sf.mul(sf.i2d(n), const(mem, 0x494F))))
    elif g < 0x33:
        n = curve(mem, rng, 0xD)
    else:
        n = curve(mem, rng, 0xE)
    return i16(g - n)


def coffin_return(mem, rng):
    """1C22:070D."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w, sw = mem.set_w, mem.sw
    w(BALL_CARRIER, 21)
    w(TACKLER, rng.random_n(10))                         # RNG 1C22:0726
    _return_penalty(mem, rng.rand10000())                # RNG 1C22:0732
    y = 0
    if i16(sw(KICK_YARDS_TO_GOAL) - sw(KICK_DISTANCE)) <= 0xA:
        w(PLAY_KIND, 0xA)
        return y
    r = rng.rand10000()                                  # RNG 1C22:07BA
    if r < 0xD06:
        w(PLAY_KIND, 8)
        y = curve(mem, rng, 15)
        if sw(PENALTY_CODE) == 0:
            spot = rng.random_n(5)                       # RNG 1C22:07ED
            r2 = rng.rand10000()                         # RNG 1C22:07F8
            if r2 < 0x26AD:
                w(PENALTY_CODE, 0)
            else:
                w(PENALTY_CODE, 0x49 if r2 < 0x26EE else 0x47 if r2 < 0x2707 else 0x4A)
                w(PENALTY_SPOT_YARDS, spot)
        fumble_check(mem, rng, 0x208E, 0x237C)
    elif r < 0x1A0B:
        w(PLAY_KIND, 9)
        fumble_check(mem, rng, 0x208E, 0x237C)
    elif r < 0x22B4:
        w(PLAY_KIND, 0xA)
    else:
        w(PLAY_KIND, 0xB)
    return y


def field_goal(mem, rng):
    """1C22:089F: good (play_kind 12) or missed (13; pass_result 7 wide left, 8 wide right,
    9 short, 10 blocked - blocks only from under 41 yards). The chance is curve 8 by
    distance + (kick - 89) x 150, at most 98%; none from 66 yards."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w = mem.set_w
    K = lambda a: const(mem, a)
    dist = i16(mem.sw(YARDS_TO_GOAL_AT_SNAP) + 0x11)
    kick = _kicker_rating(mem)
    if dist < 0x28:
        miss1, miss2 = 0x1389, 0x2711
    elif dist < 0x33:
        miss1, miss2 = 0x1195, 0x2329
    elif dist < 0x3A:
        miss1, miss2 = 0xFA1, 0x1F41
    elif dist < 0x42:
        miss1, miss2 = 0xBB9, 0x1771
    else:
        miss1, miss2 = 0, 0
    if dist < 0x42:
        c = curve(mem, rng, 8)
        good = min(i16(i16((kick - 0x59) * 0x96) + c), 0x2648)
    else:
        good = 0
    if rng.rand10000() < good:                           # RNG 1C22:0995
        w(PLAY_KIND, 0xC)
        w(PASS_RESULT, 0)
    else:
        w(PLAY_KIND, 0xD)
        r = rng.rand10000()                              # RNG 1C22:09B9
        blocked = i16(sf.d2l(sf.add(K(0x496F), sf.mul(sf.div(K(0x4957), sf.sub(sf.l2d(good), K(0x495F))),
                                                        K(0x4967)))))
        if dist < 0x29 and r < blocked:
            w(PASS_RESULT, 0xA)
        elif r < miss1:
            w(PASS_RESULT, 7)
        elif r < miss2:
            w(PASS_RESULT, 8)
        else:
            w(PASS_RESULT, 9)
    w(BALL_CARRIER, 0xA)
    w(TACKLER, -1)
    return 0


def kickoff(mem, rng):
    """1C22:0A67: curve 9 + round((kick - 89) x factor)."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w = mem.set_w
    w(PLAY_KIND, 0xE)
    kick = _kicker_rating(mem)
    c = curve(mem, rng, 9)
    t = round_d(mem, sf.mul(sf.i2d(i16(kick - 0x59)), const(mem, 0x4977)))
    w(BALL_CARRIER, 0xA)
    w(TACKLER, -1)
    return i16(t + c)


def kickoff_return(mem, rng):
    """1C22:0AFD."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w, sw = mem.set_w, mem.sw
    K = lambda a: const(mem, a)
    w(PLAY_KIND, 8)
    off, dfn = _teams(mem)
    w(BALL_CARRIER, 0x15)
    w(TACKLER, rng.random_n(10))                         # RNG 1C22:0B53
    if rng.rand10000() < 0x2648:                         # RNG 1C22:0B5F
        w(PENALTY_CODE, 0)
    else:
        w(PENALTY_CODE, 0x3C)
        w(PENALTY_SPOT_YARDS, sw(KICK_DISTANCE))
    left = i16(sw(KICK_YARDS_TO_GOAL) - sw(KICK_DISTANCE))     # L6: where the kick came down
    if left < 2:
        c = curve(mem, rng, 0xA)
    elif left < 9:
        c = curve(mem, rng, 0xB)
    else:
        c = curve(mem, rng, 0xC)
    r = get_player_ratings(mem, off, 0x15)
    speed, receive = r[2], r[4]
    skill = round_d(mem, sf.mul(sf.i2d(i16(_clamp(receive, 0x44, 0x5A) - 0x54)), K(0x497F)))
    d = sf.i2d(i16(c - 0x14))
    if sf.lt(sf.l2d(0), sf.div(d, K(0x4987))):
        s0 = sf.div(d, K(0x498F))
    else:
        s0 = sf.mul(sf.div(d, K(0x4997)), sf.l2d(-1))
    f = flt(s0)
    burst = flt(sf.mul(ld(f), sf.i2d(i16(0x2E - speed))))
    if sf.gt(sf.l2d(-5), ld(burst)):
        burst = flt(sf.l2d(-5))
    block = _blocking(mem, off, dfn, 0x499F, 0x49A7, 0x49AF, 0x49B7, 0x49BF)
    y = i16(sf.d2l(sf.add(ld(block), sf.add(ld(burst), sf.l2d(i16(skill + c))))))
    if y < -5:
        y = -5
    if y > 0x14 and rng.rand10000() < 0x1B59:            # RNG 1C22:0E5C
        w(OUT_OF_BOUNDS, 1)
    if sw(PENALTY_CODE) == 0:
        spot = rng.random_n(0xB) + 0xE                   # RNG 1C22:0E81
        if y > 0:
            spot = min(spot, cdiv(y, 2))
        r2 = rng.rand10000()                             # RNG 1C22:0EB9
        if left < 9:
            if r2 < 0x214D:
                w(PENALTY_CODE, 0)
            elif r2 < 0x2670:
                w(PENALTY_CODE, 0x49 if r2 < 0x2462 else 0x47 if r2 < 0x25C0 else 0x4A if r2 < 0x2618 else 0x48)
                w(PENALTY_SPOT_YARDS, spot)
        if r2 >= 0x2670:
            w(PENALTY_CODE, 0x35 if r2 < 0x26A6 else 0x36 if r2 < 0x26DC else 0x37)
            w(PENALTY_SPOT_YARDS, y)
    kick_fumble_check(mem, rng)
    return y


def onside_kick(mem, rng):
    """1C22:0F7B: the distance from curve 16."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    mem.set_w(PLAY_KIND, 0x11)
    mem.set_w(BALL_CARRIER, 10)
    mem.set_w(TACKLER, -1)
    return curve(mem, rng, 0x10)


def onside_recovery(mem, rng):
    """1C22:0FA8: a kick under 10 yards is penalty 57 (kick too short); turnover 0 when
    rand10000() is below 8001 (9001 for a kick of 16 yards or more), else 1."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w, sw = mem.set_w, mem.sw
    w(PLAY_KIND, 8)
    dist = sw(KICK_DISTANCE)
    if dist < 0xA:
        w(PASS_RESULT, 0xB)
        w(PENALTY_CODE, 57)
        w(PENALTY_SPOT_YARDS, dist)
    keep = 0x1F41 if dist < 0x10 else 0x2329
    if rng.rand10000() < keep:                           # RNG 1C22:0FF1
        w(TURNOVER, 0)
        w(BALL_CARRIER, rng.random_n(10) + 0xB)          # RNG 1C22:1007
        w(TACKLER, rng.random_n(0xA))                    # RNG 1C22:101A
    else:
        w(TURNOVER, 1)
        w(BALL_CARRIER, rng.random_n(10))                # RNG 1C22:1032
        w(TACKLER, rng.random_n(0xA) + 0xB)              # RNG 1C22:1042
    return 0


def squib_kick(mem, rng):
    """1C22:1053: the distance from curve 17."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    mem.set_w(PLAY_KIND, 0x13)
    mem.set_w(BALL_CARRIER, 10)
    mem.set_w(TACKLER, -1)
    return curve(mem, rng, 0x11)


def squib_return(mem, rng):
    """1C22:1080: (distance - 38) x factor for kicks past 40 yards, else 0."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w = mem.set_w
    w(BALL_CARRIER, 0x15)
    w(TACKLER, rng.random_n(10))                         # RNG 1C22:1095
    w(PLAY_KIND, 8)
    dist = mem.sw(KICK_DISTANCE)
    if dist > 0x28:
        return i16(sf.d2l(sf.mul(sf.i2d(i16(dist - 0x26)), const(mem, 0x49C7))))
    return 0


def free_kick(mem, rng):
    """1C22:10E0: curve 5; short results become 80 - result."""
    _overlays.enter(mem, 7)                  # the thunk to ov7
    w = mem.set_w
    w(PLAY_KIND, 0x16)
    w(BALL_CARRIER, 10)
    w(TACKLER, -1)
    c = curve(mem, rng, 5)
    if c < 0x26:
        return i16(0x50 - c)
    return i16(c + 5)
