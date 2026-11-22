"""Play resolution: what happens on the snap (root segment 046C).

resolve_play(kind) runs one play of the given kind and leaves its result in the data
segment for the caller (do_snap, ported later): the yards gained (returned), the result
category, who carried and who tackled, penalties, fumbles, injuries, the time the play
took. The kicking game lives in an overlay and is in nflchallenge.kicks.

    resolve_play            046C:0008   dispatch on the kind, common bookkeeping
    penalty_check_scrimmage 046C:04F4   pre-snap / scrimmage penalty (table DS:3D2C)
    penalty_check_kickoff   046C:0551   kickoff penalty (DS:3D4C)
    snap_mishap             046C:05AE   fumbled snap or handoff
    injury_check            046C:062B
    injured_player          046C:068F
    run_play                046C:06F2   blocking by zone -> yards
    run_tackler             046C:1767
    run_out_of_bounds       046C:18A7
    pass_play               046C:19BC   protection, routes and coverage -> rush time
    pass_protect_shift      046C:41FD
    pass_protect_back       046C:4528
    pass_attempt            046C:470C
    dump_off                046C:4E70
    qb_pressure             046C:4FB7
    throw_on_run            046C:5072
    qb_scramble             046C:521F
    sack                    046C:52E6
    pass_type1              046C:5332   short-yardage pass plays
    pass_type2              046C:550E   screens
    pass_target             046C:577B   which receiver the ball goes to
    pass_tackler            046C:5A30
    int_return              046C:5D3E
    fumble_return           046C:5ED5
    kick_fumble_check       046C:5F47
    fumble_check            046C:5F67

The engine works on the data segment (nflchallenge.memory) like the original: every
global it reads or writes is a DS address below. Local variables are Python variables;
the local arrays of run_play and pass_play are kept in a Frame laid out like the
original's stack frame, so an index outside an array is caught (the original would
reach the next variable). Float variables hold their 32-bit patterns (see arith).

Numbers follow the original's 16-bit int arithmetic (to_int16 where a result can wrap).
"""
from . import softfloat as sf
from .arith import cdiv, const, flt, round_d
from .curves import curve, get_player_ratings
from .field import yards_to_gain, yards_to_goal
from .lineup import DEF_PLAY_INDEX, set_lineup
from .loaders import PLAY_101, PLAY_106, TEAM1, TEAM2
from .rng import to_int16 as i16
from . import situation

ld = sf.ld32

# ---- game state the engine reads
OFFENSE = 0x57EC
DOWN = 0x672F
OFF_PLAY = 0x8431             # the offense's play record (52 bytes): +0 kind, +1..6 pairs,
DEF_PLAY = 0x8465             # +7 type, +8 eleven 4-byte entries {zone, zone2, route, role}

# ---- play state (written by resolve_play and its helpers)
PENALTY_SPOT_YARDS = 0x3D08
YARDS_TO_GOAL_AT_SNAP = 0x3D0A
KICK_DISTANCE = 0x3D0C        # length of the kick (set from the kick's result)
KICK_YARDS_TO_GOAL = 0x3D0E   # yards to the goal when the ball was kicked
BALL_CARRIER = 0x3D10         # slot 0-10 offense, 11-21 defense, -1 none
TACKLER = 0x3D12
RECOVERED_BY = 0x3D14
OUT_OF_BOUNDS = 0x3D16
INJURY = 0x3D18
INJURED_SLOT = 0x3D1A
INJURY_TYPE = 0x3D1C
INJURY_LENGTH = 0x3D1E
PENALTY_FLAG = 0x3D20         # 1 when the play drew a penalty
PASS_DEPTH = 0x3D22
PLAY_TENTHS = 0x3D24
PASS_RUSH_TIME = 0x3D26
CATCH_DEPTH = 0x3D28
YARDS_AFTER_CATCH = 0x3D2A
PLAY_KIND = 0x5CBC
PASS_RESULT = 0x5CBE
SNAP_FUMBLE = 0x5CC0
PENALTY_CODE = 0x5CC2
TURNOVER = 0x5CC4
TEAM_WITH_BALL_SLOT = 0x5CC6
HURRY_UP = 0x5CC8
QB_SPEED, QB_RUN, QB_PASS = 0x5CCA, 0x5CCC, 0x5CCE
RUN_HOLE = 0x5CD0             # the offense's play record +0 (run plays)
OFF_KIND = 0x5CD2             # the same for pass plays
DEF_KIND = 0x5CD4
OFF_TYPE = 0x5CD6             # off_play +7
DEF_TYPE = 0x5CD8             # def_play +7
DEEP_ROUTE = 0x5CDA           # a receiver runs a route 20+ deep
LATE_IN_HALF = 0x5CDC         # end_of_half() at the snap
RECEIVERS = 0x5CDE            # 11 x 17 bytes, see pass_play
DEF_POS = 0x5D99              # 11 x {engaged, level, lateral}
BLOCKER_ZONE = 0x5DDB         # word per offensive slot: the zone it blocks (-1 none)
LINEMAN_AT = 0x5DF1           # word per zone 0-8: the lineman in it (-1)
BACK_AT = 0x5E03              # word per zone: the back / tight end that can block it
ZONE_BLOCKERS = 0x5E15        # word per zone: blockers assigned
ZONE_RUSHERS = 0x5E27         # word per zone: rushers in it

# far pointers to rand10000 (0A77:0008) that dump_off and pass_target read where they
# meant to call it: the offset word, 8, is the value they use
RAND10000_PTR_A, RAND10000_PTR_B = 0x40F6, 0x410A

# ---- tables
PEN_SCRIMMAGE = 0x3D2C        # {threshold, code} x 8
PEN_KICKOFF = 0x3D4C          # {threshold, code} x 3
PEN_RUN = 0x3D58              # {threshold, code, spot mode} x 11
ZONE_INSIDE_15 = 0x3D9A       # word per route zone 0-21: the zone used inside the 15
ZONE_LEVEL = 0x3DC6           # word per route zone: level 0-4
ZONE_LATERAL = 0x3DF2         # word per route zone: lateral position (0 / 100 sidelines)
PEN_PASS = 0x3E1E             # {threshold, code, spot mode} x 18
PEN_PASS_HURRY = 0x3E8A       # thresholds x 18 for the hurry-up offense

# results of resolve_play, for the caller (do_snap copies them to DS:3CAE-3CB6)
R_PLAY_KIND, R_PASS_RESULT, R_SNAP_FUMBLE, R_PENALTY, R_TURNOVER = 0x3CB0, 0x3CAE, 0x3CB4, 0x3CB2, 0x3CB6


class Frame:
    """The local arrays of one call, addressed by their offset from the frame pointer
    (negative, as in the original: bp - 0x11A ...). Reading a byte never written, or a
    byte outside the declared arrays, raises: the original would read stale stack."""

    def __init__(self, *arrays):
        self.arrays = arrays                                   # (offset, size) pairs
        lo = min(o for o, _ in arrays)
        self.lo = lo
        self.b = bytearray(-lo)
        self.set = bytearray(-lo)

    def _i(self, off, n):
        for o, size in self.arrays:
            if o <= off and off + n <= o + size:
                return off - self.lo
        raise IndexError('frame offset -%X outside the local arrays' % -off)

    def ub(self, off):
        i = self._i(off, 1)
        if not self.set[i]:
            raise ValueError('frame byte -%X read before written' % -off)
        return self.b[i]

    def sb(self, off):
        v = self.ub(off)
        return v - 0x100 if v & 0x80 else v

    def sw(self, off):
        v = self.ub(off) | self.ub(off + 1) << 8
        return v - 0x10000 if v & 0x8000 else v

    def ul(self, off):
        return (self.sw(off) & 0xFFFF) | (self.sw(off + 2) & 0xFFFF) << 16

    def set_b(self, off, v):
        i = self._i(off, 1)
        self.b[i] = v & 0xFF
        self.set[i] = 1

    def set_w(self, off, v):
        self.set_b(off, v)
        self.set_b(off + 1, v >> 8)

    def set_l(self, off, v):
        self.set_w(off, v)
        self.set_w(off + 2, v >> 16)


def _abs16(v):
    return i16(v if v > 0 else -v)


def _ratings(mem, team, slot, f=None, at=None):
    """get_player_ratings as the plays use it: weight-150, years, speed, run, receive,
    block, pass, kick. With a frame, the eight words are also stored at bp+at, where the
    original keeps them (the blocking table that follows can run into them)."""
    r = get_player_ratings(mem, team, slot)
    if f is not None:
        for k, v in enumerate(r):
            f.set_w(at + 2 * k, v)
    return r


def _teams(mem):
    """(offense, defense) team records: team 1 is the offense when team_with_ball_slot is 1."""
    if mem.sw(TEAM_WITH_BALL_SLOT) != 1:
        return TEAM2, TEAM1
    return TEAM1, TEAM2


# ================================================================== resolve_play

