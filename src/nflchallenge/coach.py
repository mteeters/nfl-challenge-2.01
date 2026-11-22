"""The play selection before a snap (root 0CB9:0008 and what it calls): the play-call
windows, the select loop with the game and play clocks, the computer coaches' choices,
their timeouts, and the computer's injury substitutions on the roster screen.

    select_plays       0CB9:0008   by situation: kickoff, scrimmage, fourth down, kicks
    select_scrimmage   0CB9:0441   offense and defense: a category, then a play
    select_loop        0E39:057B   until a key: tick the clocks, let the computers think
    coach_think        0FAC:000F   a computer coach's state machine (category, then play,
                                   each when the play clock is low enough)
    coach_offense      0FAC:03ED   the offense's choice of categories
    coach_defense      0FAC:0DB7   the defense's
    coach_pick_play    0CB9:13FD   a weighted draw among the categories, then the play
    tick_play_clock    0AAB:0905   one second of the play clock per DOS second
    tick_game_clock    0AAB:0793   one second of the game clock per DOS second
    computer_sub       1A6D:53C9   the computer replaces an injured player

The "keys" of the selection: positive for the offense, negative for the defense; a
category (1-6 offense, 1-4 defense), then a play in it; 999 / 888 the roster screen;
0x309 the play clock ran out. A computer coach returns the same keys a human types.
No key is pressed in the computer-against-computer games the port follows, so every path
that needs one raises report.NotPorted.
"""
from . import overlays as _overlays
from . import fieldview as fv
from . import field
from . import gametime
from . import report as rp
from . import roster
from . import specials as sp
from .curves import curve
from .lineup import PLAY_COUNT, PLAY_DIR
from .loaders import TEAM1, TEAM2
from .report import NotPorted
from .rng import to_int16
from .screen import itoa
from .situation import end_of_half, time_left

# the selection state
OFF_NAME, DEF_NAME = 0x68B5, 0x68B9        # far pointers to the team names
OFF_COLOR, DEF_COLOR = 0x68BF, 0x68BD
OFF_LEFT = 0x68C1                          # the offense's windows are on the left
DIR_OFF, DIR_DEF = 0x68C3, 0x68C5
KICK_SELECT = 0x41CF
OFF_STATE, DEF_STATE = 0x68C7, 0x68C9      # 10 category, 11 play, 12 chosen
WAS_RUNNING = 0x68CB
SCRIM_ARGS = 0x68CD                        # 0441's two arguments
SEL1, SEL2 = 0x6895, 0x6897                # team 1's / team 2's highlighted entry
DONE1, DONE2 = 0x6899, 0x689B              # team 1's / team 2's choice is made
IN_PLAY = rp.IN_PLAY                       # 0x41B5: 1 while selecting
TIME_UP = 0x41D1
QUIT, GAME_OVER, GAME_OVER2 = 0x41BF, 0x45CB, 0x3C9C
CALLWIN1, CALLWIN2 = roster.CALLWIN1, roster.CALLWIN2
BLANK16 = 0x41A9                           # far pointer to 16 blanks
LABELS_FAST = roster.LABELS_FAST
WIN_TABLE, OFF_WINS, DEF_WINS = roster.WIN_TABLE, roster.OFF_WINS, roster.DEF_WINS
OFF_PLAY_ROW, DEF_PLAY_ROW = 0x4134, 0x413C
OFF_PLAY_IDX, DEF_PLAY_IDX = 0x6779, 0x677B
LAST_OFF1, LAST_OFF2, LAST_DEF1, LAST_DEF2 = 0x678F, 0x6791, 0x677D, 0x677F
DEF_PLAYS_N = 0x678B
OFFENSE_SELECTED, DEFENSE_SELECTED = 0x0516, 0x0527

# clocks
PLAY_CLOCK, PLAY_CLOCK_MARK, PLAY_CLOCK_SEC = 0x6715, 0x6725, 0x6711
GAME_CLOCK_SEC = 0x6713
DOS_HOURS, DOS_MINUTES, DOS_SECONDS = 0x6701, 0x670F, 0x670B
SHOWN_HOURS, SHOWN_MINUTES = 0x6703, 0x6705
SHOW_TIME = 0x41D7
PLAY_CLOCK_OFF = 0x41C9
PLAY_CLOCK_ON, CLOCK_RUNNING = 0x66FD, 0x66FF
TIMEOUT_UP = 0x3C76                        # a timeout or the two-minute warning is up
NO_TIME_CHECK = 0x3C78
KICK_TIME = 0x5C24
TWO_MINUTE = 0x6721
PAUSE_FOR_KEY = 0x41D5                     # wait for a key at timeouts (human coaches)
HUMAN_LIMIT_OFF, HUMAN_LIMIT_DEF = 0x4128, 0x412A
TIMEOUTS1, TIMEOUTS2 = 0x5BDC, 0x5BDE
SCORE1, SCORE2 = 0x4122, 0x4124
COACH1, COACH2 = roster.COACH1, roster.COACH2
SUB_OFF, SUB_DEF = roster.SUB_OFF, roster.SUB_DEF
SUB_OFF_SHOWN, SUB_DEF_SHOWN = roster.SUB_OFF_SHOWN, roster.SUB_DEF_SHOWN
SHOW_OFF_PLAY, SHOW_DEF_PLAY = 0x68F3, 0x68F5
REPLAY_ALLOWED = roster.REPLAY_ALLOWED
OPT_FAST, OPT_NO_DELAY = roster.OPT_FAST, roster.OPT_NO_DELAY
GRAPHICS_ON = rp.GRAPHICS_ON
KEY_FLAGS = (0x41B7, 0x41B9, 0x41BB, 0x41BD)
ROSTER_WIN1, ROSTER_WIN2 = 0x41E3, 0x41E5
TIMEOUT_ROW, TIMEOUT_COL1, TIMEOUT_COL2 = 0xAE1C, 0xAE1E, 0xAE20

# the coaches' view of the situation (0FAC:000F)
C_SCORE_OFF, C_SCORE_DEF = 0x42F8, 0x42FE
C_TO_OFF, C_TO_DEF = 0x6B3B, 0x6B3D
C_TO_GOAL, C_TO_GAIN = 0x6B45, 0x6B47
C_DOWN, C_DIST = 0x6B4B, 0x6B49
C_PLAY_CLOCK, C_RUNNING, C_END_HALF = 0x6B51, 0x6B41, 0x6B3F
C_TIME_LEFT, C_HALF_LEFT = 0x6B4D, 0x6B4F
C_ADV_OFF, C_ADV_DEF = 0x6B5D, 0x6B5F
C_SEL, C_DONE, C_STYLE = 0x6B55, 0x6B57, 0x6B53
C_MODE_OFF, C_MODE_DEF = 0x6B59, 0x6B5B
C_PASS_OK = 0x6B43
DIST_TABLE = 0x42E7                        # per down: 3 yards-to-gain limits (bytes)
STYLE1_OFF, STYLE2_OFF, STYLE1_DEF, STYLE2_DEF = 0x8499, 0x849B, 0x849D, 0x849F
ADVANCED1, ADVANCED2 = 0x44A0, 0x44A2      # coach level: 0 Normal, 1 Advance (setup screen, /A)
CLOCK_MODE1, CLOCK_MODE2 = 0x421B, 0x421D
OFF_PENDING, OFF_CAT, OFF_PLAY = 0x42F0, 0x42F6, 0x42F4
DEF_PENDING, DEF_CAT, DEF_PLAY = 0x42F2, 0x42FC, 0x42FA
SCOUT1, SCOUT2 = 0x6AF1, 0x6B12
SCOUT_DOWN = rp.SCOUT_DOWN                 # 0x68FB (byte)
SCOUT_ON = 0x44A4
OFF_CATS, OFF_LISTS = 0x4283, 0x421F       # category by style / distance / down; lists
DEF_CATS, DEF_LISTS = 0x42CF, 0x42A7
CAT_WEIGHTS = 0x689D
LAST_OFF_CAT = 0x6781


def _team_off(team):
    return TEAM1 if team == 1 else TEAM2


def _dsptr(mem, off):
    return (mem.dseg << 16) | off


def team_name_ptr(mem, team):
    """12CA:0042 as a far pointer."""
    return _dsptr(mem, rp.TEAM_NAME1 if team == 1 else rp.TEAM_NAME2)


def get_score(mem, team):
    """0C5F:0182."""
    return mem.sw(SCORE1 if team == 1 else SCORE2)


def timeouts_left(mem, team):
    """0031:0C66."""
    return mem.sw(TIMEOUTS1 if team == 1 else TIMEOUTS2)


def window_left(mem, kind):
    """0CB9:0DEF: the offense's (0x63) or defense's (0x64) windows are on the left."""
    team = mem.sw(fv.OFFENSE) if kind == 0x63 else mem.sw(fv.DEFENSE)
    if team == 1 and mem.sw(roster.SIDE_TEAM1) == -1:
        return 1
    if team == 2 and mem.sw(roster.SIDE_TEAM2) == -1:
        return 1
    return 0


def set_highlight(mem, a, b):
    """0CB9:0374."""
    if mem.sw(fv.OFFENSE) == 1:
        mem.set_w(SEL1, a)
        mem.set_w(SEL2, b)
    else:
        mem.set_w(SEL2, a)
        mem.set_w(SEL1, b)


def set_entry(mem, kind, k, what):
    """0CB9:0D4B: the highlighted entry of a side (a category, or a play: 10 x (k+1))."""
    k = k if what == 0xA else to_int16(0xA * (k + 1))
    first = (kind == 0x63) == (mem.sw(fv.OFFENSE) == 1)
    mem.set_w(SEL1 if first else SEL2, k)


