"""After the snap (root 010E:32C3 and what it calls): injuries and injured players' returns.

    after_play        010E:32C3   an injury on the play, else the players due back
    injury_sub        010E:3315   the injured player out, the window, the substitution
    injury_returns    120E:04A4   players whose return time has passed come back

The injury list (DS:8601 per team: count; DS:85B1 player, DS:85D9 return time in game
seconds, DS:8605 depth-chart position, 10 entries of each per team) and the roster screen
(overlay 0, nflchallenge.roster) do the rest. A team's index in these tables is 0 for
team 1 and 1 for team 2; a "side" (roster.side_of) is the half of the screen its roster
shows on.
"""
from . import fieldview as fv
from . import report as rp
from . import roster
from .gametime import clock_left_sec
from .loaders import TEAM1, TEAM2
from .report import NotPorted
from .rng import to_int16
from .situation import game_elapsed_sec

INJURY_PENDING = 0x5C6E        # the play injured someone: slot, ?, length below
INJURY_SLOT, INJURY_LENGTH = 0x5C70, 0x5C74
INJ_COUNT, INJ_PLAYER, INJ_RETURN, INJ_POSITION = 0x8601, 0x85B1, 0x85D9, 0x8605
SUB_PENDING = 0x4542           # word per team index: an injury window is waiting
ROSTER_SIZE = 0x4512           # roster size of the team being looked at
ROSTER_SIZE1, ROSTER_SIZE2 = 0x4514, 0x4516
SIDE_TEAM1, SIDE_TEAM2 = 0x83CD, 0x83FE    # -1: that team's roster is on the left half
PLAY_CLOCK_ON = 0x66FD
STRIP_DIRTY = 0x411A
SHOW_OFF_PLAY, SHOW_DEF_PLAY = 0x68F3, 0x68F5
PRE_DEFENSE = 0x5BF0           # the defense before the snap


def team_index(team_off):
    return 0 if team_off == TEAM1 else 1


def depth_slot(mem, team_off, player):
    """120E:0424: the highest depth-chart entry 0-29 holding the player, or -1."""
    for k in range(0x1D, -1, -1):
        if mem.sb(team_off + 0x2E1 + k) == player:
            return k
    return -1


def kick_slot(mem, team_off, player):
    """120E:0464: the highest kicking-team entry 30-33 holding the player, or -1."""
    for k in range(0x21, 0x1D, -1):
        if mem.sb(team_off + 0x2E1 + k) == player:
            return k
    return -1


def is_injured(mem, index, player):
    """120E:02F3: the player is on the team's injury list."""
    for k in range(mem.sw(INJ_COUNT + index * 2)):
        if mem.sw(INJ_PLAYER + index * 0x14 + k * 2) == player:
            return 1
    return 0


def position_of(mem, team_off, player):
    """115C:07AF: the player's position code."""
    return mem.sb(team_off + 2 + to_int16(player * 0xF) + 1)


# 120E:015B: the next position to look in for a substitute. For each position: the
# number of choices, and per choice (the counter's value) the position, None = itself.
_NEXT = {0: (2, {1: 1}), 1: (1, {}), 2: (3, {1: 3, 2: 4}), 3: (3, {1: 2, 2: 4}),
         4: (3, {1: 3, 2: 2}), 5: (1, {}), 6: (1, {}), 7: (2, {1: 8}), 8: (2, {1: 7}),
         9: (1, {}), 10: (1, {})}


def next_position(pos, c, leftover=None):
    """120E:015B: (the position to try for a player of position pos by the counter c,
    the counter advanced modulo the number of choices).

    For a position without choices (13, "special teams only", from 1A6D:1B30) the
    original divides by its local count, which it never sets: the word left in that
    stack slot by the previous call. The only caller that gets there (injury_apply)
    passes that word as leftover."""
    out = pos
    if pos == 11:
        out = {0: 3, 1: 8, 2: 4}.get(c, 2)
        n = 4
    elif pos in _NEXT:
        n, choice = _NEXT[pos]
        out = choice.get(c, pos)
    elif leftover is not None:
        n = leftover
    else:
        raise NotPorted('next_position: position code %d (divides by an unset local)' % pos)
    return out, to_int16(c_mod(to_int16(c + 1), n))