def resolve_play(mem, rng, kind, outs=(R_PLAY_KIND, R_PASS_RESULT, R_SNAP_FUMBLE, R_PENALTY, R_TURNOVER)):
    """046C:0008. Kinds: 1 run, 2 pass, 3 punt, 4 punt return, 5 field goal, 6 kickoff,
    7 kickoff return, 8 coffin-corner punt, 9 its return, 10 onside kick, 11 its recovery,
    12 squib kick, 13 its return, 14 interception return, 15 fumble return, 20 free kick.
    Writes play_kind, pass_result, snap_fumble, penalty_code and turnover to the five DS
    addresses in outs and returns the yards (at most 110)."""
    from . import kicks
    w = mem.set_w
    w(TEAM_WITH_BALL_SLOT, mem.sw(OFFENSE))
    w(HURRY_UP, situation.hurry_up(mem))
    w(YARDS_TO_GOAL_AT_SNAP, yards_to_goal(mem))
    w(LATE_IN_HALF, situation.end_of_half(mem))
    for a, v in ((DEEP_ROUTE, 0), (PENALTY_FLAG, 0), (PENALTY_SPOT_YARDS, 0), (PLAY_TENTHS, 5),
                 (PASS_RUSH_TIME, 0), (CATCH_DEPTH, 0), (YARDS_AFTER_CATCH, 0), (OUT_OF_BOUNDS, 0),
                 (INJURY, 0), (INJURED_SLOT, -1), (INJURY_TYPE, 0), (INJURY_LENGTH, 0),
                 (PLAY_KIND, 0), (PASS_RESULT, 0), (SNAP_FUMBLE, 0), (PENALTY_CODE, 0), (TURNOVER, 0)):
        w(a, v)
    y = 0
    ytg = mem.sw(YARDS_TO_GOAL_AT_SNAP)
    if kind == 1:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        penalty_check_scrimmage(mem, rng)
        if mem.sw(PENALTY_CODE) == 0:
            y = snap_mishap(mem, rng)
            if mem.sw(SNAP_FUMBLE) > 0:
                w(PLAY_KIND, 2)
            else:
                y = run_play(mem, rng)
                injury_check(mem, rng, kind)
            w(YARDS_AFTER_CATCH, y)
            w(PLAY_TENTHS, _abs16(y) + 0x2D)
    elif kind == 2:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        penalty_check_scrimmage(mem, rng)
        if mem.sw(PENALTY_CODE) == 0:
            y = snap_mishap(mem, rng)
            if mem.sw(SNAP_FUMBLE) == 3:
                w(PLAY_KIND, 4)
            else:
                w(SNAP_FUMBLE, 0)
                y = pass_play(mem, rng)
                w(PASS_DEPTH, y)
                injury_check(mem, rng, kind)
            w(PLAY_TENTHS, mem.sw(PASS_RUSH_TIME) + 0xF + _abs16(mem.sw(CATCH_DEPTH))
              + _abs16(mem.sw(YARDS_AFTER_CATCH)))
    elif kind == 3:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        w(KICK_YARDS_TO_GOAL, ytg)
        y = kicks.punt(mem, rng)
        w(KICK_DISTANCE, y)
        w(PLAY_TENTHS, 0x3C)
    elif kind == 4:
        y = kicks.punt_return(mem, rng)
        injury_check(mem, rng, kind)
        w(YARDS_AFTER_CATCH, y)
        w(PLAY_TENTHS, _abs16(y) + 0x19)
    elif kind == 5:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        y = kicks.field_goal(mem, rng)
        w(PLAY_TENTHS, 0x1E)
    elif kind == 6:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        w(KICK_YARDS_TO_GOAL, ytg)
        w(KICK_DISTANCE, 0)
        penalty_check_kickoff(mem, rng)
        if mem.sw(PENALTY_CODE) == 0:
            y = kicks.kickoff(mem, rng)
            w(KICK_DISTANCE, y)
            w(PLAY_TENTHS, 0x32)
    elif kind == 7:
        y = kicks.kickoff_return(mem, rng)
        injury_check(mem, rng, kind)
        w(YARDS_AFTER_CATCH, y)
        w(PLAY_TENTHS, _abs16(y) + 0x14)
    elif kind == 8:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        w(KICK_YARDS_TO_GOAL, ytg)
        y = kicks.coffin_punt(mem, rng)
        w(KICK_DISTANCE, y)
        w(PLAY_TENTHS, 0x28)
    elif kind == 9:
        y = kicks.coffin_return(mem, rng)
        w(YARDS_AFTER_CATCH, y)
        w(PLAY_TENTHS, _abs16(y) + 0x14)
    elif kind == 10:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        w(KICK_DISTANCE, 0)
        penalty_check_kickoff(mem, rng)
        if mem.sw(PENALTY_CODE) == 0:
            y = kicks.onside_kick(mem, rng)
            w(KICK_DISTANCE, y)
            w(PLAY_TENTHS, 0x1E)
    elif kind == 11:
        y = kicks.onside_recovery(mem, rng)
        w(PLAY_TENTHS, 0xF)
    elif kind == 12:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        w(KICK_DISTANCE, 0)
        penalty_check_kickoff(mem, rng)
        if mem.sw(PENALTY_CODE) == 0:
            y = kicks.squib_kick(mem, rng)
            w(KICK_DISTANCE, y)
            w(PLAY_TENTHS, 0x28)
    elif kind == 13:
        y = kicks.squib_return(mem, rng)
        w(YARDS_AFTER_CATCH, y)
        w(PLAY_TENTHS, _abs16(y) + 0x19)
    elif kind == 14:
        y = int_return(mem, rng)
        w(YARDS_AFTER_CATCH, y)
        w(PLAY_TENTHS, _abs16(y) + 0xF)
    elif kind == 15:
        y = fumble_return(mem, rng)
        w(YARDS_AFTER_CATCH, y)
        w(PLAY_TENTHS, _abs16(y) + 0x14)
    elif kind == 20:
        w(RECOVERED_BY, -1)
        set_lineup(mem, kind)
        w(KICK_YARDS_TO_GOAL, ytg)
        y = kicks.free_kick(mem, rng)
        w(KICK_DISTANCE, y)
        w(PLAY_TENTHS, 0x32)

    if mem.sw(LATE_IN_HALF) != 0:
        w(PENALTY_CODE, 0)
        w(PENALTY_SPOT_YARDS, 0)
    if mem.sw(PENALTY_CODE) > 0:
        w(PENALTY_FLAG, 1)
    spot = i16(0x64 - mem.sw(YARDS_TO_GOAL_AT_SNAP) + y)
    if spot > 0x64 or spot < 0:
        w(OUT_OF_BOUNDS, 0)
    if mem.sw(SNAP_FUMBLE) > 0:
        w(OUT_OF_BOUNDS, 0)
    for a, src in zip(outs, (PLAY_KIND, PASS_RESULT, SNAP_FUMBLE, PENALTY_CODE, TURNOVER)):
        w(a, mem.sw(src))
    return 0x6E if y > 0x6E else y


# ================================================================== small checks

def _table_check(mem, rng, table, n):
    r = rng.rand10000()                                  # RNG caller
    for i in range(n):
        if mem.sw(table + i * 4) > r:
            mem.set_w(PENALTY_CODE, mem.sw(table + i * 4 + 2))
            break


def penalty_check_scrimmage(mem, rng):
    """046C:04F4: the first of the 8 entries whose threshold is above rand10000()."""
    _table_check(mem, rng, PEN_SCRIMMAGE, 8)             # RNG 046C:04FF


def penalty_check_kickoff(mem, rng):
    """046C:0551: the same with the 3 kickoff entries."""
    _table_check(mem, rng, PEN_KICKOFF, 3)               # RNG 046C:055C


def snap_mishap(mem, rng):
    """046C:05AE: 0.52% handoff fumble (loss 2-5), 0.27% fumbled snap (loss 1-2)."""
    r = rng.rand10000()                                  # RNG 046C:05B9
    if r < 0x26C2:
        mem.set_w(SNAP_FUMBLE, 0)
        return 0
    mem.set_w(TACKLER, 0xE)
    mem.set_w(RECOVERED_BY, 10)
    if r < 0x26F6:
        mem.set_w(SNAP_FUMBLE, 2)
        y = -(rng.random_n(4) + 2)                       # RNG 046C:05F1
        mem.set_w(BALL_CARRIER, 0xA)
    else:
        mem.set_w(SNAP_FUMBLE, 3)
        y = -(rng.random_n(2) + 1)                       # RNG 046C:0614
        mem.set_w(BALL_CARRIER, 2)
    return y


def injury_check(mem, rng, kind):
    """046C:062B: 6% of plays: 4.75% short (1-16), 1.25% long (76)."""
    r = rng.rand10000()                                  # RNG 046C:0636
    if r < 0x24B9:
        mem.set_w(INJURY, 0)
        return
    mem.set_w(INJURY, 1)
    mem.set_w(INJURED_SLOT, injured_player(mem, rng, kind))
    if r < 0x2694:
        mem.set_w(INJURY_TYPE, 1)
        mem.set_w(INJURY_LENGTH, rng.random_n(16) + 1)   # RNG 046C:0674
    else:
        mem.set_w(INJURY_TYPE, 2)
        mem.set_w(INJURY_LENGTH, 76)


def injured_player(mem, rng, kind):
    """046C:068F: a slot from curve 0; on runs, passes, punt and kickoff returns the ball
    carrier (22%) or the tackler (18%) instead."""
    r = rng.rand10000()                                  # RNG 046C:069A
    slot = curve(mem, rng, 0)
    if kind in (1, 2, 4, 7):
        if r < 0x899:
            slot = mem.sw(BALL_CARRIER)
        elif r < 0xFA1:
            slot = mem.sw(TACKLER)
    return slot


def fumble_check(mem, rng, fumble_at, lost_at):
    """046C:5F67: rand10000() >= fumble_at fumbles; below lost_at the offense keeps it."""
    r = rng.rand10000()                                  # RNG 046C:5F72
    if r < fumble_at:
        mem.set_w(SNAP_FUMBLE, 0)
        return
    mem.set_w(SNAP_FUMBLE, 1)
    mem.set_w(OUT_OF_BOUNDS, 0)
    if r < lost_at:
        mem.set_w(TURNOVER, 0)
        mem.set_w(RECOVERED_BY, mem.sw(BALL_CARRIER))
    else:
        mem.set_w(TURNOVER, 1)
        mem.set_w(RECOVERED_BY, mem.sw(TACKLER))


def kick_fumble_check(mem, rng):
    """046C:5F47: fumble_check(9741, 9858), used by the kick returns."""
    fumble_check(mem, rng, 0x260D, 0x2682)


# ================================================================== runs

# run_play frame: per zone 0-8 {count, block, weight} for the offense (L11A) and the
# defense (LE4); per zone the distance to the hole (LA6), the closest offensive (L94) and
# defensive (L82) entry; per zone the blocking margin (L44, float)
_O, _D, _DIST, _OBEST, _DBEST, _MARGIN = -0x11A, -0xE4, -0xA6, -0x94, -0x82, -0x44
_RRATE = -0x12A                 # get_player_ratings' output (L12A)