def set_done(mem, kind, v):
    """0CB9:0DAF."""
    first = (kind == 0x63) == (mem.sw(fv.OFFENSE) == 1)
    mem.set_w(DONE1 if first else DONE2, v)


def off_chosen(mem):
    """0CB9:0429: the offense has chosen its play."""
    return 1 if mem.sw(OFF_STATE) == 0xC else 0


def close_all_windows(e):
    """130A:0557: every open window, last slot first."""
    mem = e.mem
    p = 0x8504
    for _ in range(0xA):
        if mem.sb(p) != 0:
            mem.set_b(p, 0)
            mem.free(mem.ul(p + 7))
        p -= 0xB


def show_timeouts(e):
    """0031:0D59."""
    mem = e.mem
    e.screen.set_color(3)
    e.screen.print_at(itoa(mem.sw(TIMEOUTS1)), 2, 0x33)
    e.screen.print_at(itoa(mem.sw(TIMEOUTS2)), 1, 0x33)


def clear_message(e):
    """0E39:12D6: blank the message line (screen only)."""
    e.screen.set_color(2)


def message(e, text):
    """0E39:127C: a line of text centred on row 24."""
    if len(text) == 0:
        return
    clear_message(e)
    e.screen.set_color(5)
    e.screen.print_event('prompt', text, 0x18, to_int16(0x28 - fv.div(len(text), 2)))


# ---- clocks (0AAB)

def show_play_clock(e, n):
    """0AAB:08C7."""
    e.screen.set_color(0x70)
    e.screen.print_at(itoa(n + 0x64)[1:], 1, 0x4B)


def show_time_of_day(e):
    """0AAB:03CE: the time of day at the bottom right (an option)."""
    mem = e.mem
    mem.set_w(SHOWN_HOURS, mem.sw(DOS_HOURS))
    mem.set_w(SHOWN_MINUTES, mem.sw(DOS_MINUTES))
    e.screen.set_color(5)
    h = mem.sw(SHOWN_HOURS) & 0xFF
    if mem.sw(SHOWN_HOURS) >= 0xC:
        if mem.sw(SHOWN_HOURS) > 0xC:
            h = (h - 0xC) & 0xFF
        text = b'%2d:%02d PM' % (h if h < 0x80 else h - 0x100, mem.sw(SHOWN_MINUTES))
    else:
        if mem.sw(SHOWN_HOURS) == 0:
            h = 12
        text = b'%2d:%02d AM' % (h if h < 0x80 else h - 0x100, mem.sw(SHOWN_MINUTES))
    e.screen.print_at(text, 24, 0x48)


def reset_play_clock(e):
    """0AAB:085A: the play clock back to 30."""
    mem = e.mem
    e.screen.set_color(0x70)
    for r in range(3):
        e.screen.print_at(b'    ', r, 0x4A)
    mem.set_w(PLAY_CLOCK_MARK, 0x1E)
    mem.set_w(PLAY_CLOCK, 0x1E)
    show_play_clock(e, mem.sw(PLAY_CLOCK))
    e.clock.read_dos_time()
    mem.set_w(PLAY_CLOCK_SEC, mem.sw(DOS_SECONDS))
    if mem.sw(SHOW_TIME) != 0:
        show_time_of_day(e)


def two_minute_window(e):
    """0AAB:007F: the "Two minute warning" window, a wait, the window closed."""
    mem = e.mem
    fast = mem.sw(OPT_FAST)
    mem.set_w(OPT_FAST, 0)
    e.screen.set_color(4)
    sp.popup_open(e, 14, 29, 1, 0x14, -2, 0x20, 0x2B5)
    e.screen.set_color(0xE)
    e.screen.print_event('2min', b'Two minute warning', 15, 0x1F)
    roster.sound(mem, 0x370, 6)                          # 130A:0821
    if mem.sw(PAUSE_FOR_KEY) != 0:
        message(e, b'Timeout, press any key to continue')
        if mem.sw(COACH1) == 1 or mem.sw(COACH2) == 1:
            raise NotPorted('two-minute warning: waiting for a key (human coach)')
        gametime.delay(mem, e.clock, 0x1E)               # 158C:0003 flushes the keyboard
        clear_message(e)
        mem.set_w(PLAY_CLOCK_ON, 1)
    else:
        gametime.delay(mem, e.clock, 0x1E)
    mem.set_w(OPT_FAST, fast)
    roster.window_close(e, 0x2B5)


def _warn(e, flag):
    """0AAB:075A."""
    mem = e.mem
    mem.set_w(flag, 1)
    mem.set_w(TIMEOUT_UP, 1)
    mem.set_w(CLOCK_RUNNING, 0)
    mem.set_w(PLAY_CLOCK_ON, 0)
    mem.set_w(TWO_MINUTE, 0)
    gametime.show_minutes(mem, e.screen)
    gametime.show_seconds(mem, e.screen)
    reset_play_clock(e)
    two_minute_window(e)


def two_minute_check(e):
    """0AAB:06D9: the two-minute warning (quarters 2, 4 and overtime, once each)."""
    mem = e.mem
    if to_int16(mem.sw(gametime.CLOCK_MIN) * 0x3C + mem.sw(gametime.CLOCK_SEC)) > 0x78:
        return
    q = mem.sw(rp.QUARTER)
    for qq, flag in ((2, gametime.WARNED_Q2), (4, gametime.WARNED_Q4), (5, gametime.WARNED_OT)):
        if q == qq and mem.sw(flag) == 0:
            _warn(e, flag)


def tick_game_clock(e):
    """0AAB:0793."""
    mem = e.mem
    if mem.sw(CLOCK_RUNNING) == 0:
        return
    if mem.sw(SHOW_OFF_PLAY) != 0 or mem.sw(SHOW_DEF_PLAY) != 0:
        return
    e.clock.read_dos_time()
    if mem.sw(DOS_SECONDS) == mem.sw(GAME_CLOCK_SEC):
        return
    mem.set_w(GAME_CLOCK_SEC, mem.sw(DOS_SECONDS))
    mem.set_w(gametime.CLOCK_SEC, mem.sw(gametime.CLOCK_SEC) - 1)
    if mem.sw(gametime.CLOCK_SEC) < 0:
        if mem.sw(gametime.CLOCK_MIN) == 0:
            mem.set_w(gametime.CLOCK_SEC, 0)
            mem.set_w(PLAY_CLOCK_ON, 0)
            mem.set_w(CLOCK_RUNNING, 0)
            return
        mem.set_w(gametime.CLOCK_MIN, mem.sw(gametime.CLOCK_MIN) - 1)
        mem.set_w(gametime.CLOCK_SEC, 0x3B)
        gametime.show_minutes(mem, e.screen)
    gametime.show_seconds(mem, e.screen)
    if mem.sw(fv.SITUATION) == 1:
        mem.set_w(KICK_TIME, mem.sw(KICK_TIME) + 1)
    else:
        gametime.add_possession_time(mem, 1)


def play_clock_expired(e):
    """0AAB:0D8A."""
    mem = e.mem
    if mem.sw(PLAY_CLOCK_OFF) != 0:
        mem.set_w(CLOCK_RUNNING, 0)
        reset_play_clock(e)
        gametime.delay(mem, e.clock, 0xA)
        return 0
    if off_chosen(mem):
        raise NotPorted('play clock out with the offense ready (0CB9:0AD1)')
    raise NotPorted('delay of game (the play clock ran out)')


def tick_play_clock(e):
    """0AAB:0905: one second off the play clock when the DOS second changes; returns
    the play clock, 0x309 at a delay of game, or other values the select loop ignores."""
    mem = e.mem
    if mem.sw(PLAY_CLOCK_ON) == 0:
        return 0
    if mem.sw(gametime.CLOCK_MIN) == 0 and mem.sw(gametime.CLOCK_SEC) <= 0:
        mem.set_w(PLAY_CLOCK_ON, 0)
        return 0
    if mem.sw(SHOW_OFF_PLAY) != 0:
        return mem.sw(SHOW_OFF_PLAY)
    if mem.sw(SHOW_DEF_PLAY) != 0:
        return mem.sw(SHOW_DEF_PLAY)
    if mem.sw(fv.SITUATION) == 2:
        two_minute_check(e)
        if mem.sw(PLAY_CLOCK_ON) == 0:
            return 0
    e.clock.read_dos_time()
    if mem.sw(DOS_SECONDS) == mem.sw(PLAY_CLOCK_SEC):
        return mem.sw(DOS_SECONDS)
    mem.set_w(PLAY_CLOCK_SEC, mem.sw(DOS_SECONDS))
    mem.set_w(PLAY_CLOCK, mem.sw(PLAY_CLOCK) - 1)
    show_play_clock(e, mem.sw(PLAY_CLOCK))
    if mem.sw(SHOW_TIME) != 0:
        if mem.sw(SHOWN_MINUTES) != mem.sw(DOS_MINUTES) or mem.sw(SHOWN_HOURS) != mem.sw(DOS_HOURS):
            show_time_of_day(e)
    if mem.sw(PLAY_CLOCK) == 0:
        return play_clock_expired(e)
    if off_chosen(mem) == 0:
        return 0
    if mem.sw(PLAY_CLOCK_MARK) == 0x1E:
        mem.set_w(PLAY_CLOCK_MARK, mem.sw(PLAY_CLOCK))
        return mem.sw(PLAY_CLOCK)
    if mem.sw(PLAY_CLOCK_OFF) != 0:
        return mem.sw(PLAY_CLOCK_OFF)
    d = to_int16(mem.sw(PLAY_CLOCK_MARK) - mem.sw(PLAY_CLOCK))
    if d != 0xA:
        return d
    return play_clock_expired(e)


