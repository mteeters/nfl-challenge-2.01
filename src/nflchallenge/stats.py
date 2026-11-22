"""The statistics of a snap (root segment 010E): team totals and the per-player tables.

    stats_update      010E:19DA   the snap's flags into the team statistics
    clip_yards        010E:1E8F   yardage of a play with an accepted penalty
    individual_stats  010E:1ED6   rushers, passers, receivers, sacks, interceptions,
                                  punt / kick returners, kickers
    player_of_slot    010E:3215   a lineup slot's player number and position

Team statistics (DS:57C0 team 1, DS:5796 team 2, 21 words):
    +00 first downs rushing  +02 passing  +04 by penalty  +06 3rd-down attempts
    +08 conversions  +0A rushes  +0C rushing yards  +0E pass attempts  +10 completions
    +12 interceptions thrown  +14 passing yards  +16 sacked  +18 yards lost
    +1A punts  +1C punt yards  +1E return yards  +20 penalties  +22 penalty yards
    +24 fumbles  +26 fumbles lost  +28 time of possession (seconds)
"""
from . import report as rp
from .loaders import TEAM1, TEAM2
from .rng import to_int16

STATS_TEAM1, STATS_TEAM2 = 0x57C0, 0x5796
OFFENSE = 0x57EC
DOWN = 0x672F
PEN_ACCEPTED, PEN_YARDS = 0x3CCE, 0x3CD0
PEN_AGAINST = 0x3CBE
PEN_DOWN_FLAG = 0x3CBA
FIRST_DOWN_PEN = 0x3CC0
RUSH, RUSH_YARDS = 0x3CC2, 0x3CC4
PASS_ATT, COMPLETION, INTERCEPTION, PASS_YARDS = 0x3CC6, 0x3CE4, 0x3CE6, 0x3CE8
SACK, SACK_YARDS = 0x3CEA, 0x3CEC
PUNT, PUNT_YARDS, RETURN_YARDS = 0x3CC8, 0x3CCA, 0x3CCC
FUMBLE_OFF, FUMBLE_LOST_OFF, FUMBLE_DEF, FUMBLE_LOST_DEF = 0x3CEE, 0x3CF0, 0x3CF2, 0x3CF4
XP_ATT, XP_GOOD, FG_ATT, FG_GOOD, FG_DIST = 0x3CD2, 0x3CD4, 0x3CD6, 0x3CD8, 0x3CDA
PRE_DOWN, PRE_CALL, PRE_OFFENSE = 0x5BF8, 0x5BEC, 0x5BEE
PEN_SPOT_YARDS = 0x5C2C

# per-player tables: (team 1 table, team 2 table, team 1 count, team 2 count, record
# size, most records), chosen by the snap's offense (DS:5C4C)
RUSHERS = (0x5844, 0x57F0, 0x3C7E, 0x3C7C, 7, 0xC)
PASSERS = (0x58CE, 0x5898, 0x3C82, 0x3C80, 9, 6)
RECEIVERS = (0x5990, 0x5904, 0x3C86, 0x3C84, 7, 0x14)
SACKERS = (0x5A8C, 0x5AB0, 0x3C8C, 0x3C8E, 3, 0xC)
INTERCEPTORS = (0x5A1C, 0x5A54, 0x3C88, 0x3C8A, 7, 8)
PUNT_RETURNERS = (0x5AD4, 0x5AFE, 0x3C90, 0x3C92, 7, 6)
KICK_RETURNERS = (0x5B28, 0x5B52, 0x3C94, 0x3C96, 7, 6)
KICKERS = (0x5BAC, 0x5B7C, 0x3C9A, 0x3C98, 8, 6)


def _abs(v):
    return to_int16(v if v > 0 else -v)


def clip_yards(mem, n):
    """010E:1E8F: a gain on a play with an accepted penalty counts at most the penalty's
    spot yards (none when those are negative)."""
    if n <= 0:
        return n
    cap = mem.sw(PEN_SPOT_YARDS)
    if cap < 0:
        cap = 0
    return n if cap > n else cap


def _add(mem, addr, n):
    mem.set_w(addr, mem.sw(addr) + n)