def run_play(mem, rng):
    """046C:06F2."""
    w, sw, sb = mem.set_w, mem.sw, mem.sb
    K = lambda a: const(mem, a)
    w(PLAY_KIND, 1)
    w(BALL_CARRIER, -1)
    w(TACKLER, -1)
    w(RUN_HOLE, sb(OFF_PLAY))
    w(OFF_TYPE, sb(OFF_PLAY + 7))
    w(DEF_TYPE, sb(DEF_PLAY + 7))
    off, dfn = _teams(mem)
    f = Frame((_RRATE, 16), (_O, 54), (_D, 54), (_DIST, 18), (_OBEST, 18), (_DBEST, 18), (_MARGIN, 36))
    for i in range(9):
        f.set_w(_DIST + 2 * i, _abs16(i - sw(RUN_HOLE)))
        f.set_w(_OBEST + 2 * i, 9)
        f.set_w(_DBEST + 2 * i, 9)
        for k in (0, 2, 4):
            f.set_w(_O + 6 * i + k, 0)
            f.set_w(_D + 6 * i + k, 0)
        f.set_l(_MARGIN + 4 * i, flt(K(0x3EAE)))
    for i in range(0xB):
        w(DEF_POS + 6 * i + 2, 0)
        w(DEF_POS + 6 * i + 4, 9)
    key1 = key2 = -1                                   # L70 / L6E: zones of the play's key blocks
    if sb(DEF_PLAY + 2) > -1:
        key1 = sb(DEF_PLAY + 1)
    if sb(DEF_PLAY + 4) > -1:
        key2 = sb(DEF_PLAY + 3)

    p = DEF_PLAY + 8
    for i in range(0xB):
        r = _ratings(mem, dfn, i + 0xB, f, _RRATE)
        role = sb(p + 3)
        if role in (3, 4):
            z, z2 = sb(p), sb(p + 1)
            w(DEF_POS + 6 * i + 4, f.sw(_DIST + 2 * z))
            f.set_w(_DBEST + 2 * z, min(f.sw(_DBEST + 2 * z), f.sw(_DIST + 2 * z2)))
            f.set_w(_D + 6 * z, f.sw(_D + 6 * z) + 1)
            f.set_w(_D + 6 * z + 4, f.sw(_D + 6 * z + 4) + r[0])
            if role == 3:
                w(DEF_POS + 6 * i + 2, 0)
                f.set_w(_D + 6 * z + 2, f.sw(_D + 6 * z + 2) + r[5])
            else:
                w(DEF_POS + 6 * i + 2, 1)
                f.set_w(_D + 6 * z + 2, f.sw(_D + 6 * z + 2) + r[3])
        elif role == 2:
            z2 = sb(p + 1)
            w(DEF_POS + 6 * i + 4, f.sw(_DIST + 2 * z2))
            w(DEF_POS + 6 * i + 2, 2)
        p += 4

    speed = run = None                                 # the ball carrier's (L6C / L6A)
    p = OFF_PLAY + 8
    for i in range(0xB):
        r = _ratings(mem, off, i, f, _RRATE)
        role = sb(p + 3)
        if role == 1:
            z, z2 = sb(p), sb(p + 1)
            f.set_w(_OBEST + 2 * z, min(f.sw(_OBEST + 2 * z), f.sw(_DIST + 2 * z2)))
            f.set_w(_O + 6 * z, f.sw(_O + 6 * z) + 1)
            f.set_w(_O + 6 * z + 2, f.sw(_O + 6 * z + 2) + r[5])
            f.set_w(_O + 6 * z + 4, f.sw(_O + 6 * z + 4) + r[0])
        elif role == 6:
            speed, run = r[2], r[3]
            w(BALL_CARRIER, i)
        p += 4

    gain = flt(sf.i2d(curve(mem, rng, 1)))             # LA
    total = flt(K(0x3EB6))                             # L20
    for i in range(9):
        ob = flt(sf.l2d(f.sw(_O + 6 * i + 2)))         # L62
        db = flt(sf.l2d(f.sw(_D + 6 * i + 2)))         # L5E
        if f.sw(_O + 6 * i) > 0 and f.sw(_D + 6 * i) > 0:
            share = flt(K(0x3EBE))                     # L50
            if f.sw(_DBEST + 2 * i) < f.sw(_OBEST + 2 * i):
                share = flt(sf.div(ld(ob), sf.mul(sf.l2d(f.sw(_O + 6 * i)), K(0x3EC6))))
            ob = flt(sf.sub(ld(share), ld(ob)))
            f.set_w(_O + 6 * i + 2, round_d(mem, ld(ob)))
            oadj = flt(K(0x3ECE))                      # L4C
            dadj = flt(K(0x3ED6))                      # L48
            diff = i16(sf.d2l(sf.div(sf.l2d(i16(f.sw(_O + 6 * i + 4) - f.sw(_D + 6 * i + 4))), K(0x3EDE))))
            if diff < 0:
                n = min(i16(-diff), 3)
                oadj = flt(sf.mul(ld(ob), sf.mul(sf.i2d(n), K(0x3EE6))))
            else:
                n = min(diff, 3)
                dadj = flt(sf.mul(ld(db), sf.mul(sf.i2d(n), K(0x3EEE))))
            db = flt(sf.sub(ld(dadj), ld(db)))
            ob = flt(sf.sub(ld(oadj), ld(ob)))
        m = flt(sf.sub(ld(db), ld(ob)))                # L5A
        if f.sw(_DIST + 2 * i) > 1:
            if key1 != i and key2 != i:
                m = flt(sf.mul(ld(m), K(0x3EF6)))
        elif sf.lt(K(0x3EFE), ld(m)) and sw(OFF_TYPE) == 2 and run > 0x59:
            m = flt(sf.mul(ld(m), K(0x3F06)))
        if sf.lt(K(0x3F0E), ld(m)) and sf.lt(sf.l2d(3), ld(gain)):
            m = flt(K(0x3F16))
        f.set_l(_MARGIN + 4 * i, flt(ld(m)))
        if sf.gt(K(0x3F1E), ld(m)):
            m = flt(K(0x3F26))
        total = flt(sf.add(ld(m), ld(total)))

    blocking = flt(sf.mul(ld(total), K(0x3F2E)))                       # L1A
    power = flt(sf.div(sf.i2d(i16(run - 0x57)), K(0x3F36)))            # L16
    e = flt(sf.div(sf.sub(K(0x3F3E), ld(gain)), K(0x3F46)))            # LE
    if sf.lt(sf.l2d(0), ld(e)):
        s0 = ld(e)
    else:
        s0 = sf.mul(ld(e), sf.l2d(-1))
    burst = flt(sf.mul(sf.div(sf.i2d(i16(0x2E - speed)), K(0x3F4E)), s0))   # L12
    if sw(DEF_TYPE) == 1:
        if sw(OFF_TYPE) == 1:
            if sf.gt(K(0x3F56), ld(gain)):
                gain = flt(sf.div(ld(gain), K(0x3F5E)))
            elif sf.lt(sf.l2d(5), ld(gain)) and sf.gt(K(0x3F66), ld(gain)):
                gain = flt(sf.div(ld(gain), K(0x3F6E)))
            if sw(BALL_CARRIER) == 0xA:
                gain = flt(sf.l2d(rng.random_n(4) - 1))  # RNG 046C:13DA
                blocking = flt(K(0x3F76))
                power = flt(K(0x3F7E))
                burst = flt(K(0x3F86))
        elif sf.gt(K(0x3F8E), ld(gain)):
            gain = flt(sf.div(ld(gain), K(0x3F96)))
        else:
            gain = flt(sf.div(ld(gain), K(0x3F9E)))
    elif sw(OFF_TYPE) == 1:
        blocking = flt(sf.mul(ld(blocking), K(0x3FA6)))
        power = flt(K(0x3FAE))
        burst = flt(K(0x3FB6))
        if sf.gt(K(0x3FBE), ld(gain)):
            gain = flt(K(0x3FC6))
        elif mem.sw(PLAY_101) <= sw(DEF_PLAY_INDEX) <= mem.sw(PLAY_106):
            gain = flt(sf.add(K(0x3FCE), ld(gain)))
        else:
            gain = flt(sf.add(K(0x3FD6), ld(gain)))
        if sw(BALL_CARRIER) == 0xA:
            gain = flt(sf.l2d(rng.random_n(3) + 1))      # RNG 046C:15BF
            blocking = flt(sf.l2d(0))
    t = round_d(mem, sf.add(ld(burst), sf.add(ld(power), ld(blocking))))
    y = i16(sf.d2l(sf.add(sf.l2d(t), ld(gain))))
    if y < -2:
        y = rng.random_n(5) - 1                          # RNG 046C:1650
    elif sw(OFF_TYPE) == 1 and y >= 4:
        y -= 3
    run_tackler(mem, rng, y)
    run_out_of_bounds(mem, rng, y)
    r = rng.rand10000()                                  # RNG 046C:168E
    for i in range(0xB):
        e6 = PEN_RUN + 6 * i
        if sw(e6) > r:
            w(PENALTY_CODE, sw(e6 + 2))
            mode = sw(e6 + 4)
            if mode == 0:
                w(PENALTY_SPOT_YARDS, 0)
            elif mode == 1:
                w(PENALTY_SPOT_YARDS, y)
            else:
                w(PENALTY_SPOT_YARDS, rng.random_n(3) + 4)  # RNG 046C:173F
            break
    fumble_check(mem, rng, 0x260D, 0x267C)
    return y


def run_tackler(mem, rng, y):
    """046C:1767: the defender closest to the hole at the level the run reached (0 line, 1 linebackers,
    2 secondary); ties go to the later defender with probability 1/2."""
    r = rng.rand10000()                                  # RNG 046C:1772
    if y < 3:
        level = 0
    elif y < 5:
        level = 0 if r < 0x1389 else 1
    elif y < 9:
        level = 1
    elif y < 0xB:
        level = 1 if r < 0x1771 else 2
    else:
        level = 2
    best = 0x65
    mem.set_w(TACKLER, 21)
    done = False
    while not done:
        for i in range(0xB):
            lv = mem.sw(DEF_POS + 6 * i + 2)
            dist = mem.sw(DEF_POS + 6 * i + 4)
            if lv != level:
                continue
            if dist < best:
                mem.set_w(TACKLER, i + 0xB)
                best = dist
            elif dist == best:
                if rng.rand10000() < 0x1389:             # RNG 046C:1866
                    mem.set_w(TACKLER, i + 0xB)
        if mem.sw(TACKLER) > -1 or level <= 0:
            done = True
        else:
            level -= 1