# ---- the coaches (0FAC)

def coach_threshold(a0, a1, flag, limit):
    """0FAC:0D45: (flag, limit) raised by a tendency (a0) and its count (a1)."""
    if a0 != 0:
        flag = 1
        limit = to_int16(limit + 0xE10)
    if a1 >= 2:
        flag = 1
        limit = to_int16(limit + to_int16(a1 * 0x384))
    if limit > 0x1D4D:
        limit = 0x1F41
    if a1 >= 8:
        limit = 0x251D
    return flag, limit


def clock_mode_offense(mem):
    """0FAC:1472: 0 normal, 2 run the clock, 3 hurry."""
    d = to_int16(mem.sw(C_SCORE_OFF) - mem.sw(C_SCORE_DEF))
    tl, hl = mem.sw(C_TIME_LEFT), mem.sw(C_HALF_LEFT)
    if d > 0xE:
        return 2
    if d > 7 and tl < 0x259 and mem.sw(C_STYLE) != 1:
        return 2
    if d > 6 and tl < 0x79:
        return 2
    if d > 0 and tl < 0x79:
        return 0
    if hl < 0x3D and mem.sw(C_TO_GOAL) < 0x1F:
        return 3
    if hl < 0x79 and mem.sw(C_TO_GOAL) > 0x1E:
        return 3
    if d < -7 and fv.div(d, -7) > fv.div(tl, 0x12C):
        return 3
    return 0


def clock_mode_defense(mem):
    """0FAC:1546."""
    d = to_int16(mem.sw(C_SCORE_OFF) - mem.sw(C_SCORE_DEF))
    tl = mem.sw(C_TIME_LEFT)
    if d < -0xE:
        return 2
    if d < -6 and tl < 0x79:
        return 0
    if d > 0 and tl < 0x79:
        return 3
    if d > 7 and fv.div(d, 7) > fv.div(tl, 0x12C):
        return 3
    return 0


def coach_pick_play(e, cats):
    """0CB9:13FD: a category drawn from the list (weights DS:689D; up to 10 bytes, -1
    none), then the play of that category in the windows. Returns (play index or -1,
    category key, play key)."""
    mem = e.mem
    weights = []
    total = 0
    for k in range(0xA):
        c = cats[k]
        if 0 <= c < 0x18:
            wgt = mem.sb(CAT_WEIGHTS + c)
        else:
            wgt = 0
        weights.append(wgt)
        total = to_int16(total + wgt)
    r = e.rng.random_n(total)                            # RNG 0CB9:1498
    # what this call leaves on the stack where the Advanced check (ov7 196D:0000), called
    # next at the same depth, has two locals it does not always set: weights[6] and the
    # draw (see advanced_check)
    e.pick_leftovers = (weights[6], r)
    k = 0
    while k < 0xA and not weights[k] > r:
        r = to_int16(r - weights[k])
        k += 1
    if total == 0:
        k = 0
    if k >= 0xA:
        raise NotPorted('coach_pick_play: past the category list')
    cat = cats[k]
    if cat in (20, 21, 22, 23):
        return -1, 6, cat - 19
    if cat < 0xB:
        t, n = OFF_WINS, 5
    else:
        t, n = DEF_WINS, 4
    play = -1
    i = 0
    j = 0
    found = False
    while i < n:
        cp = mem.uw(t + 0x18) | mem.uw(t + 0x1A) << 16
        pp = mem.uw(t + 0x14) | mem.uw(t + 0x16) << 16
        j = 0
        while mem.sw(t + 0xA) > j:
            if cats[0] == 0x13 and mem.far_sb(pp) == mem.sw(LAST_OFF_CAT):
                play = mem.far_sb(pp)
                r = 0
                found = True
                break
            if mem.far_sb(cp) == cat:
                play = mem.far_sb(pp)
                if r == 0:
                    found = True
                    break
                r -= 1
            cp += 1
            pp += 1
            j += 1
        if found:
            break
        t += 0x1C
        i += 1
    if r != 0:
        j = 0
        i = 0
    ck, pk = i + 1, j + 1
    if cat >= 0xB:
        ck, pk = -ck, -pk
    return play, ck, pk


# ---- the Advanced coach's second look at the drawn play (ov7 196D:0000)

STRENGTH1, STRENGTH2 = 0x6B33, 0x6B37      # 4 bytes per team (team_strength)
STRATEGY_OFF, STRATEGY_OFF_N = 0x68FC, 0x6AED     # PLS.NFL strategy rows, 7 bytes each
STRATEGY_DEF, STRATEGY_DEF_N = 0x6A37, 0x6AEF
DIST_CLASS = 0x46FA                        # per down: 3 yards-to-gain limits (bytes)
OVERLAY_DS = 0x1906                        # the overlay manager's data segment (191F:01D2)
STRENGTH_SLOTS = {5: 'sum', 6: 'sum', 7: 'sum', 13: 'sum', 8: 'first', 9: 'second',
                  22: 'back', 23: 'back', 24: 'back', 25: 'back', 26: 'back', 27: 'back'}


def team_strength(mem, team):
    """ov7 196D:081D: byte 0 / 1 the +6 rating of the players at depth-chart entries 8 and
    9; byte 2 the sum of the +7 ratings at entries 5-9 and 13, / 6; byte 3 that of entries
    22-27, / 6."""
    rec, out = (TEAM1, STRENGTH1) if team == 1 else (TEAM2, STRENGTH2)
    front = back = 0
    for k in range(0x1E):
        kind = STRENGTH_SLOTS.get(k)
        if kind is None:
            continue
        p = rec + 2 + to_int16(mem.sb(rec + 0x2E1 + k) * 0xF)
        if kind == 'back':
            back = to_int16(back + mem.sb(p + 7))
            continue
        if kind == 'first':
            mem.set_b(out, mem.ub(p + 6))
        elif kind == 'second':
            mem.set_b(out + 1, mem.ub(p + 6))
        front = to_int16(front + mem.sb(p + 7))
    mem.set_b(out + 2, int(front / 6) & 0xFF)
    mem.set_b(out + 3, int(back / 6) & 0xFF)


def strategy_row(mem, play, a6):
    """0FAC:1AA6: the row of the play in the offense's (a6 0x63) or defense's strategy
    table, 0 when it is not there."""
    t, n = (STRATEGY_OFF, STRATEGY_OFF_N) if a6 == 0x63 else (STRATEGY_DEF, STRATEGY_DEF_N)
    for k in range(mem.sw(n)):
        if mem.sb(t + k * 7) == play:
            return k
    return 0