def stats_update(e):
    """010E:19DA."""
    mem = e.mem
    w = mem.set_w
    sw = mem.sw
    if sw(PEN_ACCEPTED) > 0:
        a, b = (STATS_TEAM1, STATS_TEAM2) if sw(PEN_AGAINST) == 1 else (STATS_TEAM2, STATS_TEAM1)
        _add(mem, a + 0x20, sw(PEN_ACCEPTED))
        if sw(rp.PENALTY_PENDING) in (0x29, 0x12):
            w(PEN_YARDS, sw(PEN_SPOT_YARDS))
        _add(mem, a + 0x22, _abs(sw(PEN_YARDS)))
        _add(mem, b + 4, sw(FIRST_DOWN_PEN))
        if sw(rp.PENALTY_PENDING) > 0x5A:
            _add(mem, b + 0x20, sw(PEN_ACCEPTED))
        if sw(PEN_DOWN_FLAG) == 0:
            return
        o, d = (STATS_TEAM1, STATS_TEAM2) if sw(PRE_OFFENSE) == 1 else (STATS_TEAM2, STATS_TEAM1)
        _add(mem, o + 0xA, sw(RUSH))
        _add(mem, o + 0xC, clip_yards(mem, sw(RUSH_YARDS)))
        _add(mem, o + 0xE, sw(PASS_ATT))
        _add(mem, o + 0x10, sw(COMPLETION))
        _add(mem, o + 0x12, sw(INTERCEPTION))
        _add(mem, o + 0x14, clip_yards(mem, sw(PASS_YARDS)))
        _add(mem, o + 0x16, sw(SACK))
        _add(mem, o + 0x18, _abs(sw(SACK_YARDS)))
        _add(mem, o + 0x1A, sw(PUNT))
        _add(mem, o + 0x1C, sw(PUNT_YARDS))
        _add(mem, d + 0x1E, clip_yards(mem, sw(RETURN_YARDS)))
        if sw(FIRST_DOWN_PEN) == 0:
            if sw(PRE_DOWN) == 3 and sw(PRE_CALL) in (1, 2):
                _add(mem, o + 6, 1)
                if sw(DOWN) == 1 and sw(PRE_OFFENSE) == sw(OFFENSE):
                    _add(mem, o + 8, 1)
            if sw(DOWN) == 1 and sw(PRE_OFFENSE) == sw(OFFENSE):
                if sw(PRE_CALL) == 1:
                    _add(mem, o, 1)
                elif sw(PRE_CALL) == 2:
                    _add(mem, o + 2, 1)
        individual_stats(e)
        return
    o, d = (STATS_TEAM1, STATS_TEAM2) if sw(PRE_OFFENSE) == 1 else (STATS_TEAM2, STATS_TEAM1)
    _add(mem, o + 0xA, sw(RUSH))
    _add(mem, o + 0xC, sw(RUSH_YARDS))
    _add(mem, o + 0xE, sw(PASS_ATT))
    _add(mem, o + 0x10, sw(COMPLETION))
    _add(mem, o + 0x12, sw(INTERCEPTION))
    _add(mem, o + 0x14, sw(PASS_YARDS))
    _add(mem, o + 0x16, sw(SACK))
    _add(mem, o + 0x18, _abs(sw(SACK_YARDS)))
    _add(mem, o + 0x1A, sw(PUNT))
    _add(mem, o + 0x1C, sw(PUNT_YARDS))
    _add(mem, d + 0x1E, sw(RETURN_YARDS))
    _add(mem, o + 0x24, sw(FUMBLE_OFF))
    _add(mem, o + 0x26, sw(FUMBLE_LOST_OFF))
    _add(mem, d + 0x24, sw(FUMBLE_DEF))
    _add(mem, d + 0x26, sw(FUMBLE_LOST_DEF))
    converted = sw(PRE_OFFENSE) == sw(OFFENSE) and (sw(DOWN) == 1 or sw(rp.IS_TOUCHDOWN) != 0)
    if sw(PRE_DOWN) == 3 and sw(PRE_CALL) in (1, 2):
        _add(mem, o + 6, 1)
        if converted:
            _add(mem, o + 8, 1)
    if converted:
        if sw(PRE_CALL) == 1:
            _add(mem, o, 1)
        elif sw(PRE_CALL) == 2:
            _add(mem, o + 2, 1)
    individual_stats(e)


def player_of_slot(mem, slot, team):
    """010E:3215: (number, position) of the player in a lineup slot; (-1, 0) outside."""
    if slot < 0 or slot > 0x15:
        return -1, 0
    t = TEAM1 if team == 1 else TEAM2
    s = slot - 0xB if slot > 0xA else slot
    p = t + 2 + to_int16(mem.sb(t + 0x303 + s) * 0xF)
    return mem.sb(p), mem.sb(p + 1)