def run_out_of_bounds(mem, rng, y):
    """046C:18A7. Only plays of type 2 get here: the test meant for the other runs
    (hole outside 2-6) can never pass."""
    if mem.sw(OFF_TYPE) != 2:
        hole = mem.sw(RUN_HOLE)
        if hole >= 2 or not hole > 6:
            return
    r = rng.rand10000()                                  # RNG 046C:18D0
    hole = mem.sw(RUN_HOLE)
    outside = hole == 0 or hole == 8
    hurry = mem.sw(HURRY_UP) == 1
    if y < 0:
        mem.set_w(OUT_OF_BOUNDS, 0)
    elif y < 6:
        if outside and r < 0x1B59:
            mem.set_w(OUT_OF_BOUNDS, 1)
    elif y < 0xD:
        if hurry:
            if r < (0x2329 if outside else 0x5DD):
                mem.set_w(OUT_OF_BOUNDS, 1)
        elif outside and r < 0xDAD:
            mem.set_w(OUT_OF_BOUNDS, 1)
    elif hurry:
        if r < (0x2329 if outside else 0x7D1):
            mem.set_w(OUT_OF_BOUNDS, 1)
    elif r < 0x3E9:
        mem.set_w(OUT_OF_BOUNDS, 1)


# ================================================================== passes

# pass_play frame: per zone 0-8 {count, block, weight} for the pass blockers (L3D6) and
# the rushers (L3A0); per route zone 0-21 a 14-byte record {count, 4 words, 4 bytes} of
# the receivers (L362: their slots) and of the defenders covering it (L22E: their
# receive ratings and slots); per zone the rusher's slot (LF2); per offensive slot a
# second zone (LE0); per zone a back (LB0); per zone the rush margin (L6A, float) and the
# rush time (L28)
_BLK, _RSH, _ROUTES, _COVER, _RUSHER, _ZONE2, _BACK, _PMARGIN, _TIME = (
    -0x3D6, -0x3A0, -0x362, -0x22E, -0xF2, -0xE0, -0xB0, -0x6A, -0x28)
_PRATE = -0x3E6                 # get_player_ratings' output (L3E6)


def _rec(i):
    return RECEIVERS + i16(i * 0x11)


def _dp(i):
    return DEF_POS + i16(i * 6)