def advanced_check(e, cats, cat, play, a6):
    """ov7 196D:0000: the Advanced coach's second look at the play the offense (a6 0x63)
    or the defense (0x64) drew. Every row of the PLS.NFL strategy table gets a score from
    the drawn categories, the two lineups' strength (team_strength), the opponent's
    scouting counters and the down; a better row (ties and better ones drawn for) replaces
    the play when its play is in the menu windows. Returns (category key, play key).

    Two of the offense's locals are not set on every path: the second-down marker of a run
    (bp-0x20, compared with the row's byte 4) and the matching rating (bp-0x36, compared
    with 89). They keep what was on the stack: coach_pick_play's weight of its seventh
    category and its draw, the call before at the same depth (e.pick_leftovers), or, when
    the overlay manager had to read ov7 from the disk for this call, the saved segment of
    the critical-error vector and the manager's data segment (overlays.enter). The first
    can never equal a row's byte 4 (8-10), the second matters only above 89: the
    manager's segment always is, the draw never (the weights add up to less)."""
    from . import overlays
    mem = e.mem
    sw, sb = mem.sw, mem.sb
    loaded = overlays.enter(mem, 7)
    weight6, drawn = getattr(e, 'pick_leftovers', (0, 0))
    if loaded:
        stale20, stale36 = 0, OVERLAY_DS          # (the emulator's vector segment is 0)
    else:
        stale20, stale36 = weight6, drawn
    to_goal = field.yards_to_goal(mem)
    to_gain = field.yards_to_gain(mem)
    d = sw(fv.DOWN)
    if d == 4:
        d = 3
    if d > 0:
        d -= 1
    dist = 3
    for k in range(3):
        if not mem.ub(DIST_CLASS + to_int16(d * 3) + k) <= (to_gain & 0xFFFF):
            dist = k
            break
    team_strength(mem, sw(fv.OFFENSE))
    team_strength(mem, sw(fv.DEFENSE))
    if sw(fv.OFFENSE) == 1:
        own, opp, own_scout, opp_scout = STRENGTH1, STRENGTH2, SCOUT1, SCOUT2
        mode = sw(CLOCK_MODE1)
    else:
        own, opp, own_scout, opp_scout = STRENGTH2, STRENGTH1, SCOUT2, SCOUT1
        mode = sw(CLOCK_MODE2)
    late = 1 if sw(fv.DOWN) >= 3 else 0
    own_sc = own_scout + 3 + late * 0xF
    opp_sc = opp_scout + 3 + late * 0xF
    offense = a6 == 0x63
    L20, L36 = stale20, stale36
    if offense:
        table, n, current = STRATEGY_OFF, sw(STRATEGY_OFF_N), sw(OFF_PLAY_IDX)
        wins, nwins = OFF_WINS, 5
        r_own, r_opp = sb(own), sb(own + 1)
        uneven = 1 if abs(r_own - r_opp) > 2 else 0
        better = 8 if r_own >= r_opp else 9
        s_a, s_8, s_9 = sb(opp_sc + 0xA), sb(opp_sc + 8), sb(opp_sc + 9)
    else:
        table, n, current = STRATEGY_DEF, sw(STRATEGY_DEF_N), sw(DEF_PLAY_IDX)
        wins, nwins = DEF_WINS, 4
        r_own = to_int16(sb(own + 2) + 2)
        r_opp = sb(opp + 3)
        least = min(sb(own_sc), sb(own_sc + 1))
    row_k = strategy_row(mem, current, a6)
    row = table + row_k * 7
    kind = sb(row + 1)
    score_now = 0x2AF8
    if offense:
        if kind < 3:
            L20 = sb(row + 4)
            if L20 != 0xA and uneven:
                L20 = better
        elif to_goal < 0xF:
            if kind == 5:
                kind = 4
            if kind == 6:
                kind = 0
                L20 = better
        elif mode == 3 and dist >= 2 and kind == 4:
            t = e.rng.rand10000()                        # RNG 196D:03CF
            if s_8 >= 4 and t < 0x1771:
                kind = 5
        if kind < 3:
            L36 = 0x46
            if L20 == 8:
                L36 = r_own
            elif L20 == 9:
                L36 = r_opp
    else:
        want5, want6 = sb(row + 5), sb(row + 6)
    best, best_k = 0x2710, row_k
    for k in range(n):
        r = table + k * 7
        score = 0
        for j in range(0xA):
            score = 0
            c = cats[j]
            if c == -1:
                break
            if offense:
                if c == sb(r + 2):
                    score = 0x2710
                if c == 2:
                    if s_9 >= 6 and sb(r + 1) == 6:
                        score += 0x3E8
                elif sb(r + 1) == kind or (sb(r + 1) == 2 and kind == 0):
                    score += 0x3E8
                if sb(r + 1) < 3:
                    if uneven and sb(r + 4) == L20:
                        score += 0x64
                    if sb(r + 1) == 2 and L36 > 0x59:
                        score += 0xA
                    if mode == 3 and sb(r + 3) in (4, -4):
                        score += 1
                else:
                    if sb(r + 5) > 2 and s_8 >= 4:
                        score += 0x64
                    if sb(r + 4) > 0 and s_a > 4:
                        score += 0xA
            else:
                if (c == sb(r + 2) or (c == 0x13 and sb(r + 1) == 0)) and sb(r + 6) == want6:
                    if c == 0xC:
                        if least < 4 or sb(r + 5) == 0:
                            score = 0x2710
                    elif sb(r + 5) == want5:
                        score = 0x2710
                if sb(r + 1) == kind:
                    score += 0x3E8
                if sb(r + 4) > 0 and r_opp > r_own:
                    score += 0x64
            if score > 0x2710:
                break
        if row_k == k:
            score_now = score
        if score >= best:
            t = e.rng.rand10000()                        # RNG 196D:0713
            if score > best:
                if t < 0x1D4D:
                    best, best_k = score, k
            elif t < 0xBB9:
                best, best_k = score, k
    if best <= score_now:
        return cat, play
    new_play = sb(table + best_k * 7)
    t = wins
    for i in range(nwins):
        items = mem.ul(t + 0x14)
        for j in range(mem.sw(t + 0xA)):
            if mem.far_sb(items, j) == new_play:
                if offense:
                    return i + 1, j + 1
                return -(i + 1), -(j + 1)
        t += 0x1C
    return cat, play