def individual_stats(e):
    """010E:1ED6."""
    mem = e.mem
    sw = mem.sw
    team = sw(rp.SLOT_TEAM_OFF)
    td = 1 if sw(rp.IS_TOUCHDOWN) != 0 else 0
    pc = sw(rp.POSSESSION_CHANGED)
    if sw(PEN_ACCEPTED) > 0 and sw(PEN_DOWN_FLAG) != 0:
        mem.set_w(RUSH_YARDS, clip_yards(mem, sw(RUSH_YARDS)))
        mem.set_w(PASS_YARDS, clip_yards(mem, sw(PASS_YARDS)))
        mem.set_w(RETURN_YARDS, clip_yards(mem, sw(RETURN_YARDS)))
    off, dfn = sw(rp.SLOT_TEAM_OFF), sw(rp.SLOT_TEAM_DEF)

    def find(table, slot, owner, init):
        t1, t2, c1, c2, size, most = table
        base, count = (t1, c1) if team == 1 else (t2, c2)
        number, pos = player_of_slot(mem, slot, owner)
        for k in range(sw(count)):
            if mem.sb(base + k * size) == number:
                return base + k * size
        if sw(count) >= most:
            return None
        r = base + sw(count) * size
        mem.set_b(r, number)
        mem.set_b(r + 1, pos)
        for off_, n in init:
            if n == 1:
                mem.set_b(r + off_, 0)
            else:
                mem.set_w(r + off_, 0)
        mem.set_w(count, sw(count) + 1)
        return r

    def addb(a, n):
        mem.set_b(a, mem.sb(a) + n)

    def maxb(a, n):
        if mem.sb(a) < n:
            mem.set_b(a, n)

    if sw(rp.SLOT_RUSHER) > -1:
        r = find(RUSHERS, sw(rp.SLOT_RUSHER), off, ((2, 1), (3, 2), (5, 1), (6, 1)))
        if r is not None:
            addb(r + 2, sw(RUSH))
            _add(mem, r + 3, sw(RUSH_YARDS))
            maxb(r + 5, sw(RUSH_YARDS))
            if pc == 0:
                addb(r + 6, td)
    if sw(rp.SLOT_PASSER) > -1:
        r = find(PASSERS, sw(rp.SLOT_PASSER), off, ((2, 1), (3, 1), (4, 2), (6, 1), (7, 1), (8, 1)))
        if r is not None:
            addb(r + 2, sw(PASS_ATT))
            addb(r + 3, sw(COMPLETION))
            _add(mem, r + 4, sw(PASS_YARDS))
            if pc == 0:
                addb(r + 6, td)
            addb(r + 7, sw(INTERCEPTION))
            maxb(r + 8, sw(PASS_YARDS))
    if sw(rp.SLOT_RECEIVER) > -1:
        r = find(RECEIVERS, sw(rp.SLOT_RECEIVER), off, ((2, 1), (3, 2), (5, 1), (6, 1)))
        if r is not None:
            addb(r + 2, sw(COMPLETION))
            _add(mem, r + 3, sw(PASS_YARDS))
            maxb(r + 5, sw(PASS_YARDS))
            if pc == 0:
                addb(r + 6, td)
    if sw(rp.SLOT_SACKER) > -1:
        r = find(SACKERS, sw(rp.SLOT_SACKER), dfn, ((2, 1),))
        if r is not None:
            addb(r + 2, 1)
    if sw(rp.SLOT_INTERCEPTOR) > -1:
        r = find(INTERCEPTORS, sw(rp.SLOT_INTERCEPTOR), dfn, ((2, 1), (3, 2), (5, 1), (6, 1)))
        if r is not None:
            addb(r + 2, sw(INTERCEPTION))
            _add(mem, r + 3, sw(RETURN_YARDS))
            maxb(r + 5, sw(RETURN_YARDS))
            if pc != 0:
                addb(r + 6, td)
    for slot_addr, table in ((rp.SLOT_A, PUNT_RETURNERS), (rp.SLOT_B, KICK_RETURNERS)):
        if sw(slot_addr) > -1:
            r = find(table, sw(slot_addr), dfn, ((2, 1), (3, 2), (5, 1), (6, 1)))
            if r is not None:
                addb(r + 2, 1)
                _add(mem, r + 3, sw(RETURN_YARDS))
                maxb(r + 5, sw(RETURN_YARDS))
                if pc == 0:
                    addb(r + 6, td)
    if sw(rp.SLOT_C) > -1:
        r = find(KICKERS, sw(rp.SLOT_C), off, ((2, 1), (3, 1), (4, 1), (5, 1), (6, 2)))
        if r is not None:
            addb(r + 2, sw(XP_ATT))
            addb(r + 3, sw(XP_GOOD))
            addb(r + 4, sw(FG_ATT))
            addb(r + 5, sw(FG_GOOD))
            if sw(r + 6) < sw(FG_DIST):
                mem.set_w(r + 6, sw(FG_DIST))