def pass_play(mem, rng):
    """046C:19BC: pass protection, routes and coverage give the rush time; then the pass
    (pass_type1 / pass_type2 / sack / qb_pressure / pass_attempt) and the penalties.

    A receiver record (17 bytes): +0 status (1 running a route, 2 blocking), +2 level,
    +4 lateral position (0 / 100 the sidelines), +6 receive rating, +8 openness (float), +0xC covered (0 no, 1 man, 2 zone),
    +0xE covering defender (byte), +0xF route depth (word)."""
    w, sw, sb = mem.set_w, mem.sw, mem.sb
    K = lambda a: const(mem, a)
    w(PLAY_KIND, 3)
    w(BALL_CARRIER, -1)
    w(TACKLER, -1)
    w(OFF_TYPE, sb(OFF_PLAY + 7))
    w(DEF_TYPE, sb(DEF_PLAY + 7))
    w(OFF_KIND, sb(OFF_PLAY))
    w(DEF_KIND, sb(DEF_PLAY))
    w(DEEP_ROUTE, 0)
    off, dfn = _teams(mem)
    ytg = sw(YARDS_TO_GOAL_AT_SNAP)
    f = Frame((_PRATE, 16), (_BLK, 54), (_RSH, 54), (_ROUTES, 308), (_COVER, 308), (_RUSHER, 18), (_ZONE2, 22),
              (_BACK, 18), (_PMARGIN, 36), (_TIME, 18))
    for i in range(9):
        for k in (0, 2, 4):
            f.set_w(_BLK + 6 * i + k, 0)
            f.set_w(_RSH + 6 * i + k, 0)
        f.set_l(_PMARGIN + 4 * i, flt(K(0x3FDE)))
        f.set_w(_RUSHER + 2 * i, -1)
        w(LINEMAN_AT + 2 * i, -1)
        w(BACK_AT + 2 * i, -1)
        f.set_w(_BACK + 2 * i, -1)
        w(ZONE_BLOCKERS + 2 * i, 0)
        w(ZONE_RUSHERS + 2 * i, 0)
    for i in range(0x16):
        for base in (_ROUTES, _COVER):
            f.set_w(base + 0xE * i, 0)
            for j in range(4):
                f.set_w(base + 0xE * i + 2 + 2 * j, 0)
                f.set_b(base + 0xE * i + 0xA + j, 0xFF)
    for i in range(0xB):
        w(BLOCKER_ZONE + 2 * i, -1)
        f.set_w(_ZONE2 + 2 * i, -1)
        d, rc = _dp(i), _rec(i)
        w(d, 0)
        w(d + 2, 0)
        w(d + 4, 0x32)
        w(rc, 0)
        w(rc + 2, 0)
        w(rc + 4, 0x32)
        w(rc + 6, 0)
        mem.set_l(rc + 8, flt(K(0x3FE6)))
        w(rc + 0xC, 0)
        mem.set_b(rc + 0xE, 0xFF)
        w(rc + 0xF, 0x65)
    for k in (1, 3, 5):
        if sb(OFF_PLAY + k + 1) > -1:
            f.set_w(_ZONE2 + 2 * sb(OFF_PLAY + k + 1), sb(OFF_PLAY + k))

    # the defense: rushers by zone, coverage by route zone, man coverage
    rush_l = rush_c = rush_r = 0                       # LBC / LBA / LB8: rushers left, centre, right
    p = DEF_PLAY + 8
    for i in range(0xB):
        r = _ratings(mem, dfn, i + 0xB, f, _PRATE)
        role = sb(p + 3)
        if role == 3:
            z = sb(p)
            w(ZONE_RUSHERS + 2 * z, sw(ZONE_RUSHERS + 2 * z) + 1)
            f.set_w(_RSH + 6 * z, f.sw(_RSH + 6 * z) + 1)
            f.set_w(_RSH + 6 * z + 2, f.sw(_RSH + 6 * z + 2) + r[5])
            f.set_w(_RSH + 6 * z + 4, f.sw(_RSH + 6 * z + 4) + r[0])
            f.set_w(_RUSHER + 2 * z, i + 0xB)
            if z < 4:
                w(_dp(i) + 4, 0x2D)
                rush_l += 1
            elif z > 4:
                w(_dp(i) + 4, 0x37)
                rush_r += 1
            else:
                rush_c += 1
        elif role == 2:
            man = sb(p + 1)
            zone = sb(p + 2)
            if zone > -1:
                if ytg < 0xF:
                    zone = sw(ZONE_INSIDE_15 + 2 * zone)
                c = _COVER + 0xE * zone
                n = f.sw(c)
                f.set_w(c, n + 1)
                f.set_w(c + 2 + 2 * n, r[4])
                f.set_b(c + 0xA + n, i)
                w(_dp(i) + 2, sw(ZONE_LEVEL + 2 * zone))
                w(_dp(i) + 4, sw(ZONE_LATERAL + 2 * zone))
            elif man > -1:
                w(_dp(i), 1)
                mem.set_l(_rec(man) + 8, flt(sf.mul(sf.l2d(r[4]), K(0x3FEE))))
                w(_rec(man) + 0xC, 1)
                mem.set_b(_rec(man) + 0xE, i)
        p += 4

    # the offense's blockers by zone
    line_l = line_c = line_r = 0                       # LCA / LC8 / LC6
    back_l = back_r = 0                                # LC4 / LC2
    blitz_l = blitz_r = 0                              # LC0 / LBE: backs that may stay in
    p = OFF_PLAY + 8
    for i in range(0xB):
        role = sb(p + 3)
        if role in (0xA, 1):
            z = sb(p)
            w(LINEMAN_AT + 2 * z, i)
            if z < 4:
                line_l += 1
            elif z > 4:
                line_r += 1
            else:
                line_c += 1
        elif role == 9:
            z = sb(p)
            if z > -1:
                w(BACK_AT + 2 * z, i)
                if z < 4:
                    back_l += 1
                else:
                    back_r += 1
                z = f.sw(_ZONE2 + 2 * i)
                if z > -1:
                    w(BACK_AT + 2 * z, i)
        elif role == 8:
            z = sb(p)
            if z > -1:
                if z < 4:
                    blitz_l += 1
                else:
                    blitz_r += 1
                f.set_w(_BACK + 2 * z, i)
                z = f.sw(_ZONE2 + 2 * i)
                if z > -1:
                    f.set_w(_BACK + 2 * z, i)
        p += 4

    left = i16(back_l + line_l - rush_l)               # LB6
    right = i16(back_r + line_r - rush_r)              # LB2
    centre = i16(line_c - rush_c)                      # LB4
    total = lambda: i16(centre + left + right)
    shift = lambda a, b: pass_protect_shift(mem, a, b)
    if left >= 0 and centre >= 0 and right >= 0:
        shift(3, 0)
        shift(5, 8)
        pass_protect_back(mem, 4)
    elif left < 0 and centre >= 0 and right >= 0:
        if i16(centre + left) >= 0:
            shift(4, 0)
            shift(5, 8)
        elif total() >= 0:
            shift(8, 0)
        elif blitz_l == 0 and blitz_r > 0:
            shift(0, 8)
        else:
            shift(8, 0)
    elif left >= 0 and centre >= 0 and right < 0:
        if i16(centre + right) >= 0:
            shift(3, 0)
            shift(4, 8)
        elif total() >= 0:
            shift(0, 8)
        elif blitz_l > 0 and blitz_r == 0:
            shift(8, 0)
        else:
            shift(0, 8)
    elif total() >= 0:
        if blitz_l > 0:
            shift(8, 0)
        else:
            shift(0, 8)
    elif i16(total() + blitz_l) >= 0:
        shift(8, 0)
    elif i16(total() + blitz_r) >= 0:
        shift(0, 8)
    elif left < right:
        shift(4, 0)
        shift(5, 8)
    else:
        shift(3, 0)
        shift(4, 8)

    # the offense: blocking, the quarterback, routes
    p = OFF_PLAY + 8
    for i in range(0xB):
        rc = _rec(i)
        r = _ratings(mem, off, i, f, _PRATE)
        role = sb(p + 3)
        if role in (0xA, 1):
            z = sw(BLOCKER_ZONE + 2 * i)
            if z == -1:
                z = sb(p)
            _add_blocker(f, z)
        elif role in (9, 8):
            z = sw(BLOCKER_ZONE + 2 * i)
            if f.sw(_RSH + 6 * z) > 0 and z > -1:
                _add_blocker(f, z)
            else:
                role = 5
        elif role == 7:
            w(QB_SPEED, r[2])
            w(QB_RUN, r[3])
            w(QB_PASS, r[6])
        if role == 5:
            depth = sb(p + 1)
            zone = sb(p + 2)
            if zone > -1:
                if depth >= 0x14:
                    w(DEEP_ROUTE, 1)
                if ytg < 0xF:
                    zone = sw(ZONE_INSIDE_15 + 2 * zone)
                    if depth > 0x12:
                        depth = 0x12
                c = _ROUTES + 0xE * zone
                n = f.sw(c)
                f.set_w(c, n + 1)
                f.set_b(c + 0xA + n, i)
                w(rc, 1)
                w(rc + 2, sw(ZONE_LEVEL + 2 * zone))
                w(rc + 4, sw(ZONE_LATERAL + 2 * zone))
                w(rc + 6, r[4])
                o = flt(sf.l2d(sw(rc + 6)))            # L9E
                if sw(rc + 0xC) == 1:
                    d = _dp(sb(rc + 0xE))
                    w(d + 2, sw(ZONE_LEVEL + 2 * zone))
                    w(d + 4, sw(ZONE_LATERAL + 2 * zone))
                    if sw(OFF_KIND) == 2:
                        o = flt(sf.mul(ld(o), K(0x3FF6)))
                        o = flt(sf.l2d(round_d(mem, ld(o))))
                had = flt(ld(mem.ul(rc + 8)))         # L96
                mem.set_l(rc + 8, flt(sf.add(ld(o), ld(had))))
                w(rc + 0xF, depth)
            else:
                w(rc, 2)
        p += 4

    # the rush: margin and time per zone
    for i in range(9):
        o = flt(sf.l2d(f.sw(_BLK + 6 * i + 2)))       # L9E
        d = flt(sf.l2d(f.sw(_RSH + 6 * i + 2)))       # L9A
        if f.sw(_BLK + 6 * i) > 0 and f.sw(_RSH + 6 * i) > 0:
            oadj = flt(K(0x3FFE))                      # L72
            dadj = flt(K(0x4006))                      # L6E
            diff = i16(sf.d2l(sf.div(sf.l2d(i16(f.sw(_BLK + 6 * i + 4) - f.sw(_RSH + 6 * i + 4))), K(0x400E))))
            if diff < 0:
                n = min(i16(-diff), 3)
                oadj = flt(sf.mul(ld(o), sf.mul(sf.l2d(n), K(0x4016))))
            else:
                n = min(diff, 3)
                dadj = flt(sf.mul(ld(d), sf.mul(sf.l2d(n), K(0x401E))))
            d = flt(sf.sub(ld(dadj), ld(d)))
            o = flt(sf.sub(ld(oadj), ld(o)))
        f.set_l(_PMARGIN + 4 * i, flt(sf.sub(ld(d), ld(o))))
        floor = flt(K(0x4026))                         # L92
        if f.sw(_RSH + 6 * i) > 1:
            floor = flt(K(0x402E))
        if sf.gt(ld(floor), ld(f.ul(_PMARGIN + 4 * i))):
            f.set_l(_PMARGIN + 4 * i, flt(ld(floor)))
    hurry = sw(HURRY_UP) == 1
    for i in range(9):
        if f.sw(_RSH + 6 * i) > 0:
            if f.sw(_BLK + 6 * i) > 0:
                c = curve(mem, rng, 3)
                m = ld(f.ul(_PMARGIN + 4 * i))
                if hurry:
                    t = sf.add(m, sf.l2d(c))
                else:
                    t = sf.add(sf.mul(m, K(0x4036)), sf.l2d(c))
                f.set_w(_TIME + 2 * i, i16(sf.d2l(t)))
            else:
                f.set_w(_TIME + 2 * i, 0)
        else:
            f.set_w(_TIME + 2 * i, 0x63)

    # backs that read blitz stay in to block the quickest rush on their side
    p = OFF_PLAY + 8
    for i in range(0xB):
        role = sb(p + 3)
        rc = _rec(i)
        if role == 8 and sw(rc) > 0:
            if sw(rc) == 2:
                w(rc, 0)
            if sb(p) < 4:
                lo, hi = 0, 4
            else:
                lo, hi = 4, 8
            quick = f.sw(_TIME + 2 * hi)
            zone = hi
            for j in range(lo, hi):
                if f.sw(_TIME + 2 * j) < quick:
                    zone = j
                    quick = f.sw(_TIME + 2 * j)
            if quick < 0x18:
                r = _ratings(mem, off, i, f, _PRATE)
                had = f.sw(_BLK + 6 * zone)
                f.set_w(_BLK + 6 * zone, had + 1)
                o = flt(sf.l2d(r[5]))
                if had > 0:
                    o = flt(sf.mul(ld(o), K(0x403E)))
                f.set_w(_BLK + 6 * zone + 2, i16(f.sw(_BLK + 6 * zone + 2) + round_d(mem, ld(o))))
                o = flt(sf.l2d(f.sw(_BLK + 6 * zone + 2)))
                d = flt(sf.l2d(f.sw(_RSH + 6 * zone + 2)))
                m = flt(sf.sub(ld(d), ld(o)))          # L96
                floor = flt(K(0x4046))
                if f.sw(_RSH + 6 * zone) > 1:
                    floor = flt(K(0x404E))
                if sf.gt(ld(floor), ld(m)):
                    m = flt(ld(floor))
                f.set_l(_PMARGIN + 4 * zone, flt(ld(m)))
                c = i16(curve(mem, rng, 3) - 0xA)
                if hurry:
                    extra = i16(sf.d2l(sf.add(ld(m), sf.l2d(c))))
                else:
                    extra = i16(sf.d2l(sf.add(sf.mul(ld(m), K(0x4056)), sf.l2d(c))))
                f.set_w(_TIME + 2 * zone, f.sw(_TIME + 2 * zone) + extra)
                zone = sb(p + 2)
                if zone > -1:
                    c = _ROUTES + 0xE * zone
                    f.set_w(c, 0)
                    f.set_w(c + 2, 0)
                    f.set_b(c + 0xA, 0xFF)
                    w(rc, 0)
                    w(rc + 0xF, 0x65)
        p += 4

    unblocked = 0                                      # L12
    for i in range(9):
        if f.sw(_RSH + 6 * i) > 0 and f.sw(_BLK + 6 * i) < 1:
            f.set_w(_TIME + 2 * i, rng.random_n(7) + 0xA)  # RNG 046C:3412
            unblocked += 1
    rush = f.sw(_TIME)                                 # L16
    w(TACKLER, f.sw(_RUSHER))
    for i in range(1, 9):
        if f.sw(_TIME + 2 * i) < rush:
            rush = f.sw(_TIME + 2 * i)
            w(TACKLER, f.sw(_RUSHER + 2 * i))
    if rush < 0xA:
        rush = 0xA
    if sw(OFF_TYPE) != 1 and rush < 0xE:
        r = rng.rand10000()                              # RNG 046C:34C8
        if unblocked > 1 and r < 0x7F6:
            rush = 0xE
    if total() > 0:
        rush = i16(total() + rush)

    # coverage: zone defenders pick up receivers in their zone, then nearby, then deep
    for i in range(0x16):
        rt = _ROUTES + 0xE * i
        cv = _COVER + 0xE * i
        nr = f.sw(rt)
        for j in range(nr):
            rcv = f.sb(rt + 0xA + j)
            if sw(_rec(rcv) + 0xC) != 0:
                continue
            nc = f.sw(cv)
            for k in range(nc):
                dfd = f.sb(cv + 0xA + k)
                if sw(_dp(dfd)) == 0:
                    _cover(mem, rcv, dfd, flt(sf.l2d(f.sw(cv + 2 + 2 * k))))
    for i in range(0xA):
        cv = _COVER + 0xE * i
        nc = f.sw(cv)
        for j in range(nc):
            dfd = f.sb(cv + 0xA + j)
            if sw(_dp(dfd)) != 0:
                continue
            skill = flt(sf.mul(sf.i2d(f.sw(cv + 2 + 2 * j)), K(0x405E)))
            if i >= 6:
                lo, hi = max(i - 2, 6), min(i + 3, 0xA)
            else:
                lo, hi = max(i - 1, 0), min(i + 2, 6)
            _cover_near(mem, f, dfd, skill, lo, hi)
    for i in range(0xD, 0x16):                      # deep zones: the first open receiver near
        cv = _COVER + 0xE * i
        for j in range(f.sw(cv)):
            dfd = f.sb(cv + 0xA + j)
            if sw(_dp(dfd)) != 0:
                continue
            skill = flt(sf.mul(sf.i2d(f.sw(cv + 2 + 2 * j)), K(0x4066)))
            _cover_near(mem, f, dfd, skill, *_deep_bounds(i))
    for i in range(0xD, 0x16):                      # then the most open one, covered or not
        cv = _COVER + 0xE * i
        for j in range(f.sw(cv)):
            dfd = f.sb(cv + 0xA + j)
            if sw(_dp(dfd)) != 0:
                continue
            skill = flt(sf.mul(sf.i2d(f.sw(cv + 2 + 2 * j)), K(0x406E)))
            _cover_deep(mem, f, dfd, skill, *_deep_bounds(i))

    w(PASS_RUSH_TIME, rush)
    if sw(OFF_TYPE) == 2:
        y = pass_type2(mem, rng)
    elif sw(OFF_TYPE) == 1:
        r = rng.rand10000()                              # RNG 046C:3FC7
        if rush < 0xB and r < 0xD06:
            y = sack(mem, rng)
        else:
            y = pass_type1(mem, rng)
    elif rush < 0xE:
        y = sack(mem, rng)
    elif rush < 0x15:
        y = qb_pressure(mem, rng)
    else:
        y = pass_attempt(mem, rng)

    if sw(PENALTY_CODE) == 0:
        r = rng.rand10000()                              # RNG 046C:4026
        thresholds = (PEN_PASS_HURRY, 2) if hurry else (PEN_PASS, 6)
        for i in range(0x12):
            if sw(thresholds[0] + thresholds[1] * i) > r:
                e6 = PEN_PASS + 6 * i
                w(PENALTY_CODE, sw(e6 + 2))
                if sw(e6 + 4) == 0:
                    w(PENALTY_SPOT_YARDS, 0)
                elif sw(PASS_RESULT) in (0, 3):
                    w(PENALTY_SPOT_YARDS, y)
                else:
                    w(PENALTY_CODE, 0)
                break
    if sw(PENALTY_CODE) in (0xF, 0x10) and (sw(PLAY_KIND) == 5 or sw(PASS_RESULT) == 3):
        w(PENALTY_CODE, 0)
        w(PENALTY_SPOT_YARDS, 0)
    over = i16(0x64 - ytg + sw(CATCH_DEPTH))
    if over > 0x69:
        w(CATCH_DEPTH, sw(CATCH_DEPTH) - (over - 0x69))
    pr = sw(PASS_RESULT)
    if pr in (1, 4):
        w(OUT_OF_BOUNDS, 0)
        y = 0
    elif pr == 2:
        w(OUT_OF_BOUNDS, 0)
        y = sw(CATCH_DEPTH)
    return y