def timeout(e, a0):
    """ov7 1DCA:0024: a timeout for the offense (a0 > 0) or the defense."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    if mem.sw(TIMEOUT_UP) != 0:
        return 0
    team = mem.sw(fv.OFFENSE) if a0 > 0 else mem.sw(fv.DEFENSE)
    side = 1 if ((team == 1 and mem.sw(roster.SIDE_TEAM1) == 1) or (team == 2 and mem.sw(roster.SIDE_TEAM2) == 1)) else -1
    if timeouts_left(mem, team) == 0:
        raise NotPorted('timeout without timeouts left (1DCA:027F)')
    mem.set_w(TIMEOUTS1 if team == 1 else TIMEOUTS2, timeouts_left(mem, team) - 1)
    show_timeouts(e)
    timeout_window(e, team, side)
    return 1


def timeout_window(e, team, side):
    """ov7 1DCA:010F."""
    mem = e.mem
    col = mem.sw(TIMEOUT_COL1) if side == 1 else mem.sw(TIMEOUT_COL2)
    row = mem.sw(TIMEOUT_ROW)
    e.screen.set_color(0xE)
    sp.popup_open(e, row, col, 2, 0x10, -2, 0x20, 0x309)
    e.screen.set_color(0xC)
    e.screen.print_event('timeout', b'Timeout, ', row + 1, to_int16(8 - fv.div(9, 2) + col))
    name = rp.team_name(mem, team)
    e.screen.print_event('timeout', name, row + 2, to_int16(8 - fv.div(len(name), 2) + col))
    mem.set_w(TIMEOUT_UP, side)
    reset_play_clock(e)
    mem.set_w(PLAY_CLOCK_ON, 0)
    mem.set_w(CLOCK_RUNNING, 0)
    if mem.sw(PAUSE_FOR_KEY) != 0:
        message(e, b'Timeout, press any key to continue')
        if mem.sw(COACH1) == 1 or mem.sw(COACH2) == 1:
            raise NotPorted('timeout: waiting for a key (human coach)')
        fast = mem.sw(OPT_FAST)
        mem.set_w(OPT_FAST, 0)
        gametime.delay(mem, e.clock, 30)
        mem.set_w(OPT_FAST, fast)
        clear_message(e)
        mem.set_w(PLAY_CLOCK_ON, 1)
        roster.window_close(e, 0x309)


def coach_offense(e):
    """0FAC:03ED: the offense's categories; then coach_pick_play. Sets the keys
    (DS:42F6 category, DS:42F4 play)."""
    mem = e.mem
    rng = e.rng
    sw = mem.sw
    f_run, l_run, f_pass, l_pass = 0, 1, 0, 1
    cat, play = 1, 1
    cats = [-1] * 10
    if sw(fv.OFFENSE) == 1:
        own, opp = SCOUT1, SCOUT2
    else:
        own, opp = SCOUT2, SCOUT1
    late = 0 if sw(fv.DOWN) < 3 else 1
    opp_t = opp + 3 + late * 0xF
    tend = mem.sb(opp + 1)
    if mem.sb(SCOUT_DOWN) > sw(fv.DOWN):
        tend = 0
    cnt = mem.sb(opp_t + 8)
    f_run, l_run = coach_threshold(tend, cnt, f_run, l_run)
    cnt2 = 0
    if sw(SCOUT_ON) != 0:
        tend2 = mem.sb(opp + 2)
        if mem.sb(SCOUT_DOWN) > sw(fv.DOWN):
            tend2 = 0
        cnt2 = mem.sb(opp_t + 9)
        f_pass, l_pass = coach_threshold(tend2, cnt2, f_pass, l_pass)
    if sw(fv.DOWN) >= 3:
        if sw(C_DIST) == 3:
            if l_run > 0x7D1:
                l_run = 0x7D1
            if cnt >= 8:
                l_run = 0x1771
            if l_pass > 0x7D1:
                l_pass = 0x7D1
            if cnt2 >= 8:
                l_pass = 0x1771
        elif sw(C_DIST) == 0:
            l_run = 0x3E9
            l_pass = 0x3E9
    sit = sw(fv.SITUATION)
    play = 0                                             # LE = 0 on every path below
    if sw(C_END_HALF) != 0:
        if sit == 1:
            cat = 3 if sw(C_SCORE_OFF) >= sw(C_SCORE_DEF) else 2
        elif sit == 3:
            cat = 1
        elif sit == 2:
            if sw(C_SCORE_OFF) > sw(C_SCORE_DEF) and sw(rp.QUARTER) > 2:
                cats[0] = 22
            else:
                if sw(C_RUNNING) != 0 and sw(C_TO_OFF) > 0:
                    timeout(e, 2)
                if sw(C_SCORE_OFF) + 3 >= sw(C_SCORE_DEF) or sw(rp.QUARTER) == 2:
                    cats[0] = 21 if sw(C_TO_GOAL) < 0x28 else 4
                elif sw(C_TO_GOAL) < 0xB:
                    cats[0] = 3
                    cats[1] = 4
                else:
                    cats[0] = 4
            p, cat, play = coach_pick_play(e, cats)
            mem.set_w(OFF_PLAY_IDX, p)
            if mem.sw(OFF_PLAY_IDX) > -1 and sw(C_ADV_OFF) > 0:
                cat, play = advanced_check(e, cats, cat, play, 0x63)
    elif sit == 1:
        cat = 1
        if sw(C_SCORE_OFF) >= sw(C_SCORE_DEF):
            if sw(C_TIME_LEFT) <= 0x3C:
                if not sw(C_SCORE_OFF) + 7 > sw(C_SCORE_DEF):
                    cat = 3
            elif sw(C_TIME_LEFT) > 0xB4 and sw(C_STYLE) == 1 and sw(C_MODE_OFF) != 2:
                if rng.rand10000() < 0x191:              # RNG 0FAC:072E
                    cat = 2
        else:
            if sw(C_TIME_LEFT) <= 0xB4 and sw(C_MODE_OFF) == 3:
                if rng.rand10000() < 0xFA1:              # RNG 0FAC:0755
                    cat = 2
    elif sit == 3:
        if sw(C_HALF_LEFT) < 0xC:
            if sw(C_RUNNING) != 0 and sw(C_TO_OFF) > 0:
                timeout(e, 2)
            k = curve(mem, rng, 8)                       # 0FAC:07A0 (no draw)
            cat = 3 if k >= 0x9C4 else 1
        else:
            cat = 2
            k = curve(mem, rng, 8)                       # 0FAC:07CC
            if sw(C_MODE_OFF) != 3:
                if sw(C_STYLE) == 0:
                    if k >= 0x9C4:
                        cat = 3
                elif k >= 0x9C4:
                    cat = 3
                elif sw(C_TO_GOAL) < 0x32 and sw(C_TO_GAIN) <= 1 and sw(C_MODE_OFF) == 0:
                    if rng.rand10000() < 0x1389:         # RNG 0FAC:081D
                        cat = 1
            elif sw(rp.QUARTER) < 3:
                if k >= 0x7D0:
                    cat = 3
            elif sw(C_SCORE_OFF) + 3 >= sw(C_SCORE_DEF):
                if sw(C_TO_GOAL) <= 0x23:
                    cat = 3
                elif sw(C_SCORE_OFF) >= sw(C_SCORE_DEF):
                    cat = 2
                else:
                    cat = 1
            elif sw(C_SCORE_OFF) + 6 >= sw(C_SCORE_DEF):
                if sw(C_TIME_LEFT) < 0x97:
                    cat = 1
                elif sw(C_TO_GOAL) <= 0xA or sw(C_TO_GAIN) <= 2:
                    cat = 1
                elif sw(C_TO_GOAL) <= 0x1F:
                    cat = 3
            elif sw(C_SCORE_OFF) + 7 >= sw(C_SCORE_DEF):
                if sw(C_TIME_LEFT) < 0x97 or sw(C_TO_GOAL) <= 0x25 or sw(C_TO_GAIN) <= 3:
                    cat = 1
            elif rp_mod(sw(C_SCORE_OFF), 7) <= 3 and k >= 0x7D0:
                cat = 3
            elif sw(C_TO_GOAL) <= 0x3C and sw(C_TO_GAIN) <= 0xA:
                cat = 1
            elif sw(C_TO_GOAL) <= 0x23 or k >= 0x7D0:
                cat = 3
    elif sit == 2:
        down = sw(fv.DOWN)
        if sw(C_SCORE_OFF) > sw(C_SCORE_DEF):
            tl = sw(C_TIME_LEFT)
            if tl < 0x3D and down == 1:
                cats[0] = 22
            elif tl < 0x5B and sw(C_TO_DEF) < 2 and down == 1:
                cats[0] = 22
            elif tl < 0x79 and sw(C_TO_DEF) == 0 and down == 1:
                cats[0] = 22
        if cats[0] == -1 and sw(C_RUNNING) != 0:
            hl = sw(C_HALF_LEFT)
            if hl < 0xC:
                if sw(C_TO_OFF) > 0:
                    timeout(e, 2)
                k = curve(mem, rng, 8)                   # 0FAC:0A06
                if k >= 0xD06:
                    cats[0] = 21
            elif hl < 0x3D:
                if sw(C_MODE_OFF) == 3:
                    if sw(C_TO_OFF) > 1:
                        timeout(e, 2)
                    elif down < 3:
                        cats[0] = 23
            elif hl < 0x79 and sw(C_MODE_OFF) == 3:
                if sw(C_TO_OFF) > 2:
                    timeout(e, 2)
                elif down < 3:
                    cats[0] = 23
        if cats[0] == -1 and sw(C_TO_GOAL) >= 0x5B:
            cats[0] = 7
        if cats[0] == -1 and sw(C_TO_GOAL) <= 6:
            if down == 1:
                cats[0] = 7
                cats[1] = 0
            elif down == 2:
                cats[0] = 7
        if cats[0] == -1 and f_run != 0:
            t = rng.rand10000()                          # RNG 0FAC:0B17
            if t < l_run:
                if sw(C_DIST) < 2:
                    if l_run > 0xFA0:
                        cats[0] = 2
                    else:
                        cats[0] = 2
                        cats[1] = 5
                else:
                    cats[0] = 5
        if sw(C_ADV_OFF) > 0 and cats[0] == -1 and f_pass != 0:
            t = rng.rand10000()                          # RNG 0FAC:0B80
            if to_int16(t + 0x1F4) < l_pass:
                cats[0] = 7
        if cats[0] == -1:
            if sw(C_STYLE) == 2:
                if sw(C_TO_GOAL) > 0x50:
                    mem.set_w(C_STYLE, 0)
                elif sw(C_MODE_OFF) == 2:
                    mem.set_w(C_STYLE, 0)
            mem.set_w(C_PASS_OK, 1)
            if sw(C_STYLE) == 0:
                mem.set_w(C_PASS_OK, 0)
            elif sw(C_TO_GOAL) <= 0xA:
                mem.set_w(C_PASS_OK, 0)
            if sw(C_MODE_OFF) == 3:
                lst = 0 if (down >= 3 and sw(C_DIST) == 0) else 9
            else:
                lst = mem.ub(OFF_CATS + to_int16(sw(C_STYLE) * 0xC + sw(C_DIST) * 3 + sw(C_DOWN)))
            n = 0
            for k in range(0xA):
                c = mem.sb(OFF_LISTS + to_int16(lst * 0xA) + k)
                if c == 4:
                    if sw(C_TO_GOAL) > 0xA:
                        cats[n] = c
                        n += 1
                elif c >= 8:
                    if sw(C_PASS_OK) != 0:
                        cats[n] = c
                        n += 1
                else:
                    cats[n] = c
                    n += 1
        p, cat, play = coach_pick_play(e, cats)
        mem.set_w(OFF_PLAY_IDX, p)
        if mem.sw(OFF_PLAY_IDX) > -1 and sw(C_ADV_OFF) > 0:
            cat, play = advanced_check(e, cats, cat, play, 0x63)
    mem.set_w(OFF_CAT, cat)
    mem.set_w(OFF_PLAY, play)
    return play


def rp_mod(a, n):
    r = abs(a) % abs(n)
    return to_int16(r if a >= 0 else -r)


def coach_defense(e):
    """0FAC:0DB7: the defense's categories; then coach_pick_play. Sets DS:42FC / 42FA."""
    mem = e.mem
    rng = e.rng
    sw = mem.sw
    f1, l1, f2, l2, f3, l3, f4, l4 = 0, 1, 0, 1, 0, 1, 0, 1
    cat, play = -1, -1
    cats = [-1] * 10
    if sw(fv.OFFENSE) == 1:
        own, opp = SCOUT1, SCOUT2
    else:
        own, opp = SCOUT2, SCOUT1
    late = 0 if sw(fv.DOWN) < 3 else 1
    d32 = d30 = d2e = d2c = 0
    if sw(SCOUT_ON) != 0:
        t = own + 3 + late * 0xF
        kind = mem.sb(own)
        a = mem.sb(t)
        b = mem.sb(t + 2)
        c = mem.sb(t + 1)
        d = mem.sb(t + 3)
        if a > b:
            d32 = to_int16(a - b)
        f1, l1 = coach_threshold(0, d32, f1, l1)
        d30 = c if a > c else a
        f2, l2 = coach_threshold(0, d30, f2, l2)
        tend = 1 if kind == 6 else 0
        if mem.sb(SCOUT_DOWN) > sw(fv.DOWN):
            tend = 0
        d2e = d if b > d else b
        f3, l3 = coach_threshold(tend, d2e, f3, l3)
        if b > a:
            d2c = to_int16(b - a)
        f4, l4 = coach_threshold(0, d2c, f4, l4)
        if sw(fv.DOWN) >= 3:
            if sw(C_DIST) >= 2:
                l1 = l2 = l3 = 0x3E9
                if l4 > 0x7D1:
                    l4 = 0x7D1
                if d2c >= 8:
                    l4 = 0x1771
            else:
                if l1 > 0x7D1:
                    l1 = 0x7D1
                if l2 > 0x7D1:
                    l2 = 0x7D1
                if l3 > 0x7D1:
                    l3 = 0x7D1
                if d32 >= 8:
                    l1 = 0x1771
                if d30 >= 8:
                    l2 = 0x1771
                if d2e >= 8:
                    l3 = 0x1771
                l4 = 0x3E9
    sit = sw(fv.SITUATION)
    if sw(C_END_HALF) != 0:
        if sit == 2:
            cats[0] = 19
        p, cat, play = coach_pick_play(e, cats)
        mem.set_w(DEF_PLAY_IDX, p)
    elif sit == 2:
        if (sw(C_RUNNING) != 0 and sw(C_TIME_LEFT) < 0x79 and sw(C_MODE_DEF) == 3
                and sw(C_SCORE_DEF) < sw(C_SCORE_OFF) and not sw(C_SCORE_DEF) + 7 < sw(C_SCORE_OFF)
                and sw(C_TO_DEF) > 1):
            timeout(e, -2)
        if sw(C_MODE_DEF) == 3:
            mem.set_w(C_STYLE, 1)
        elif sw(C_MODE_DEF) == 2:
            mem.set_w(C_STYLE, 0)
        if sw(C_STYLE) == 2:
            if rng.rand10000() < 0x1389:                 # RNG 0FAC:1123
                mem.set_w(C_STYLE, 0)
            else:
                mem.set_w(C_STYLE, 1)
        if cats[0] == -1 and sw(C_TO_GOAL) <= 6:
            cats[0] = 11
        if sw(C_ADV_DEF) > 0:
            if cats[0] == -1 and sw(C_TO_GOAL) >= 0x5B:
                if rng.rand10000() < 0xFA1:              # RNG 0FAC:1183
                    if sw(C_TO_GOAL) >= 0x60:
                        cats[0], cats[1] = 11, 12
                    else:
                        cats[0:4] = [11, 12, 12, 12]
            if cats[0] == -1 and d30 >= 6 and d2e >= 6:
                cats[0] = 19
            if cats[0] == -1 and f3 != 0:
                if rng.rand10000() < l3:                 # RNG 0FAC:121A
                    cats[0] = 19
            if cats[0] == -1 and f2 != 0 and l3 < 0xE11:
                if to_int16(rng.rand10000() + 0x1F4) < l2:   # RNG 0FAC:124E
                    t = rng.rand10000()                  # RNG 0FAC:125E
                    if d30 >= 8 and t < 0x1771:
                        cats[0] = 11
                    else:
                        cats[0], cats[1] = 11, 12
            if cats[0] == -1 and f1 != 0 and l3 < 0x1195:
                if to_int16(rng.rand10000() + 0x384) < l1:   # RNG 0FAC:12B3
                    if not (sw(C_DIST) >= 2 and l1 < 0x1771):
                        cats[0:4] = [11, 12, 12, 12]
            if cats[0] == -1 and f4 != 0 and l3 < 0xFA1:
                if to_int16(rng.rand10000() + 0x1F4) < l4:   # RNG 0FAC:131C
                    if sw(C_DIST) > 0:
                        mem.set_w(C_DIST, sw(C_DIST) + 1)
                        if sw(C_DIST) > 3:
                            mem.set_w(C_DIST, 3)
                        if l4 > 0x1518:
                            mem.set_w(C_STYLE, 1)
        if cats[0] == -1:
            t = rng.rand10000()                          # RNG 0FAC:136B
            if sw(fv.DOWN) >= 2 and sw(C_DIST) == 0 and t < 0x1A0B and sw(C_STYLE) == 1:
                lst = 0
            elif sw(C_MODE_OFF) == 3:
                lst = 8
            else:
                lst = mem.ub(DEF_CATS + to_int16(sw(C_STYLE) * 0xC + sw(C_DIST) * 3 + sw(C_DOWN)))
            for k in range(4):
                cats[k] = mem.sb(DEF_LISTS + to_int16(lst * 4) + k)
        p, cat, play = coach_pick_play(e, cats)
        mem.set_w(DEF_PLAY_IDX, p)
        if mem.sw(DEF_PLAY_IDX) > -1 and sw(C_ADV_DEF) > 0:
            cat, play = advanced_check(e, cats, cat, play, 0x64)
    mem.set_w(DEF_CAT, cat)
    mem.set_w(DEF_PLAY, play)
    return play