def c_mod(a, n):
    """C's % on ints (the sign of the dividend)."""
    r = abs(a) % n
    return r if a >= 0 else -r


def has_substitute(mem, team_off, player):
    """120E:000C: 1 if no substitute can be found (or the list is full, or a window is
    waiting), 0 if a healthy player of a suitable position is not in the depth chart."""
    index = team_index(team_off)
    mem.set_w(ROSTER_SIZE, mem.sw(ROSTER_SIZE1 if index == 0 else ROSTER_SIZE2))
    if mem.sw(INJ_COUNT + index * 2) == 0xA:
        return 1
    if mem.sw(SUB_PENDING + index * 2) != 0:
        return 1
    pos, counter = next_position(position_of(mem, team_off, player), 0)
    while True:
        for k in range(mem.sw(ROSTER_SIZE)):
            if k == player:
                continue
            if mem.sb(team_off + 2 + k * 0xF + 1) != pos:
                continue
            if is_injured(mem, index, k) != 0:
                continue
            if depth_slot(mem, team_off, k) != -1:
                continue
            return 0
        pos, counter = next_position(pos, counter)
        if counter == 0:
            return 1


def after_play(e):
    """010E:32C3."""
    mem = e.mem
    if mem.sw(rp.IS_TOUCHDOWN) != 0 or mem.sw(rp.IS_SAFETY) != 0 or clock_left_sec(mem) < 3:
        mem.set_w(INJURY_PENDING, 0)
        return
    if mem.sw(INJURY_PENDING) != 0:
        injury_sub(e, mem.sw(INJURY_SLOT), mem.sw(INJURY_LENGTH))
    else:
        injury_returns(e)


def injury_sub(e, slot, length):
    """010E:3315: the player in the lineup slot is hurt for length (minutes; above 10 the
    rest of the half, above 30 the game)."""
    mem = e.mem
    team = mem.sw(PRE_DEFENSE) if slot > 0xA else mem.sw(rp.PRE_OFFENSE)
    team_off = TEAM1 if team == 1 else TEAM2
    rp.player_text(mem, slot, team)
    if mem.sw(rp.PL_INDEX) < 0 or mem.sw(rp.PL_POSCODE) < 0:
        return
    player = mem.sw(rp.PL_INDEX)
    if has_substitute(mem, team_off, player) != 0:
        return
    mem.set_w(rp.CLOCK_RUNNING, 0)
    mem.set_w(PLAY_CLOCK_ON, 0)
    roster.sound(mem, 120, 5)                            # 130A:07E6
    mem.set_w(STRIP_DIRTY, 1)
    roster.injury_apply(e, team_off, player, length, 1)
    roster.injury_window(e, team, mem.cstr(rp.PL_NUMBER), mem.cstr(rp.PL_POS))


def injury_returns(e):
    """120E:04A4: per team (unless an injury window is waiting), every player whose
    return time has passed."""
    mem = e.mem
    now = game_elapsed_sec(mem)
    for index in range(2):
        if mem.sw(SUB_PENDING + index * 2) != 0:
            continue
        k = 0
        while mem.sw(INJ_COUNT + index * 2) > k:
            if mem.sw(INJ_RETURN + index * 0x14 + k * 2) <= now:
                roster.player_returns(e, index, k, now)
                k -= 1
            k += 1


def close_roster_window(e, team_off):
    """120E:039B: close the team's roster window; redraw the coach's menu when the
    team's play window is shown."""
    mem = e.mem
    team = mem.sw(team_off)
    was = 0
    if roster.window_is_open(mem, team + 0x4B):
        roster.window_close(e, team + 0x4B)
        was = 1
    if ((team == mem.sw(fv.OFFENSE) and mem.sw(SHOW_OFF_PLAY) != 0)
            or (team == mem.sw(fv.DEFENSE) and mem.sw(SHOW_DEF_PLAY) != 0)) and was:
        raise NotPorted('the coach menu (120E:0587)')