def _add_blocker(f, z):
    """Count a pass blocker in zone z with its block rating and weight, read from the
    ratings buffer as the original does (zone -1 lands in that buffer)."""
    f.set_w(_BLK + 6 * z, f.sw(_BLK + 6 * z) + 1)
    f.set_w(_BLK + 6 * z + 2, f.sw(_BLK + 6 * z + 2) + f.sw(_PRATE + 10))
    f.set_w(_BLK + 6 * z + 4, f.sw(_BLK + 6 * z + 4) + f.sw(_PRATE))


def _deep_bounds(i):
    """Route zones lo..hi-1 a defender of deep zone i (13-21) can take."""
    lo, hi = i - 0xD, i - 0xD + 2
    if i >= 0x13:
        lo = max(lo - 1, 6)
        hi = min(hi + 1, 0xA)
    return lo, hi


def _cover(mem, rcv, dfd, skill):
    """A zone defender takes receiver rcv: openness = skill - openness (soft float)."""
    rc = _rec(rcv)
    had = flt(ld(mem.ul(rc + 8)))
    mem.set_l(rc + 8, flt(sf.sub(ld(skill), ld(had))))
    mem.set_w(rc + 0xC, 2)
    mem.set_b(rc + 0xE, dfd)
    mem.set_w(_dp(dfd), 1)


def _cover_near(mem, f, dfd, skill, lo, hi):
    """The first uncovered receiver in route zones lo..hi-1."""
    for k in range(lo, hi):
        if mem.sw(_dp(dfd)) != 0:
            continue
        rt = _ROUTES + 0xE * k
        for m in range(f.sw(rt)):
            rcv = f.sb(rt + 0xA + m)
            if mem.sw(_rec(rcv) + 0xC) != 0 or mem.sw(_dp(dfd)) != 0:
                continue
            _cover(mem, rcv, dfd, skill)
            break


def _cover_deep(mem, f, dfd, skill, lo, hi):
    """The most open receiver in route zones lo..hi-1 (covered or not): its coverage
    count goes up by 2."""
    best, most = -1, flt(const(mem, 0x4076))
    for k in range(lo, hi):
        rt = _ROUTES + 0xE * k
        for m in range(f.sw(rt)):
            rcv = f.sb(rt + 0xA + m)
            o = flt(ld(mem.ul(_rec(rcv) + 8)))
            if sf.le(ld(most), ld(o)):
                most = flt(ld(o))
                best = rcv
    if best > -1:
        rc = _rec(best)
        had = flt(ld(mem.ul(rc + 8)))
        mem.set_l(rc + 8, flt(sf.sub(ld(skill), ld(had))))
        mem.set_w(rc + 0xC, mem.sw(rc + 0xC) + 2)
        mem.set_w(_dp(dfd), 1)


def _shift_bounds(a0, a1):
    if a0 > a1:
        return a0, a0 + 1, 0, 0
    return 0, a1 + 1, a0, a0


def pass_protect_shift(mem, a0, a1):
    """046C:41FD: slide the protection from zone a0 towards a1: linemen first, then the
    backs, each taking a zone with rushers not yet blocked."""
    sw, w = mem.sw, mem.set_w
    for table in (LINEMAN_AT, BACK_AT):
        start, end, i, j = _shift_bounds(a0, a1)
        while i < end or j < end:
            zi = _abs16(i - start)
            zj = _abs16(j - start)
            who = sw(table + 2 * zi)
            if who > -1 and sw(BLOCKER_ZONE + 2 * who) == -1:
                if table == LINEMAN_AT:
                    if j == end:
                        w(BLOCKER_ZONE + 2 * who, zi)
                        w(ZONE_BLOCKERS + 2 * zi, sw(ZONE_BLOCKERS + 2 * zi) + 1)
                        i += 1
                    else:
                        if sw(ZONE_RUSHERS + 2 * zj) > 0 and sw(ZONE_BLOCKERS + 2 * zj) == 0:
                            w(BLOCKER_ZONE + 2 * who, zj)
                            w(ZONE_BLOCKERS + 2 * zj, sw(ZONE_BLOCKERS + 2 * zj) + 1)
                            i += 1
                        j += 1
                else:
                    if j == end:
                        i = end
                    else:
                        if sw(ZONE_RUSHERS + 2 * zj) > 0 and sw(ZONE_RUSHERS + 2 * zj) > sw(ZONE_BLOCKERS + 2 * zj):
                            w(BLOCKER_ZONE + 2 * who, zj)
                            w(ZONE_BLOCKERS + 2 * zj, sw(ZONE_BLOCKERS + 2 * zj) + 1)
                            i += 1
                        j += 1
            elif i == end:
                j = end
            else:
                i += 1


def pass_protect_back(mem, a0):
    """046C:4528: the lineman of zone a0 blocks a0 if it has a rusher, else the nearest
    zone on either side with more rushers than blockers."""
    sw, w = mem.sw, mem.set_w
    who = sw(LINEMAN_AT + 2 * a0)
    if who <= -1 or sw(BLOCKER_ZONE + 2 * who) != -1:
        return
    if sw(ZONE_RUSHERS + 2 * a0) > 0:
        w(BLOCKER_ZONE + 2 * who, a0)
        w(ZONE_BLOCKERS + 2 * a0, sw(ZONE_BLOCKERS + 2 * a0) + 1)
        return
    left = a0
    k = 0
    while k < a0:
        z = a0 - 1 - k
        if sw(ZONE_RUSHERS + 2 * z) > 0:
            left = z
            k = a0
        k += 1
    right = a0
    k = a0 + 1
    while k < 9:
        if sw(ZONE_RUSHERS + 2 * k) > 0:
            right = k
            k = 9
        k += 1
    z = a0
    if sw(ZONE_RUSHERS + 2 * left) > sw(ZONE_BLOCKERS + 2 * left):
        z = left
    elif sw(ZONE_RUSHERS + 2 * right) > sw(ZONE_BLOCKERS + 2 * right):
        z = right
    w(BLOCKER_ZONE + 2 * who, z)
    w(ZONE_BLOCKERS + 2 * z, sw(ZONE_BLOCKERS + 2 * z) + 1)


def _sideline_out_of_bounds(mem, rng, hurry_at, normal_at):
    r = rng.rand10000()                                  # RNG caller
    if mem.sw(HURRY_UP) == 1:
        if r < hurry_at:
            mem.set_w(OUT_OF_BOUNDS, 1)
    elif r < normal_at:
        mem.set_w(OUT_OF_BOUNDS, 1)


def _throw(mem, rng, y, complete_at, incomplete_at, r):
    """complete (with the fumble check), incomplete, or intercepted."""
    w = mem.set_w
    if r < complete_at:
        w(PASS_RESULT, 0)
        pass_target(mem, rng, y)
        fumble_check(mem, rng, 0x260D, 0x267C)
    elif r < incomplete_at:
        w(PASS_RESULT, 1)
        pass_target(mem, rng, y)
        y = 0
    else:
        w(PASS_RESULT, 2)
        pass_target(mem, rng, y)
        w(TURNOVER, 1)
        w(RECOVERED_BY, mem.sw(TACKLER))
    return y