def coach_think(e, team):
    """0FAC:000F: the computer coach of the team looks at the situation; returns the
    key it presses now (a category, then a play), or 0 to wait."""
    mem = e.mem
    sw = mem.sw
    w = mem.set_w
    key = 0
    w(C_SCORE_OFF, get_score(mem, sw(fv.OFFENSE)))
    w(C_SCORE_DEF, get_score(mem, sw(fv.DEFENSE)))
    w(C_TO_OFF, timeouts_left(mem, sw(fv.OFFENSE)))
    w(C_TO_DEF, timeouts_left(mem, sw(fv.DEFENSE)))
    w(C_TO_GOAL, field.yards_to_goal(mem))
    w(C_TO_GAIN, field.yards_to_gain(mem))
    w(C_DOWN, sw(fv.DOWN))
    if sw(C_DOWN) == 4:
        w(C_DOWN, 3)
    if sw(C_DOWN) > 0:
        w(C_DOWN, sw(C_DOWN) - 1)
    gain = mem.uw(C_TO_GAIN)
    base = DIST_TABLE + to_int16(sw(C_DOWN) * 3)
    if not mem.ub(base) <= gain:
        w(C_DIST, 0)
    elif not mem.ub(base + 1) <= gain:
        w(C_DIST, 1)
    elif not mem.ub(base + 2) <= gain:
        w(C_DIST, 2)
    else:
        w(C_DIST, 3)
    w(C_PLAY_CLOCK, sw(PLAY_CLOCK))
    w(C_RUNNING, sw(CLOCK_RUNNING))
    w(C_END_HALF, end_of_half(mem))
    w(C_TIME_LEFT, time_left(mem))
    w(C_HALF_LEFT, sw(C_TIME_LEFT))
    if sw(rp.QUARTER) < 3:
        w(C_HALF_LEFT, sw(C_HALF_LEFT) - 0x708)
    w(C_ADV_OFF, 0)
    w(C_ADV_DEF, 0)
    if team == 1:
        w(C_SEL, sw(SEL1))
        w(C_DONE, sw(DONE1))
        if team == sw(fv.OFFENSE):
            w(C_STYLE, sw(STYLE1_OFF))
            w(CLOCK_MODE1, clock_mode_offense(mem))
            w(C_MODE_OFF, sw(CLOCK_MODE1))
            w(C_ADV_OFF, sw(ADVANCED1))
        else:
            w(C_STYLE, sw(STYLE1_DEF))
            w(CLOCK_MODE1, clock_mode_defense(mem))
            w(C_MODE_DEF, sw(CLOCK_MODE1))
            w(C_ADV_DEF, sw(ADVANCED1))
    else:
        w(C_SEL, sw(SEL2))
        w(C_DONE, sw(DONE2))
        if team == sw(fv.OFFENSE):
            w(C_STYLE, sw(STYLE2_OFF))
            w(CLOCK_MODE2, clock_mode_offense(mem))
            w(C_MODE_OFF, sw(CLOCK_MODE2))
            w(C_ADV_OFF, sw(ADVANCED2))
        else:
            w(C_STYLE, sw(STYLE2_DEF))
            w(CLOCK_MODE2, clock_mode_defense(mem))
            w(C_MODE_DEF, sw(CLOCK_MODE2))
            w(C_ADV_DEF, sw(ADVANCED2))
    lim_off, lim_def = 0x1C, 27
    if (sw(COACH1) == 1 and sw(COACH2) == 2) or (sw(COACH1) == 2 and sw(COACH2) == 1):
        if sw(C_ADV_OFF) > 0 and sw(C_MODE_OFF) != 3:
            lim_off = 0x19
        if sw(C_ADV_DEF) > 0 and sw(C_MODE_DEF) != 3:
            lim_def = 0x18
    if sw(C_SEL) == -0x11 or sw(C_DONE) != 0:
        return key
    if team == sw(fv.OFFENSE):
        if sw(OFF_PENDING) != 0:
            coach_offense(e)
        on = sw(PLAY_CLOCK_ON)
        if sw(OPT_FAST) != 0:
            on = 0
        sel = sw(C_SEL)
        if sel in (0, 3):
            w(OFF_PENDING, 1)
            key = sw(OFF_CAT)
            if on != 0 and sw(C_PLAY_CLOCK) > 0x1C:
                w(OFF_PENDING, 0)
                key = 0
        elif sel == 1:
            w(OFF_PENDING, 0)
            key = sw(OFF_CAT)
            if on != 0 and sw(C_PLAY_CLOCK) > lim_off:
                key = 0
        else:
            w(OFF_PENDING, 1)
            key = sw(OFF_PLAY)
            if on != 0 and not to_int16(lim_off - 2) >= sw(C_PLAY_CLOCK):
                w(OFF_PENDING, 0)
                key = 0
    else:
        if sw(DEF_PENDING) != 0:
            coach_defense(e)
        on = sw(PLAY_CLOCK_ON)
        if sw(OPT_FAST) != 0:
            on = 0
        if sw(C_SEL) == 2:
            w(DEF_PENDING, 0)
            key = sw(DEF_CAT)
            if on != 0 and sw(C_PLAY_CLOCK) > lim_def:
                key = 0
        else:
            w(DEF_PENDING, 1)
            key = sw(DEF_PLAY)
            if on != 0 and not to_int16(lim_def - 2) >= sw(C_PLAY_CLOCK):
                w(DEF_PENDING, 0)
                key = 0
    return key


def computer_ready(e):
    """0E39:12F8: the key of a computer coach that is ready (offense first), or 0."""
    mem = e.mem
    off, dfn = mem.sw(fv.OFFENSE), mem.sw(fv.DEFENSE)
    if (off == 1 and mem.sw(COACH1) == 2) or (off == 2 and mem.sw(COACH2) == 2):
        if mem.sw(SHOW_OFF_PLAY) != 0:
            return 0
        k = coach_think(e, off)
        if k != 0:
            return k
    if (dfn == 1 and mem.sw(COACH1) == 2) or (dfn == 2 and mem.sw(COACH2) == 2):
        if mem.sw(SHOW_DEF_PLAY) != 0:
            return 0
        k = coach_think(e, dfn)
        if k != 0:
            return k
    return 0


def human_waits_off(mem):
    """0CB9:1774."""
    if mem.sw(PAUSE_FOR_KEY) != 1:
        return 0
    if mem.sw(PLAY_CLOCK) > mem.sw(HUMAN_LIMIT_OFF):
        return 0
    off = mem.sw(fv.OFFENSE)
    if not ((off == 1 and mem.sw(COACH1) == 1) or (off == 2 and mem.sw(COACH2) == 1)):
        return 0
    return 1 if mem.sw(OFF_STATE) == 0xA else 0


def human_waits_def(mem):
    """0CB9:17C1."""
    if mem.sw(PAUSE_FOR_KEY) != 1:
        return 0
    if mem.sw(PLAY_CLOCK) > mem.sw(HUMAN_LIMIT_DEF):
        return 0
    d = mem.sw(fv.DEFENSE)
    if not ((d == 1 and mem.sw(COACH1) == 1) or (d == 2 and mem.sw(COACH2) == 1)):
        return 0
    return 1 if mem.sw(DEF_STATE) == 0xA else 0


def computer_sub(e, team):
    """1A6D:53C9: the computer coach replaces the injured player: the best healthy
    player of the list who holds no other place, searching further positions ("next
    position") until there is one; the cursor to him; select."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    index = 0 if team == 1 else 1
    if mem.sw(OPT_NO_DELAY) != 0:
        wait = 0
    elif mem.sw(OPT_FAST) != 0:
        wait = 1
    else:
        wait = 0xA
    team_off = _team_off(team)
    side = roster.side_of(mem, team_off)
    first = roster.list_entry(mem, side, 0)
    while mem.sw(roster.SUB_PENDING + index * 2) != 0:
        k = mem.sw(roster.TARGET + side * 2)
        if k in (0x1E, 0x1F):
            if roster.position_of(mem, team_off, first) not in (0xA, 9):
                roster.roster_key(e, team_off, team, -3)
        while True:
            cand = []
            for i in range(1, mem.sw(roster.LIST_N + side * 2)):
                p = roster.list_entry(mem, side, i)
                if k < 0x1E:
                    d = roster.depth_slot(mem, team_off, p)
                else:
                    d = roster.kick_slot(mem, team_off, p)
                    if k == 0x20 and d == 0x21:
                        d = -1
                    elif k == 0x21 and d == 0x20:
                        d = -1
                    elif d == -1:
                        d = roster.depth_slot(mem, team_off, p)
                        if d != -1:
                            if 0xA < d < 0xE:
                                d = -1
                            elif d > 0x19 and d not in (0x1C, 0x1D):
                                d = -1
                if roster.is_injured(mem, index, p) == 0 and d == -1:
                    cand.append(p)
                    if len(cand) == 0xA:
                        break
            if cand:
                best = cand[0]
                bv = roster.rating_sum(mem, team_off, best)
                for p in cand:
                    v = roster.rating_sum(mem, team_off, p)
                    if v > bv:
                        bv, best = v, p
                break
            gametime.delay(mem, e.clock, wait * 2)
            roster.roster_key(e, team_off, team, -3)
        gametime.delay(mem, e.clock, wait * 2)
        i = 1
        while mem.sw(roster.LIST_N + side * 2) > i and roster.list_entry(mem, side, i) != best:
            i += 1
        roster.move_cursor(e, team_off, i)
        gametime.delay(mem, e.clock, wait * 2)
        roster.roster_key(e, team_off, team, -888)


# ---- the select loop (0E39)

def reset_shown(mem):
    """0E39:01DB."""
    if mem.sw(SUB_OFF) == 0:
        mem.set_w(SUB_OFF_SHOWN, 0)
    if mem.sw(SUB_DEF) == 0:
        mem.set_w(SUB_DEF_SHOWN, 0)
    mem.set_w(SHOW_DEF_PLAY, 0)
    mem.set_w(SHOW_OFF_PLAY, 0)


def _close_roster_windows(e, key):
    """0E39:026C."""
    mem = e.mem
    if key < 0:
        team = mem.sw(fv.DEFENSE)
    else:
        team = mem.sw(fv.OFFENSE)
    if team == 1 and mem.sw(ROSTER_WIN1) != 0:
        mem.set_w(ROSTER_WIN1, 0)
        roster.window_close(e, 1 + 0x1C8)
    elif team == 2 and mem.sw(ROSTER_WIN2) != 0:
        mem.set_w(ROSTER_WIN2, 0)
        roster.window_close(e, 2 + 0x1C8)


def _hide_play(e, key):
    """0E39:020C."""
    mem = e.mem
    if key < 0:
        if mem.sw(SHOW_DEF_PLAY) == 0:
            return
        mem.set_w(SHOW_DEF_PLAY, 0)
        team = mem.sw(fv.DEFENSE)
    else:
        if mem.sw(SHOW_OFF_PLAY) == 0:
            return
        mem.set_w(SHOW_OFF_PLAY, 0)
        team = mem.sw(fv.OFFENSE)
    roster.window_close(e, team + 0x70)
    _close_roster_windows(e, key)


def end_selection(e, team):
    """0E39:0502: the team's roster screen and play window are closed."""
    from .after import close_roster_window
    mem = e.mem
    team_off = _team_off(team)
    key = 0x3E7 if team == mem.sw(fv.OFFENSE) else -0x3E7
    if (team == mem.sw(fv.OFFENSE) and mem.sw(SUB_OFF) != 0) or (team == mem.sw(fv.DEFENSE) and mem.sw(SUB_DEF) != 0):
        roster.sub_done(e, team)                       # 120E:034E
    close_roster_window(e, team_off)
    _hide_play(e, key)


def _key_flags(mem):
    """0E39:13E4 / 139E: requests made with keys (none in these games)."""
    if mem.sw(IN_PLAY) != 0:
        for f in KEY_FLAGS:
            if mem.sw(f) != 0:
                raise NotPorted('a key request (DS:%04X)' % f)


def select_loop(e, dirn):
    """0E39:057B: tick the clocks and let the computer coaches think until one of
    them presses a key; returns the key (times dirn for the offense's side)."""
    mem = e.mem
    sw = mem.sw
    while True:
        if sw(SUB_OFF) == 0 and sw(SUB_DEF) == 0 and dirn != 0 and sw(TIMEOUT_UP) == 0:
            mem.set_w(PLAY_CLOCK_ON, 1)
        # 1586:0007: no key is ever waiting
        if dirn == 0:
            continue
        r = tick_play_clock(e)
        if r == -0x309 or (r == 0x309 and sw(fv.DOWN) == 4):
            return r
        tick_game_clock(e)
        if sw(SUB_OFF) != 0:
            off = sw(fv.OFFENSE)
            if sw(REPLAY_ALLOWED) == 0 or (off == 1 and sw(COACH1) == 2) or (off == 2 and sw(COACH2) == 2):
                computer_sub(e, off)
            continue
        if sw(SUB_DEF) != 0:
            d = sw(fv.DEFENSE)
            if sw(REPLAY_ALLOWED) == 0 or (d == 1 and sw(COACH1) == 2) or (d == 2 and sw(COACH2) == 2):
                computer_sub(e, d)
            continue
        if sw(QUIT) != 0:
            return 0
        _key_flags(mem)
        k = computer_ready(e)
        if k != 0:
            return k
        if sw(NO_TIME_CHECK) == 0 and sw(SUB_OFF_SHOWN) == 0 and sw(SUB_DEF_SHOWN) == 0:
            if gametime.clock_left_sec(mem) == 0:
                mem.set_w(TIME_UP, 1)
                return 0
        if human_waits_off(mem):
            return 0
        if human_waits_def(mem):
            return 0


# ---- the windows (0CB9)

def _far_byte(mem, base, k):
    """B[far W[base+2]:W[base] + k]."""
    return mem.far_sb((mem.uw(base) | mem.uw(base + 2) << 16) + k)


def choose_kick(mem, k, key):
    """0CB9:03A1: entry key of window k (kickoff 0, fourth down 3) as the play call;
    0 when there is no such entry."""
    t = WIN_TABLE + to_int16(k * 0x10)
    if key < 1 or not mem.sw(t + 6) >= key:
        return 0
    if mem.sw(SUB_DEF) != 0:
        return 0
    mem.set_w(rp.NEXT_PLAY_CALL, _far_byte(mem, t + 8, key - 1))
    return 1


def play_type(mem, index):
    """1295:01FD: word 2 of the play-directory entry (its play call), 0 outside."""
    if index < 0 or index >= mem.sw(PLAY_COUNT):
        return 0
    return mem.sw(PLAY_DIR + index * 0xC + 2)


def play_of(mem, k, key, kind):
    """0CB9:0B79: the playbook index of play key in window k."""
    if kind == 0x63:
        mem.set_w(OFF_PLAY_ROW, key)
        t = OFF_WINS + to_int16(k * 0x1C)
    else:
        mem.set_w(DEF_PLAY_ROW, key)
        t = DEF_WINS + to_int16(k * 0x1C)
    return _far_byte(mem, t + 0x14, key - 1)


def def_play_chosen(mem, k, key):
    """0CB9:0B3A."""
    mem.set_w(DEF_PLAY_IDX, play_of(mem, k - 5, key, 0x64))
    mem.set_w(LAST_DEF1 if mem.sw(fv.DEFENSE) == 1 else LAST_DEF2, mem.sw(DEF_PLAY_IDX))