def pass_attempt(mem, rng):
    """046C:470C: a normal pass with time to throw."""
    w, sw = mem.set_w, mem.sw
    K = lambda a: const(mem, a)
    hurry = sw(HURRY_UP) == 1
    if hurry:
        comp, dump, inc = 0x1257, 0x14DB, 0x24A0
        f1, f2 = flt(K(0x407E)), flt(K(0x4086))
    else:
        comp, dump, inc = 0x1383, 0x17FB, 0x2568
        f1, f2 = flt(K(0x408E)), flt(K(0x4096))
    sum_ = flt(K(0x409E))                              # L2E
    prt = sw(PASS_RUSH_TIME)
    for i in range(0xB):
        rc = _rec(i)
        if sw(rc) != 1:
            continue
        level = sw(rc + 2)
        o = flt(ld(mem.ul(rc + 8)))                    # L1A
        if sf.lt(K(0x40A6), ld(o)):
            o = flt(K(0x40AE))
        elif sf.gt(K(0x40B6), ld(o)):
            o = flt(K(0x40BE))
        if sw(rc + 0xC) == 0:
            o = flt(sf.sub(K(0x40C6), ld(o)))
            if sf.gt(K(0x40CE), ld(o)):
                o = flt(K(0x40D6))
        if sf.lt(K(0x40DE), ld(o)):
            if level == 0:
                sum_ = flt(sf.add(ld(o), ld(sum_)))
            else:
                cap = flt(sf.mul(ld(o), K(0x40E6)))
                v = flt(sf.mul(sf.l2d(i16((prt - 0x15) * 2)), ld(o)))
                if sf.lt(ld(cap), ld(v)):
                    v = flt(ld(cap))
                sum_ = flt(sf.add(ld(v), ld(sum_)))
        else:
            sum_ = flt(sf.add(sf.mul(ld(o), K(0x40EE)), ld(sum_)))
    qb = flt(sf.l2d(i16((sw(QB_PASS) - 0x59) * 0x3C)))
    rt = flt(sf.l2d(i16((prt - 0x1F) * 0x32)))
    adj = flt(sf.add(ld(rt), sf.add(ld(qb), ld(sum_))))   # L42
    bonus = i16(sw(DEF_TYPE) - 3) if sw(DEF_TYPE) > 3 else 0
    c = curve(mem, rng, 2)
    y = i16(c + 5) if hurry else c
    y = i16(bonus + y)
    e = i16(sf.d2l(sf.add(ld(adj), sf.l2d(comp))))
    if e > 0x2328:
        adj = flt(sf.sub(sf.l2d(i16(e - 0x2328)), ld(adj)))
    elif e < 0x3E8:
        adj = flt(sf.add(sf.l2d(i16(0x3E8 - e)), ld(adj)))
    a1 = flt(sf.neg(sf.mul(ld(adj), ld(f1))))
    a2 = flt(sf.neg(sf.mul(ld(adj), ld(f2))))
    comp = i16(sf.d2i(ld(adj)) + comp)
    dump = i16(sf.d2i(sf.add(ld(adj), ld(a1))) + dump)
    inc = i16(sf.d2i(sf.add(ld(adj), sf.add(ld(a1), ld(a2)))) + inc)
    r = rng.rand10000()                                  # RNG 046C:4C71
    ytg = sw(YARDS_TO_GOAL_AT_SNAP)
    if sw(LATE_IN_HALF) != 0 and ytg > 0xA and sw(DEEP_ROUTE) != 0:
        # last play of the half: throw it into the end zone
        w(PASS_RESULT, 1)
        if r < comp and y > ytg:
            w(PASS_RESULT, 0)
            pass_target(mem, rng, y)
        if sw(PASS_RESULT) == 1:
            pass_target(mem, rng, ytg + 3)
            w(CATCH_DEPTH, ytg + 3)
            if sw(CATCH_DEPTH) > 0x32:
                w(CATCH_DEPTH, 0x32)
            w(YARDS_AFTER_CATCH, 0)
            y = 0
        return y
    if r < comp:
        w(PASS_RESULT, 0)
        need = yards_to_gain(mem)
        if sw(DOWN) >= 3 and need >= 5 and 0 < y <= need:
            r2 = rng.rand10000()                         # RNG 046C:4D2F
            if i16(need - y) <= 2 and r2 < 0x1D4D:
                y = need + 1
        pass_target(mem, rng, y)
        if y > 0xF:
            r2 = rng.rand10000()                         # RNG 046C:4D62
            if r2 < 0x2648:
                w(PENALTY_CODE, 0)
            else:
                w(PASS_RESULT, 4)
                w(PENALTY_CODE, 41)
                w(PENALTY_SPOT_YARDS, sw(CATCH_DEPTH))
                y = 0
    elif r < dump:
        y = dump_off(mem, rng)
    elif r < inc:
        w(PASS_RESULT, 1)
        pass_target(mem, rng, y)
        y = 0
    else:
        w(PASS_RESULT, 2)
        pass_target(mem, rng, y)
        w(TURNOVER, 1)
        w(RECOVERED_BY, sw(TACKLER))
    if sw(PASS_RESULT) == 0:
        lateral = sw(_rec(sw(BALL_CARRIER)) + 4)
        if lateral == 0 or lateral == 0x64:                # a sideline route
            _sideline_out_of_bounds(mem, rng, 0x1B59, 0x1389)  # RNG 046C:4E1F
    if sw(PASS_RESULT) == 0 and sw(LATE_IN_HALF) == 0:
        fumble_check(mem, rng, 0x260D, 0x267C)
    return y


def dump_off(mem, rng):
    """046C:4E70: a short pass to an open back (or a scramble). The original's completion
    test reads the address of rand10000 instead of calling it ("rand10000" without
    parentheses, DS:40F6): the value, 8, always passes, so every dump-off is complete."""
    w, sw = mem.set_w, mem.sw
    who, depth = -1, None
    for c in range(0xB):
        rc = _rec(c)
        status, route, level = sw(rc), sw(rc + 0xF), sw(rc + 2)
        if status == 1 and (route <= 0 or level == 0):
            if rng.rand10000() < 0x1389 or who == -1:    # RNG 046C:4EFD
                who, depth = c, route
    limit = i16(i16((sw(PASS_RUSH_TIME) - 0x15) * 0x3E8) + 1)
    r = rng.rand10000()                                  # RNG 046C:4F37
    if who > -1 and r < limit:
        y = curve(mem, rng, 1)
        w(BALL_CARRIER, who)
        w(CATCH_DEPTH, depth)
        w(YARDS_AFTER_CATCH, y - sw(CATCH_DEPTH))
        if mem.sw(RAND10000_PTR_A) >= 0x1F41:
            w(PASS_RESULT, 1)
            w(YARDS_AFTER_CATCH, 0)
            y = 0
        else:
            w(PASS_RESULT, 0)
        pass_tackler(mem, rng, y)
        return y
    return qb_pressure(mem, rng)


def qb_pressure(mem, rng):
    """046C:4FB7: a slow quarterback is sacked or throws it away; a mobile one throws on
    the run or scrambles."""
    sw = mem.sw
    prt = sw(PASS_RUSH_TIME)
    run_at = 0xFA1 if prt < 0x10 else 0x1389
    extra = 0
    r = rng.rand10000()                                  # RNG 046C:4FDD
    if sw(QB_RUN) < 0x3F:
        if prt < 0x10:
            return sack(mem, rng)
        mem.set_w(PASS_RESULT, 1)
        y = rng.random_n(6) + 5                          # RNG 046C:5009
        pass_target(mem, rng, y)
        return 0
    if prt > 0x15:
        extra = i16((prt - 0x15) * 0x1F4)
    run_at = i16(extra + run_at)
    if run_at > 0x251D:
        run_at = 0x251D
    if r < run_at:
        return throw_on_run(mem, rng)
    return qb_scramble(mem, rng)


def throw_on_run(mem, rng):
    """046C:5072."""
    w, sw = mem.set_w, mem.sw
    w(PLAY_KIND, 6)
    comp, inc = 0x3E9, 0x5DD
    bonus = 0
    for c in range(0xB):
        rc = _rec(c)
        if sw(rc) == 1:
            skill = sw(rc + 6)
            if skill > 0x54:
                bonus = i16((skill - 0x54) * (0x32 if sw(HURRY_UP) == 1 else 0x25) + bonus)
    qb = i16((sw(QB_PASS) - 0x59) * 0xC8)
    add = i16(qb + bonus)
    comp = i16(add + comp)
    inc = i16(cdiv(qb, 2) + inc + add)
    c = curve(mem, rng, 2)
    y = cdiv(c, 2) + 5 if c > 0xA else c
    r = rng.rand10000()                                  # RNG 046C:517A
    if r < comp:
        w(PASS_RESULT, 0)
        pass_target(mem, rng, y)
        fumble_check(mem, rng, 0x260D, 0x267C)
    elif r < inc:
        w(PASS_RESULT, 2)
        pass_target(mem, rng, y)
        w(TURNOVER, 1)
        w(RECOVERED_BY, sw(TACKLER))
    else:
        w(PASS_RESULT, 1)
        pass_target(mem, rng, y)
        y = 0
        if rng.rand10000() < 0x26ED:                     # RNG 046C:51EB
            w(PENALTY_CODE, 0)
        else:
            w(PENALTY_CODE, 0x12)
            w(PENALTY_SPOT_YARDS, -(rng.random_n(7) + 7))  # RNG 046C:520C
    return y


def qb_scramble(mem, rng):
    """046C:521F."""
    w, sw = mem.set_w, mem.sw
    w(PLAY_KIND, 5)
    c = curve(mem, rng, 4)
    bonus = flt(const(mem, 0x40FA))
    if sw(QB_RUN) > 0x48:
        bonus = flt(sf.div(sf.i2d(i16(sw(QB_RUN) - 0x48)), const(mem, 0x4102)))
    y = i16(round_d(mem, ld(bonus)) + c)
    if y > 0x14:
        y = 0x14
    w(BALL_CARRIER, 0xA)
    w(YARDS_AFTER_CATCH, y)
    pass_tackler(mem, rng, y)
    if y < 0:
        w(PASS_RESULT, 3)
    fumble_check(mem, rng, 0x260D, 0x267C)
    return y


def sack(mem, rng):
    """046C:52E6: loss of 6-8 yards."""
    mem.set_w(PASS_RESULT, 3)
    y = -(rng.random_n(3) + 6)                           # RNG 046C:52F9
    mem.set_w(BALL_CARRIER, 0xA)
    mem.set_w(YARDS_AFTER_CATCH, y)
    if mem.sw(LATE_IN_HALF) == 0:
        fumble_check(mem, rng, 0x262B, 0x2687)
    return y


def _type_bonus(mem, rng, mult):
    """(mult x (def_type - 3)) - random_n(2) + random_n(2) for def_type > 3, else 0."""
    dt = mem.sw(DEF_TYPE)
    if dt > 3:
        n = i16(dt - 3)
        a = rng.random_n(2)                              # RNG caller
        b = rng.random_n(2)                              # RNG caller
        return i16(i16(mult * n) - a + b)
    return 0