def both_chosen(e, kind, ok, dk, a0, a1, oleft, dleft):
    """0CB9:0BEF: both plays are chosen: the windows close."""
    mem = e.mem
    end_selection(e, mem.sw(fv.DEFENSE))
    end_selection(e, mem.sw(fv.OFFENSE))
    if mem.sw(OPT_FAST) == 0 and mem.sw(roster.SHOW_CALLS) != 0:
        gametime.delay(mem, e.clock, 0x19)
    mem.set_w(LABELS_FAST, 1)
    gametime.delay(mem, e.clock, 15)
    roster.window_close(e, ok + 0x64 if kind == 0xA else ok)
    roster.window_close(e, dk)
    roster.window_close(e, a0 + 0x64)
    roster.window_close(e, a1 + 0x64)
    fv.draw_ball(mem, e.screen)
    mem.set_w(fv.WIN1, 0)
    mem.set_w(fv.WIN2, 0)
    blank = mem.ul(BLANK16)
    roster.play_label(e, blank, a0, oleft, 2)
    roster.play_label(e, blank, a1, dleft, 2)
    mem.set_w(LABELS_FAST, 0)
    return 0


def select_scrimmage(e, a0, a1):
    """0CB9:0441: the offense and the defense each choose a category (window a0 / a1),
    then a play in it."""
    mem = e.mem
    sw = mem.sw
    w = mem.set_w
    w(SCRIM_ARGS, a0)
    w(SCRIM_ARGS + 2, a1)
    dirn = 1 if sw(OFF_LEFT) != 0 else -1
    oleft = sw(OFF_LEFT)
    dleft = window_left(mem, 0x64)
    roster.play_window(e, 99, a0, oleft, 0xA)
    roster.play_window(e, 100, a1, dleft, 0xA)
    roster.play_label(e, mem.ul(OFF_NAME), a0, oleft, to_int16(sw(OFF_COLOR) * 0x10))
    roster.play_label(e, mem.ul(DEF_NAME), a1, dleft, to_int16(sw(DEF_COLOR) * 0x10))
    w(DEF_STATE, 0xA)
    w(OFF_STATE, 0xA)
    kind = ok = dk = n_off = n_def = None
    while True:
        key = select_loop(e, dirn)
        if sw(QUIT) != 0 or sw(TIME_UP) != 0:
            return
        if sw(GAME_OVER) != 0 or sw(GAME_OVER2) != 0:
            return
        if key == -0x309:
            return
        if key == 0x309:
            close_all_windows(e)
            return
        if sw(PAUSE_FOR_KEY) == 1:
            off, d = sw(fv.OFFENSE), sw(fv.DEFENSE)
            if sw(PLAY_CLOCK) <= sw(HUMAN_LIMIT_OFF) and ((off == 1 and sw(COACH1) == 1) or (off == 2 and sw(COACH2) == 1)):
                raise NotPorted('a human offense at the play clock limit')
            if sw(PLAY_CLOCK) <= sw(HUMAN_LIMIT_DEF) and ((d == 1 and sw(COACH1) == 1) or (d == 2 and sw(COACH2) == 1)):
                raise NotPorted('a human defense at the play clock limit')
        if key in (0x3E7, -0x3E7):
            raise NotPorted('select key %d (the roster screen)' % key)
        if key > 0:
            if sw(OFF_STATE) == 0xA and key < 7:
                w(OFF_STATE, 0xB)
                ok = key - 1
                if key == 6:
                    ok = 4
                    kind = 10
                else:
                    kind = 0xB
                set_entry(mem, 0x63, ok, kind)
                if kind == 0xB:
                    n_off = sw(OFF_WINS + ok * 0x1C + 0xA)
                else:
                    n_off = sw(WIN_TABLE + ok * 0x10 + 6)
                roster.play_window(e, 0x63, ok, oleft, kind)
            elif sw(OFF_STATE) == 0xB and not key > n_off:
                w(OFF_STATE, 0xC)
                set_done(mem, 99, 1)
                if kind == 0xB:
                    w(rp.NEXT_PLAY_CALL, play_type(mem, _far_byte(mem, OFF_WINS + ok * 0x1C + 0x14, key - 1)))
                else:
                    w(rp.NEXT_PLAY_CALL, _far_byte(mem, WIN_TABLE + ok * 0x10 + 8, key - 1))
                w(OFF_PLAY_IDX, play_of(mem, ok, key, 0x63))
                w(LAST_OFF1 if sw(fv.OFFENSE) == 1 else LAST_OFF2, sw(OFF_PLAY_IDX))
                roster.play_label(e, _dsptr(mem, OFFENSE_SELECTED), a0, oleft, sw(OFF_COLOR))
                if sw(OFF_STATE) == 0xC and sw(DEF_STATE) == 0xC:
                    return both_chosen(e, kind, ok, dk, a0, a1, oleft, dleft)
                w(WAS_RUNNING, sw(CLOCK_RUNNING))
                w(CLOCK_RUNNING, 0)
        elif key < 0:
            key = -key
            if sw(DEF_STATE) == 0xA and key <= 4:
                w(DEF_STATE, 0xB)
                dk = key + 5 - 1
                set_entry(mem, 100, dk, 0xB)
                n_def = sw(DEF_WINS + (key - 1) * 0x1C + 0xA)
                w(DEF_PLAYS_N, n_def)
                roster.play_window(e, 100, dk, dleft, 0xB)
            elif sw(DEF_STATE) == 0xB and not key > n_def:
                w(DEF_STATE, 0xC)
                set_done(mem, 100, 1)
                roster.play_label(e, _dsptr(mem, DEFENSE_SELECTED), a1, dleft, sw(DEF_COLOR))
                def_play_chosen(mem, dk, key)
                if sw(OFF_STATE) == 0xC and sw(DEF_STATE) == 0xC:
                    return both_chosen(e, kind, ok, dk, a0, a1, oleft, dleft)
        else:
            return


def select_plays(e):
    """0CB9:0008."""
    mem = e.mem
    sw = mem.sw
    w = mem.set_w
    off, dfn = sw(fv.OFFENSE), sw(fv.DEFENSE)
    w(OFF_NAME, rp.TEAM_NAME1 if off == 1 else rp.TEAM_NAME2)
    w(OFF_NAME + 2, mem.dseg)
    w(OFF_COLOR, rp.arrow_side(mem, off))
    w(DEF_NAME, rp.TEAM_NAME1 if dfn == 1 else rp.TEAM_NAME2)
    w(DEF_NAME + 2, mem.dseg)
    w(DEF_COLOR, rp.arrow_side(mem, dfn))
    w(DONE2, 0)
    w(DONE1, 0)
    reset_shown(mem)
    if sw(SUB_OFF) == 0 and sw(SUB_DEF) == 0 and sw(TIMEOUT_UP) == 0:
        w(PLAY_CLOCK_ON, 1)
    w(OFF_LEFT, window_left(mem, 0x63))
    if sw(OFF_LEFT) != 0:
        dirn = 1
        w(DIR_OFF, -1)
        w(DIR_DEF, 1)
    else:
        dirn = -1
        w(DIR_OFF, 1)
        w(DIR_DEF, -1)
    w(KICK_SELECT, 1)
    w(OFF_STATE, 10)
    w(IN_PLAY, 1)
    w(TIME_UP, 0)
    w(CALLWIN1, 0)
    w(CALLWIN2, 0)
    w(fv.WIN1, 0)
    w(fv.WIN2, 0)
    sit = sw(fv.SITUATION)
    if sit == 1:
        w(CLOCK_RUNNING, 0)
        fv.show_yard_line(mem, e.screen)
        w(KICK_SELECT, 0)
        set_highlight(mem, 0, -0x11)
        roster.play_window(e, 99, 0, sw(OFF_LEFT), 0xA)
        roster.play_label(e, mem.ul(OFF_NAME), 0, sw(OFF_LEFT), to_int16(sw(OFF_COLOR) * 0x10))
        while True:
            key = select_loop(e, dirn)
            if sw(QUIT) != 0 or sw(TIME_UP) != 0:
                break
            if sw(GAME_OVER) != 0 or sw(GAME_OVER2) != 0:
                return
            if choose_kick(mem, 0, key) != 0:
                roster.window_close(e, 0x64)
                w(CLOCK_RUNNING, 1)
                break
    elif sit == 2:
        w(WAS_RUNNING, sw(CLOCK_RUNNING))
        set_highlight(mem, 1, 2)
        select_scrimmage(e, 1, 2)
        if sw(GAME_OVER) != 0 or sw(GAME_OVER2) != 0:
            return
        if sw(WAS_RUNNING) != 0:
            w(CLOCK_RUNNING, 1)
        if sw(fv.SITUATION) == 3:
            return select_plays(e)
    elif sit == 3:
        set_highlight(mem, 3, -0x11)
        roster.play_window(e, 99, 3, sw(OFF_LEFT), 0xA)
        roster.play_label(e, mem.ul(OFF_NAME), 3, sw(OFF_LEFT), to_int16(sw(OFF_COLOR) * 0x10))
        while True:
            key = select_loop(e, dirn)
            if sw(QUIT) != 0 or sw(TIME_UP) != 0:
                break
            if sw(GAME_OVER) != 0 or sw(GAME_OVER2) != 0:
                return
            if key == 1:
                roster.window_close(e, 0x67)
                w(fv.SITUATION, 2)
                return select_plays(e)
            if choose_kick(mem, 3, key) != 0:
                roster.window_close(e, 0x67)
                break
    elif sit == 4:
        w(rp.NEXT_PLAY_CALL, 0x15)
    elif sit == 5:
        w(rp.NEXT_PLAY_CALL, 0x14)
    if sw(QUIT) != 0 or sw(TIME_UP) != 0:
        w(TIME_UP, 0)
        close_all_windows(e)
        e.screen.set_color(2)
        blank = mem.far_cstr(mem.ul(BLANK16))
        e.screen.print_at(blank, 23, 2)
        e.screen.print_at(blank, 23, 0x3C)
    w(IN_PLAY, 0)
    fv.draw_ball(mem, e.screen)