def pass_type1(mem, rng):
    """046C:5332."""
    sw = mem.sw
    comp, inc = 0x1C21, 0x26AD
    prt = sw(PASS_RUSH_TIME)
    if prt < 0xE:
        comp = i16(comp - i16((0xE - prt) * 0x2BC))
    c = curve(mem, rng, 2)
    bonus = _type_bonus(mem, rng, 3)                     # RNG 046C:5398/046C:53A8
    k = rng.random_n(2) + 2                              # RNG 046C:53C4
    y = i16(max(k, i16(c - 0x10)) + bonus)
    a = b = 0
    ytg = sw(YARDS_TO_GOAL_AT_SNAP)
    if ytg < 0xF:
        y = cdiv(y, 2)
        b = i16((0xF - ytg) * 0x32)
        a = i16(-(b * 2))
    comp = i16(a + comp)
    inc = i16(b + inc + a)
    r = rng.rand10000()                                  # RNG 046C:5437
    y = _throw(mem, rng, y, comp, inc, r)
    if sw(PASS_RESULT) == 0:
        lateral = sw(_rec(sw(BALL_CARRIER)) + 4)
        if lateral == 0 or lateral == 0x64:
            _sideline_out_of_bounds(mem, rng, 0x1771, 0xDAD)  # RNG 046C:54DE
    return y


def pass_type2(mem, rng):
    """046C:550E."""
    sw = mem.sw
    comp, inc = 0x200F, 0x262C
    c = curve(mem, rng, 1)
    if c < -5:
        c = -5
    if c > 3:
        k = rng.random_n(2) + 2                          # RNG 046C:554C
        c = max(k, c - 3)
    mult = 5
    dpi = sw(DEF_PLAY_INDEX)
    ytg = sw(YARDS_TO_GOAL_AT_SNAP)
    if (mem.sw(PLAY_101) <= dpi <= mem.sw(PLAY_106)) or ytg < 0xF:
        mult = 3
    bonus = _type_bonus(mem, rng, mult)                  # RNG 046C:55BD/046C:55CD
    skill = 0
    for i in range(0xB):
        rc = _rec(i)
        if sw(rc) == 1:
            s = sw(rc + 6)
            if s < 0x3E:
                s = 0x3E
            if s < 0x48:
                skill = i16((s - 0x48) * 0x32 + skill)
    a = b = goal = 0
    if ytg < 0xF:
        if c > 0:
            goal = -3
        b = i16((0xF - ytg) * 0x32)
        a = i16(-(b * 2))
        if ytg < 0xA:
            a = i16(a * 2)
            b = i16(b * 2)
    comp = i16(a + comp + skill)
    inc = i16(b + inc + a)
    y = i16(bonus + c + goal)
    r = rng.rand10000()                                  # RNG 046C:56CB
    y = _throw(mem, rng, y, comp, inc, r)
    if sw(PASS_RESULT) == 0 and y > 7:
        _sideline_out_of_bounds(mem, rng, 0x1771, 0xDAD)  # RNG 046C:574B
    return y


def pass_target(mem, rng, y):
    """046C:577B: on a completion or an interception the receiver whose route ends
    nearest to y (within 4 yards past it); without one the play becomes a throw on the
    run. Sets ball_carrier, catch_depth and yards_after_catch, then the tackler. On an
    incomplete pass the deepest receiver (the original's 70% coin is the address of
    rand10000 too, DS:410A: always the later one)."""
    w, sw = mem.set_w, mem.sw
    pr = sw(PASS_RESULT)
    if pr in (0, 2):
        best = 0x270F
        for c in range(0xB):
            rc = _rec(c)
            status, route = sw(rc), sw(rc + 0xF)
            if status != 1:
                continue
            start = i16(route - 4)
            if y < start:
                continue
            d = i16(y - start)
            if d < best or (best < 4 and 4 <= d <= 8):
                best = d
                w(BALL_CARRIER, c)
                w(CATCH_DEPTH, route)
            elif d == best:
                if rng.rand10000() < 0x1389:             # RNG 046C:5844
                    w(BALL_CARRIER, c)
                    w(CATCH_DEPTH, route)
        best = -0xC9
        if sw(BALL_CARRIER) == -1:
            w(PLAY_KIND, 6)
            for c in range(0xB):
                rc = _rec(c)
                status, route = sw(rc), sw(rc + 0xF)
                if status != 1:
                    continue
                d = i16(y - i16(route - 0xB))
                if d > best:
                    best = d
                    w(BALL_CARRIER, c)
                    w(CATCH_DEPTH, route)
                elif d == best:
                    if rng.rand10000() < 0x1389:         # RNG 046C:5903
                        w(BALL_CARRIER, c)
                        w(CATCH_DEPTH, route)
            if best < 0 and sw(PASS_RESULT) == 0:
                w(PASS_RESULT, 1)
        cd = sw(CATCH_DEPTH)
        if cd > y and y > 8:
            if i16(cd - y) > 4:
                w(CATCH_DEPTH, cd - 4)
            else:
                w(CATCH_DEPTH, y + 1)
        if sw(PASS_RESULT) == 2:
            w(YARDS_AFTER_CATCH, 0)
        else:
            w(YARDS_AFTER_CATCH, y - sw(CATCH_DEPTH))
    else:
        best = -0xC9
        for c in range(0xB):
            rc = _rec(c)
            if sw(rc) != 1:
                continue
            route = sw(rc + 0xF)
            if route > best:
                if sw(BALL_CARRIER) > -1:
                    if mem.sw(RAND10000_PTR_B) < 0x1B59:
                        best = route
                        w(BALL_CARRIER, c)
                else:
                    best = route
                    w(BALL_CARRIER, c)
        w(CATCH_DEPTH, best)
        w(YARDS_AFTER_CATCH, 0)
    pass_tackler(mem, rng, y)


def pass_tackler(mem, rng, y):
    """046C:5A30: the covering defender, else the nearest defender at the level the
    receiver reached (y is not used: the level comes from yards_after_catch)."""
    w, sw = mem.set_w, mem.sw
    rc = _rec(sw(BALL_CARRIER))
    level0 = sw(rc + 2)
    lateral = sw(rc + 4)
    cover = mem.sb(rc + 0xE)
    yac = sw(YARDS_AFTER_CATCH)
    level = level0
    if yac > 0x1E:
        level += 2
    elif yac > 0xA:
        level += 1
    elif yac < -5:
        level -= 1
    level = max(min(level, 4), 0)
    best = 0xC9
    if level == level0 and cover > -1:
        w(TACKLER, cover + 0xB)
        best = 0
    if sw(TACKLER) == -1:
        w(TACKLER, 0x15)
        for i in range(0xB):
            if sw(_dp(i) + 2) != level:
                continue
            d = _abs16(sw(_dp(i) + 4) - lateral)
            if d < best:
                w(TACKLER, i + 0xB)
                best = d
            elif d == best:
                if rng.rand10000() < 0x1389:
                    w(TACKLER, i + 0xB)
    if best > 0x14 and cover > -1:
        w(TACKLER, cover + 0xB)
        best = 0
    if best > 0x14:
        low = max(i16(level0 - 2), -1)
        lv = 4
        while lv > low:
            gap = i16(lv - level)
            gap = cdiv(gap, 2) if gap > 0 else i16(-gap)
            for i in range(0xB):
                if sw(_dp(i) + 2) != lv:
                    continue
                dd = sw(_dp(i) + 4)
                if level == 0:
                    d = i16(_abs16(dd - lateral) + gap * 0xA)
                else:
                    d = i16(_abs16(dd - 0x32) + gap * 0xA)
                if d < best:
                    w(TACKLER, i + 0xB)
                    best = d
                elif d == best:
                    if rng.rand10000() < 0x1389:         # RNG 046C:5D1A
                        w(TACKLER, i + 0xB)
            lv -= 1


# ================================================================== returns

def int_return(mem, rng):
    """046C:5D3E: interception return; 101 (-> 110) means a touchdown."""
    w, sw = mem.set_w, mem.sw
    w(PLAY_KIND, 0x14)
    t = (0x7D1, 0x109B, 0x1771, 0x21C, 0x9C5)
    rc = _rec(sw(BALL_CARRIER))
    level, lateral = sw(rc + 2), sw(rc + 4)
    if (lateral == 0 or lateral == 0x64) and level == 1:
        t = (0xFA1, 0x186B, 0x1B59, 0x684, 0xD06)
    thrower = sw(BALL_CARRIER)
    w(BALL_CARRIER, sw(RECOVERED_BY))
    w(TACKLER, thrower)
    r = rng.rand10000()                                  # RNG 046C:5DF5
    pd = sw(PASS_DEPTH)
    if pd < 0:
        y = rng.random_n(0xB)                            # RNG 046C:5E09
    elif pd < 6:
        if r < t[0]:
            y = 0x65
        elif r < t[1]:
            y = 0
        elif r < t[2]:
            y = pd
        else:
            y = rng.random_n(0xA) + pd + 1               # RNG 046C:5E53
    elif pd < 0xB:
        if r < t[3]:
            y = 0x65
        elif r < t[4]:
            y = 0
        else:
            y = rng.random_n(0xD) + 1                    # RNG 046C:5E90
    elif pd < 0x1A:
        y = curve(mem, rng, 0x12)
    else:
        y = curve(mem, rng, 0x13)
    if y >= 0x65:
        y = 0x6E
    return y


def fumble_return(mem, rng):
    """046C:5ED5: when the other side recovered, the recoverer carries."""
    w, sw = mem.set_w, mem.sw
    w(PLAY_KIND, 0x15)
    bc, rb = sw(BALL_CARRIER), sw(RECOVERED_BY)
    if (bc < 0xB and rb > 0xA) or (bc > 0xA and rb < 0xB):
        w(BALL_CARRIER, rb)
        w(TACKLER, bc)
    if rng.rand10000() < 0x204D:                         # RNG 046C:5F1F
        return 0
    return rng.random_n(5) + 1                           # RNG 046C:5F39
