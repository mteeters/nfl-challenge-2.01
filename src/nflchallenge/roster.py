"""The roster screen and the injury substitutions (overlay 0, segment 1A6D, and its root
helpers in 115C, 120E, 130A, 0E39, 0CB9).

A computer coach substitutes through the same roster screen a human uses: it sends the
screen's key handler (roster_key, 1A6D:23B2) "next position" and "select" and moves the
cursor (1A6D:3BD2), with waits between the steps. The screen keeps its state per side
(the half of the screen the team's roster shows on, side_of):

    DS:863F  state: -1 nothing chosen; 0/1 replacing at a depth-chart entry, 3/4 at a
             kicking-team entry, 9 a special-teams player only
    DS:863B  the depth-chart entry being filled (0-33), -1 none
    DS:853F  the number of players in the list; DS:8519 the list (19 bytes per side)
    DS:8543  the list entry of the player being replaced; DS:8555 the cursor
    DS:8643  the position counter of next_position; DS:4540 the page (byte); DS:457A
             a substitute is being chosen

The screen's drawing is not kept (see nflchallenge.screen): the rows of the roster are
drawn into off-screen buffers (DS:4518) that only the screen reads, so only the text and
the bookkeeping are ported.
"""
from . import overlays as _overlays
from . import fieldview as fv
from . import gametime
from . import report as rp
from . import specials as sp
from .loaders import TEAM1, TEAM2
from .report import NotPorted
from .rng import to_int16
from .screen import itoa
from .situation import game_elapsed_sec

SIDE_TEAM1, SIDE_TEAM2 = 0x83CD, 0x83FE
COACH1, COACH2 = 0x83CB, 0x83FC
ROSTER_SIZE, ROSTER_SIZE1, ROSTER_SIZE2 = 0x4512, 0x4514, 0x4516
INJ_COUNT, INJ_PLAYER, INJ_RETURN, INJ_POSITION = 0x8601, 0x85B1, 0x85D9, 0x8605
SUB_PENDING = 0x4542
STATE, TARGET, LIST_N, LIST, CHOSEN, CURSOR = 0x863F, 0x863B, 0x853F, 0x8519, 0x8543, 0x8555
COUNTER, PAGE, CHOOSING = 0x8643, 0x4540, 0x457A
LIST_DIRTY = 0x8547
WIN_SIZE_SAVED, WIN_SIDE = 0x854D, 0x8549
MSG1, MSG2, MSG3, MSG_COLOR = 0x862D, 0x8631, 0x8635, 0x8639
INJ_WIN_H, INJ_WIN_W = 0x8647, 0x8649
INJ_MSGS = 0x4546              # far pointers: SERIOUS, MODERATE, MINOR, SHAKEN, READY,
#                                INJURY, UP, TO PLAY, and the five "Out ..." lines
BOX_STYLE = 0x5166
ROW_COLOR = 0x5164
POS_NAMES, DEPTH_NAMES, DEPTH_INDEX, DEPTH_NAMES2 = 0x4300, 0x43A0, 0x4434, 0x447E
POS_OF_DEPTH = 0x435C          # word per depth-chart entry 0-33: the position it takes
SPECIAL_TEAMS = 0x6B61
SUB_OFF, SUB_DEF = 0x4217, 0x4219          # a substitution is waiting (offense / defense)
SUB_OFF_SHOWN, SUB_DEF_SHOWN = 0x68F7, 0x68F9
REPLAY_ALLOWED = 0x41D3
OPT_FAST, OPT_NO_DELAY = 0x44B2, 0x44B0
POPUPS = 0x84A1
CFG_COLOR = 0x41A9

# play-call windows (0CB9): deferred while a substitution is waiting
DEFER1, DEFER2 = 0x41AF, 0x41B1
DEFER1_ARGS, DEFER2_ARGS = 0x68D1, 0x68D9
WIN_TABLE = 0x4157             # 16 bytes per window: row, width, height, ...
OFF_WINS, DEF_WINS = 0x6793, 0x681F
SHOW_CALLS = 0x41C3
CALLS_SHOWN1, CALLS_SHOWN2 = 0x449C, 0x449E
LABELS_FAST = 0x41AD
CALLWIN1, CALLWIN2 = 0x4130, 0x4132       # the offense's / defense's play-call window is up


def sound(mem, freq, dur):
    """130A:09DF (sound only)."""
    sp._sound(mem, freq, dur)


def rec(team_off, player):
    """The player's record in the team structure."""
    return team_off + 2 + to_int16(player * 0xF)


def index_of(team_off):
    return 0 if team_off == TEAM1 else 1


def side_of(mem, team_off):
    """120E:0541: 0 if the team's roster is on the left half of the screen, else 1."""
    if team_off == TEAM1:
        return 0 if mem.sw(SIDE_TEAM1) == -1 else 1
    return 0 if mem.sw(SIDE_TEAM2) == -1 else 1


def side_of_team(mem, team):
    return side_of(mem, TEAM1 if team == 1 else TEAM2)


def depth_byte(mem, team_off, k):
    return mem.sb(team_off + 0x2E1 + k)


def set_depth(mem, team_off, k, v):
    mem.set_b(team_off + 0x2E1 + k, v)


def depth_slot(mem, team_off, player):
    """120E:0424."""
    for k in range(0x1D, -1, -1):
        if depth_byte(mem, team_off, k) == player:
            return k
    return -1


def kick_slot(mem, team_off, player):
    """120E:0464."""
    for k in range(0x21, 0x1D, -1):
        if depth_byte(mem, team_off, k) == player:
            return k
    return -1


def special_slot(mem, team_off, player):
    """115C:0748: the player's place among the team's special-teams players, or -1."""
    index = index_of(team_off)
    for k in range(0xA):
        if mem.sw(SPECIAL_TEAMS + index * 0x14 + k * 2) == player:
            return k
    return -1


def is_injured(mem, index, player):
    """120E:02F3."""
    for k in range(mem.sw(INJ_COUNT + index * 2)):
        if mem.sw(INJ_PLAYER + index * 0x14 + k * 2) == player:
            return 1
    return 0


def position_of(mem, team_off, player):
    """115C:07AF."""
    return mem.sb(rec(team_off, player) + 1)


def depth_name(mem, k):
    """115C:0825: the far pointer to the label of depth-chart entry k."""
    for i in range(0x25):
        if mem.sw(DEPTH_INDEX + i * 2) == k:
            return mem.ul(DEPTH_NAMES + i * 4)
    raise NotPorted('depth_name: no label for entry %d (the original returns -1)' % k)


def depth_name2(mem, team_off, k):
    """115C:087F: the label of a shared entry (nose tackle, middle linebackers, the second
    returner), or 0 when the entry's player is in neither of its places."""
    i = -1
    base = team_off + 0x2E1
    if k == 28:
        if mem.sb(base + k) == mem.sb(base + 0xF):
            i = 0
        elif mem.sb(base + k) == mem.sb(base + 0x10):
            i = 1
    elif k == 29:
        if mem.sb(base + k) == mem.sb(base + 0x13):
            i = 2
        elif mem.sb(base + k) == mem.sb(base + 0x14):
            i = 3
    elif k == 33:
        if mem.sb(base + k) == mem.sb(base + 0x20):
            i = 4
    elif k == 32:
        if mem.sb(base + k) == mem.sb(base + 0x21):
            i = 4
    if i < 0:
        return 0
    return mem.ul(DEPTH_NAMES2 + i * 4)


def _text(mem, ptr):
    if ptr == 0:
        raise NotPorted('a null label pointer printed')
    return mem.far_cstr(ptr)


def next_position(pos, c, leftover=None):
    """120E:015B (see after.next_position)."""
    from .after import next_position as np
    return np(pos, c, leftover)


# The word 120E:015B divides by for position 13: the stack slot below its saved BP was last
# written by 1A6D:1B30's call of the switch helper 13F3:07DC (its return offset, 1A6D:1B6B;
# the helper pops it and pushes only two words), the call injury_apply makes just before.
LEFTOVER_1B30 = 0x1B6B


# ---- windows (130A)

def window_open(e, row, col, height, width, ident):
    """130A:0338: a slot of the window table, with the saved screen's buffer."""
    mem = e.mem
    p = POPUPS
    for _ in range(0xA):
        if mem.sb(p) == 0:
            mem.set_b(p, 1)
            mem.set_w(p + 1, ident)
            mem.set_b(p + 3, row)
            mem.set_b(p + 4, col)
            mem.set_b(p + 5, height)
            mem.set_b(p + 6, width)
            mem.set_l(p + 7, mem.malloc(to_int16(width * height) * 2))
            return
        p += 0xB
    raise NotPorted('no free window slot (the original stops)')


def window_is_open(mem, ident):
    """130A:0503: the open flag of the first slot with this id."""
    p = POPUPS
    for _ in range(0xA):
        if mem.sw(p + 1) == ident:
            return 1 if mem.sb(p) != 0 else 0
        p += 0xB
    return 0


def window_close(e, ident):
    """130A:046B."""
    sp.popup_close(e, ident)


# ---- substitution flags and the play-call windows (0E39, 0CB9)

def sub_done(e, team):
    """0E39:0048: the team's substitution is over; when neither team waits any more, the
    ball marker and the deferred play-call windows are drawn."""
    mem = e.mem
    if mem.sw(SUB_DEF) != 0 and team == mem.sw(fv.DEFENSE):
        mem.set_w(SUB_DEF, 0)
        mem.set_w(SUB_DEF_SHOWN, 0)
    elif mem.sw(SUB_OFF) != 0 and team == mem.sw(fv.OFFENSE):
        mem.set_w(SUB_OFF, 0)
        mem.set_w(SUB_OFF_SHOWN, 0)
    if mem.sw(SUB_OFF) == 0 and mem.sw(SUB_DEF) == 0:
        if mem.sw(SUB_OFF_SHOWN) == 0 and mem.sw(SUB_DEF_SHOWN) == 0:     # 0E39:00A5
            fv.erase_ball(mem, e.screen)
            fv.draw_ball(mem, e.screen)
        deferred_windows(e)


def sub_wait(mem, team):
    """0E39:00CA: the team has a substitution waiting."""
    if (team == 1 and mem.sw(fv.OFFENSE) == 1) or (team == 2 and mem.sw(fv.OFFENSE) == 2):
        mem.set_w(SUB_OFF_SHOWN, 1)
        mem.set_w(SUB_OFF, 1)
    else:
        mem.set_w(SUB_DEF_SHOWN, 1)
        mem.set_w(SUB_DEF, 1)


def deferred_windows(e):
    """0CB9:0E67."""
    mem = e.mem
    if mem.sw(DEFER1) != 0:
        a = [mem.sw(DEFER1_ARGS + 2 * k) for k in range(4)]
        play_window(e, *a)
    mem.set_w(DEFER1, 0)
    if mem.sw(DEFER2) != 0:
        ptr = mem.uw(DEFER2_ARGS) | mem.uw(DEFER2_ARGS + 2) << 16
        play_label(e, ptr, mem.sw(DEFER2_ARGS + 4), mem.sw(DEFER1_ARGS + 4), mem.sw(DEFER2_ARGS + 6))
    mem.set_w(DEFER2, 0)


def play_window(e, kind, k, left, a3):
    """0CB9:0EBE: a play-call window (kind 0x63 offense, 0x64 defense); deferred while a
    substitution of that side waits."""
    mem = e.mem
    w = mem.set_w
    if (kind == 0x63 and mem.sw(SUB_OFF) != 0) or (kind == 0x64 and mem.sw(SUB_DEF) != 0):
        w(DEFER1_ARGS, kind)
        w(DEFER1_ARGS + 2, k)
        w(DEFER1_ARGS + 4, left)
        w(DEFER1_ARGS + 6, a3)
        w(DEFER1, 1)
        return
    if mem.sw(OPT_FAST) != 0:
        return
    team = mem.sw(fv.OFFENSE) if kind == 0x63 else mem.sw(fv.DEFENSE)
    shown = 1 if ((team == 1 and mem.sw(CALLS_SHOWN1) != 0) or (team == 2 and mem.sw(CALLS_SHOWN2) != 0)) else 0
    col = 0 if left != 0 else 0x3A
    if a3 == 0xA:
        t = WIN_TABLE + to_int16(k * 0x10)
        if kind == 0x63:
            e.screen.set_color(2 if k == 4 else rp.arrow_side(mem, mem.sw(fv.OFFENSE)))
        else:
            e.screen.set_color(rp.arrow_side(mem, mem.sw(fv.DEFENSE)))
        draw = 0
        if kind == 0x63 and k == 4:
            if mem.sw(SHOW_CALLS) != 0 and shown != 0:
                hi = to_int16(col - 1 + mem.sw(t + 2))
                if fv._covered(mem, col, hi):
                    fv.erase_ball(mem, e.screen)
                draw = 1
                w(CALLWIN1, 1)
                w(fv.WIN1, 1)
                w(0x4136, mem.sw(t))
                w(fv.WIN1_LO, col)
                w(fv.WIN1_HI, hi)
            else:
                w(CALLWIN1, 0)
        else:
            draw = 1
        if draw:
            sp.popup_open(e, mem.sw(t), col, mem.sw(t + 4), mem.sw(t + 2), -2, 0, k + 0x64)
        return
    if mem.sw(SHOW_CALLS) != 0 and shown != 0:
        t = (OFF_WINS + to_int16(k * 0x1C)) if kind == 0x63 else (DEF_WINS + to_int16((k - 5) * 0x1C))
        hi = to_int16(col - 1 + mem.sw(t + 2))
        if fv._covered(mem, col, hi):
            fv.erase_ball(mem, e.screen)
        window_open(e, mem.sw(t), col, mem.sw(t + 4), mem.sw(t + 2), k)          # 130A:02C6
        if left != 0 and mem.sw(t + 0xA) == 0xA:
            e.screen.set_color(mem.sw(t + 0xE))
            e.screen.print_at(b'1', 13, 1)
        if kind == 0x63:
            w(CALLWIN1, 1)
            w(fv.WIN1, 1)
            w(0x4136, mem.sw(t))
            w(fv.WIN1_LO, col)
            w(fv.WIN1_HI, hi)
        else:
            w(CALLWIN2, 1)
            w(fv.WIN2, 1)
            w(0x413E, mem.sw(t))
            w(fv.WIN2_LO, col)
            w(fv.WIN2_HI, hi)
    elif kind == 0x63:
        w(CALLWIN1, 0)
    else:
        w(CALLWIN2, 0)


def play_label(e, ptr, k, left, color):
    """0CB9:1227: a play name on its window (deferred like play_window)."""
    mem = e.mem
    w = mem.set_w
    if mem.sw(DEFER1) != 0 and mem.sw(DEFER1_ARGS + 4) == left:
        w(DEFER2_ARGS + 4, k)
        w(DEFER1_ARGS + 4, left)
        w(DEFER2_ARGS + 6, color)
        w(DEFER2_ARGS, ptr & 0xFFFF)
        w(DEFER2_ARGS + 2, ptr >> 16)
        w(DEFER2, 1)
        return
    if mem.sw(OPT_FAST) != 0 and mem.sw(LABELS_FAST) == 0:
        return
    t = WIN_TABLE + to_int16(k * 0x10)
    col = 0 if left != 0 else 0x3A
    text = mem.far_cstr(ptr)
    n = len(text)
    if color < 0x10:
        row = to_int16(mem.sw(t) + mem.sw(t + 4) + 2)
        col = to_int16(col + 1)
    else:
        row = mem.sw(t)
        col = to_int16(fv.div(mem.sw(t + 2), 2) + col - fv.div(n, 2) - 1)
    e.screen.gotoxy(row, col)
    e.screen.set_color(color)
    e.screen.putch(0x20)
    e.screen.print_at(text, row, to_int16(col + 1))
    e.screen.gotoxy(row, to_int16(n + col + 1))
    e.screen.putch(0x20)


# ---- the roster rows (drawn off screen)

def draw_row(e, team_off, player, side):
    """1A6D:0BEF: the player's row: number, position, height, weight, year, speed, the
    five ratings, name, status."""
    mem = e.mem
    scr = e.screen
    r = rec(team_off, player)
    pos = mem.sb(r + 1)
    scr.print_at(b'      ', 0, 0)
    scr.print_at(itoa(mem.sb(r)), 0, 0)
    scr.print_at(mem.far_cstr(mem.ul(POS_NAMES + pos * 4)), 0, 4)
    scr.print_at(b'     ', 0, 0)
    h = mem.sb(r + 2)
    feet = h // 0xC if h >= 0 else -((-h) // 0xC)
    buf = bytearray(itoa(feet)) + b'\0'
    buf[1:2] = b'-'
    buf = buf[:2] + itoa(to_int16(h - feet * 0xC)) + b'\0'
    scr.print_at(bytes(buf[:buf.index(0)]), 0, 0)
    scr.print_at(itoa(mem.ub(r + 3) + 0x96), 0, 6)
    yr = mem.sb(r + 4)
    scr.print_at(itoa(yr) if yr >= 0xA else b' ' + itoa(yr), 0, 0xB)
    sp_ = bytearray(itoa(mem.sb(r + 5))) + b'\0\0\0'
    sp_[2] = sp_[1]
    sp_[1] = 0x2E
    sp_[3] = 0
    scr.print_at(bytes(sp_[:sp_.index(0)]), 0, 0xF)
    for k in range(5):
        v = mem.sb(r + 6 + k)
        scr.print_at(itoa(v) if v > 0x32 else b'..', 0, k * 4)
    scr.print_at(b' ' * 18, 0, 0)
    name = mem.far_cstr(mem.ul(r + 0xB))
    scr.print_at(name if len(name) > 0 else b'Not Available', 0, 0)
    scr.print_at(b'       ', 0, 0)


def draw_status(e, player, side, index):
    """1A6D:0FF9: the injury status of a player on the list (Game, Half, Minor, Shaken)."""
    mem = e.mem
    back = 0
    for k in range(mem.sw(INJ_COUNT + index * 2)):
        if mem.sw(INJ_PLAYER + index * 0x14 + k * 2) == player:
            back = mem.sw(INJ_RETURN + index * 0x14 + k * 2)
    if back <= 0:
        return
    now = game_elapsed_sec(mem)
    ot = second = 0
    if now > 0xE10:
        ot = second = 1
    elif now > 0x708:
        second = 1
    e.screen.set_color(0xF)
    if back == 0x1388:
        text = b' Game  '
    elif to_int16(second * 0x708 + 0x708 + ot * 0x384) == back:
        text = b' Half  '
    elif not to_int16(now + 0x12D) >= back:
        text = b' Minor '
    elif back > now:
        text = b' Shaken'
    else:
        raise NotPorted('injury status of a player past his return time (an unset local)')
    e.screen.print_at(text, 0, 0)


def place(e, team_off, player, k, side):
    """1A6D:3D7C: put the player at depth-chart entry k (a shared entry also fills its
    first free place) and redraw his row with his entries."""
    mem = e.mem
    scr = e.screen
    if k == 0x1C:
        set_depth(mem, team_off, 0xF if depth_byte(mem, team_off, 0xF) == depth_byte(mem, team_off, 0x1C) else 0x10, player)
    elif k == 0x1D:
        set_depth(mem, team_off, 0x13 if depth_byte(mem, team_off, 0x13) == depth_byte(mem, team_off, 0x1D) else 0x14, player)
    set_depth(mem, team_off, k, player)
    draw_row(e, team_off, player, side)
    d = depth_slot(mem, team_off, player)
    if d != -1:
        if d < 0xE:
            scr.set_color(0xC)
        elif d < 0x1E:
            scr.set_color(3)
        if d in (0x1C, 0x1D):
            scr.print_at(_text(mem, depth_name2(mem, team_off, d)), player, 0)
        else:
            scr.print_at(_label(mem, d, 4), player, 0)
    d = kick_slot(mem, team_off, player)
    if d != -1:
        scr.set_color(5)
        if d in (0x21, 0x20) and depth_name2(mem, team_off, d) != 0:
            scr.print_at(_text(mem, depth_name2(mem, team_off, d)), player, 5)
        else:
            scr.print_at(_label(mem, d, 2), player, 5)


def _label(mem, k, width):
    """A depth label padded with blanks to at least width (3D7C)."""
    s = bytearray(_text(mem, depth_name(mem, k)))
    while len(s) < width:
        s.append(0x20)
    return bytes(s)


def target_label(e, row, side, k, team_off):
    """1A6D:1E71: the label of the entry being filled, next to the cursor."""
    mem = e.mem
    if k == -1:
        return
    shift = 0
    if k < 0xE:
        e.screen.set_color(0x8C)
    elif k < 0x1E:
        e.screen.set_color(0x83)
    else:
        e.screen.set_color(0x85)
        shift = 5
    if k in (0x1C, 0x1D):
        s = _text(mem, depth_name2(mem, team_off, k))
    else:
        s = bytearray(_text(mem, depth_name(mem, k)))
        if k < 0x1E:
            while len(s) < 4:
                s.append(0x20)
            s = s[:4]
        s = bytes(s)
    e.screen.print_at(s, to_int16(row + 3 + 4), to_int16(side * 0x28 + 0x1F + shift))


# ---- the list of players on the roster screen

def list_clear(mem, side):
    """1A6D:3CF8."""
    mem.set_w(LIST_N + side * 2, 0)


def list_add(mem, player, side):
    """1A6D:3D15: append the player (19 at most); returns the new count."""
    n = mem.sw(LIST_N + side * 2)
    if n == 0x13:
        return 0x13
    mem.set_b(LIST + side * 0x13 + n, player)
    mem.set_w(LIST_N + side * 2, n + 1)
    return n + 1


def list_entry(mem, side, k):
    return mem.sb(LIST + side * 0x13 + k)


def roster_header(e, team, side):
    """1A6D:347B: the team name and the column titles."""
    mem = e.mem
    scr = e.screen
    c = side * 0x28
    scr.set_color(0xE)
    name = rp.team_name(mem, team)
    scr.print_at(name, 4, to_int16(c + 0x14 - fv.div(len(name), 2)))
    scr.set_color(2)
    scr.print_at(b'No.', 5, c + 3)
    scr.print_at(b'Pos', 5, c + 7)
    page = mem.sb(PAGE + side)
    if page == 0:
        for t, x in ((b'Ht.', 0xB), (b'Wt.', 0x11), (b'Yr.', 0x16), (b'Spd.', 0x1A)):
            scr.print_at(t, 5, c + x)
    elif page == 1:
        for t, x in ((b'Run', 0xB), (b'Rcv', 0xF), (b'Blk', 0x13), (b'Pss', 0x17), (b'Kck', 0x1B)):
            scr.print_at(t, 5, c + x)
    else:
        scr.print_at(b' ' * 19, 5, c + 0xB)
        scr.print_at(b'Player Names', 5, c + 0xB)
    scr.print_at(b'Strt', 5, c + 0x1F)
    scr.print_at(mem.cstr(0x0EA6), 5, c + 0x24)


def roster_window(e, team_off, height, side):
    """1A6D:3328: open the roster window of a side (the team's, or the opponent's)."""
    mem = e.mem
    c = side * 0x28
    team = mem.sw(team_off)
    if side_of(mem, team_off) != side:
        team = 2 if team == 1 else 1
    if (team == mem.sw(fv.OFFENSE) and mem.sw(0x68F3) != 0) or (team == mem.sw(fv.DEFENSE) and mem.sw(0x68F5) != 0):
        window_close(e, team + 0x70)
    e.screen.set_color(6)
    sp.popup_open(e, 3, c, height, 0x26, -2, 0x20, team + 0x4B)
    roster_header(e, mem.sw(team_off), side)
    if mem.sw(team_off) != team:
        e.screen.set_color(0x60)
        e.screen.print_at(b' OPPONENT ', 3, c + 0x13 - 4)
    return c


def show_roster(e, team_off, other):
    """1A6D:117E: the roster window of the team (or of its opponent)."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    side = side_of(mem, team_off)
    if other:
        team_off = TEAM2 if team_off == TEAM1 else TEAM1
    mem.set_w(ROSTER_SIZE, mem.sw(ROSTER_SIZE1 if team_off == TEAM1 else ROSTER_SIZE2))
    mem.set_w(WIN_SIZE_SAVED + side * 2, mem.sw(ROSTER_SIZE))
    roster_window(e, team_off, 0x13, side)
    mem.set_w(WIN_SIDE + side * 2, side_of(mem, team_off))


def close_list(e, team_off):
    """1A6D:3418."""
    e.mem.set_w(LIST_DIRTY, 1)
    window_close(e, e.mem.sw(team_off) + 0x4B)


def leave_roster(e, team_off):
    """1A6D:3435: close the list and show the whole roster."""
    mem = e.mem
    team = mem.sw(team_off)
    window_close(e, team + 0x4B)
    if team == mem.sw(fv.OFFENSE):
        mem.set_w(SUB_OFF_SHOWN, 1)
    else:
        mem.set_w(SUB_DEF_SHOWN, 1)
    show_roster(e, team_off, 0)


def build_list(e, team_off, player, pos, side):
    """1A6D:1B83: the list of players of a position (pos < 0: the position after or
    before the player's), with the player first."""
    mem = e.mem
    team = mem.sw(team_off)
    mem.set_w(ROSTER_SIZE, mem.sw(ROSTER_SIZE1 if team == 1 else ROSTER_SIZE2))
    n = mem.sw(ROSTER_SIZE)
    if pos < 0:
        how = pos
        pos = position_of(mem, team_off, player)
        if how == -1:
            pos = (pos + 1) % 0xB
        elif pos != 0:
            pos -= 1
        else:
            pos = 0xA
        for k in range(n):
            if position_of(mem, team_off, k) == pos:
                player = k
                break
    if mem.sw(LIST_DIRTY) == 0 and ((team == mem.sw(fv.OFFENSE) and mem.sw(SUB_OFF) != 0)
                                    or (team == mem.sw(fv.DEFENSE) and mem.sw(SUB_DEF) != 0)):
        if mem.sw(STATE + side * 2) != -1:
            mem.set_w(CHOSEN + side * 2, mem.sw(CURSOR + side * 2))
    else:
        mem.set_w(LIST_DIRTY, 0)
        mem.set_w(CHOSEN + side * 2, 0)
        list_clear(mem, side)
        count = list_add(mem, player, side)
        if pos in (9, 0xA):
            for k in range(n):
                if k != player and position_of(mem, team_off, k) == pos:
                    count = list_add(mem, k, side)
            for k in range(n):
                if k == player:
                    continue
                if position_of(mem, team_off, k) in (9, 0xA):
                    continue
                if mem.sb(rec(team_off, k) + 6 + 4) <= 0x32:
                    continue
                count = list_add(mem, k, side)
        elif pos != 0xD:
            for k in range(n):
                if k != player and position_of(mem, team_off, k) == pos:
                    count = list_add(mem, k, side)
        roster_window(e, team_off, to_int16(count + 1 + 2), side)
    if pos != 0xD:
        target_label(e, mem.sw(CHOSEN + side * 2), side, mem.sw(TARGET + side * 2), team_off)


def can_play(pos, k):
    """1A6D:41E1: a player of position code pos may fill depth-chart entry k."""
    if k in (0, 1, 3, 4):
        return 1 if pos in (0, 1) else 0
    if k == 2:
        return 1 if pos == 1 else 0
    if k in (5, 6, 7, 8, 9, 11, 12, 13):
        return 1 if pos in (2, 3, 4) else 0
    if k == 10:
        return 1 if pos == 5 else 0
    if k in (14, 15, 16, 17, 28):
        return 1 if pos == 6 else 0
    if k in (18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 29):
        return 1 if pos in (7, 8) else 0
    if k == 30:
        return 1 if pos != 0xA else 0
    if k == 31:
        return 1 if pos != 9 else 0
    if k in (32, 33):
        return 1 if pos in (2, 3, 4, 8) else 0
    return 0


def try_select(e, team_off, row, index, side):
    """1A6D:1F77: put the player in list entry row at the entry being filled (swapping
    places when he holds another one); 0 when he cannot."""
    mem = e.mem
    newp = list_entry(mem, side, row)
    if mem.sw(STATE + side * 2) == -1:
        d = depth_slot(mem, team_off, newp)
        if d == -1:
            d = kick_slot(mem, team_off, newp)
        return 0 if d == -1 else 1
    old = list_entry(mem, side, mem.sw(CHOSEN + side * 2))
    k = mem.sw(TARGET + side * 2)
    if k == 0x1C:
        pair = 0xF if depth_byte(mem, team_off, 0xF) == old else 0x10
    elif k == 0x1D:
        pair = 0x13 if depth_byte(mem, team_off, 0x13) == old else 0x14
    else:
        pair = -1
    d = depth_slot(mem, team_off, newp) if k < 0x1E else kick_slot(mem, team_off, newp)
    if d == 0x1C:
        dpair = 0xF if depth_byte(mem, team_off, 0xF) == newp else 0x10
    elif d == 0x1D:
        dpair = 0x13 if depth_byte(mem, team_off, 0x13) == newp else 0x14
    elif d == 0x21 and depth_byte(mem, team_off, 0x20) == newp:
        dpair = 0x20
    else:
        dpair = -1
    if is_injured(mem, index, newp) != 0:
        return 0
    if can_play(position_of(mem, team_off, newp), k) == 0:
        return 0
    if k in (0x1E, 0x1F) and mem.sb(rec(team_off, newp) + 6 + 4) <= 0x32:
        return 0
    if d != -1 and d != k:
        if k < 0x1E:
            if can_play(position_of(mem, team_off, old), d) == 0:
                return 0
            if pair != -1:
                set_depth(mem, team_off, pair, depth_byte(mem, team_off, d))
            elif dpair != -1:
                set_depth(mem, team_off, dpair, depth_byte(mem, team_off, k))
            t = depth_byte(mem, team_off, k)
            set_depth(mem, team_off, k, depth_byte(mem, team_off, d))
            set_depth(mem, team_off, d, t)
            place(e, team_off, old, d, side)
        elif k == 0x1F or d == 0x1F or k == 0x1E or d == 0x1E:
            return 0
    place(e, team_off, newp, k, side)
    return 1


def roster_key(e, team_off, team, key):
    """1A6D:23B2: one key on the roster screen. A computer coach sends -3 (the next
    position's list) and -888 (select); the other keys come from a human at the keyboard."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    w = mem.set_w
    sw = mem.sw
    side = side_of_team(mem, team)
    index = index_of(team_off)
    state = sw(STATE + side * 2)
    chosen = list_entry(mem, side, sw(CHOSEN + side * 2))
    k = sw(TARGET + side * 2)
    if k in (0x20, 0x21):
        pos = 0xB
    elif k == 0x1E:
        pos = 9
    elif k == 0x1F:
        pos = 0xA
    else:
        pos = position_of(mem, team_off, chosen)
    if pos == 1 and k in (0, 1, 4, 3):
        pos = 0
    if key in (0x3E7, -0x3E7):
        raise NotPorted('roster_key %d (a human leaving the roster screen)' % key)
    if key in (-3, 6, -9, 2):
        if state != -1:
            pos, c = next_position(pos, sw(COUNTER + side * 2))
            w(COUNTER + side * 2, c)
        elif key in (2, -9):
            pos = -2
        else:
            pos = -1
        w(CURSOR + side * 2, 0)
        close_list(e, team_off)
        build_list(e, team_off, chosen, pos, side)
        return
    if key in (-888, 888):
        _select(e, team_off, side, index, chosen, k, state)
        return
    if key in (-8, 1, -6, 4, -4, 3, -2, 5):
        raise NotPorted('roster_key %d (a human moving on the roster screen)' % key)


def _select(e, team_off, side, index, chosen, k, state):
    """The select key of roster_key (1A6D:2DE1)."""
    mem = e.mem
    w = mem.set_w
    sw = mem.sw
    if try_select(e, team_off, sw(CURSOR + side * 2), index, side) == 0:
        sound(mem, 0, 0)                                  # 130A:07E6 / 080D
        return
    kick = kick_slot(mem, team_off, chosen)
    team = mem.sw(team_off)
    if sw(SUB_PENDING + index * 2) != 0:
        if kick != -1 and is_injured(mem, index, chosen) != 0:
            w(STATE + side * 2, 4)
            if kick == 0x21 and depth_byte(mem, team_off, 0x20) == chosen:
                w(TARGET + side * 2, 0x20)
            else:
                w(TARGET + side * 2, kick)
            w(CHOSEN + side * 2, 0)
            w(CURSOR + side * 2, 0)
            injury_apply(e, team_off, chosen, 0, 1)
        else:
            draw_status(e, chosen, side, index)
            wait_key(e, side, 0x19)
            from .after import close_roster_window
            close_roster_window(e, team_off)
            w(STATE + side * 2, -1)
            end_injury_window(e, team)
            sub_done(e, team)
        return
    if sw(STATE + side * 2) == -1:
        w(STATE + side * 2, 0)
        p = list_entry(mem, side, sw(CURSOR + side * 2))
        w(TARGET + side * 2, depth_slot(mem, team_off, p))
        if sw(TARGET + side * 2) == -1:
            w(STATE + side * 2, 3)
            kk = kick_slot(mem, team_off, p)
            if kk == 0x21 and depth_byte(mem, team_off, 0x20) == p:
                w(TARGET + side * 2, 0x20)
            else:
                w(TARGET + side * 2, kk)
        w(CHOSEN + side * 2, sw(CURSOR + side * 2))
        injury_apply(e, team_off, p, 0, 0)
        ch = list_entry(mem, side, sw(CHOSEN + side * 2))
        t = sw(TARGET + side * 2)
        if position_of(mem, team_off, ch) == 1 and t in (0, 1, 4, 3):
            w(COUNTER + side * 2, 0)
        return
    w(CHOOSING + side * 2, 0)
    if kick != -1 and sw(TARGET + side * 2) != kick:
        w(STATE + side * 2, 3)
        if kick == 0x21 and depth_byte(mem, team_off, 0x20) == chosen and sw(TARGET + side * 2) != 0x20:
            w(TARGET + side * 2, 0x20)
        else:
            w(TARGET + side * 2, kick)
        w(CURSOR + side * 2, sw(CHOSEN + side * 2))
        injury_apply(e, team_off, chosen, 0, 0)
    else:
        w(STATE + side * 2, -1)
        w(TARGET + side * 2, -1)


def move_cursor(e, team_off, to):
    """1A6D:3BD2: move the cursor down to list entry to."""
    mem = e.mem
    side = side_of(mem, team_off)
    n = mem.sw(CURSOR + side * 2)
    while n < to:
        mem.set_w(CURSOR + side * 2, mem.sw(CURSOR + side * 2) + 1)
        if mem.sw(STATE + side * 2) != -1:
            target_label(e, mem.sw(CURSOR + side * 2), side, mem.sw(TARGET + side * 2), team_off)
        n += 1


def rating_sum(mem, team_off, player):
    """1A6D:588C: the kicking rating of kickers and punters, the passing rating of
    quarterbacks, else the sum of the five ratings."""
    r = rec(team_off, player)
    pos = mem.sb(r + 1)
    if pos in (0xA, 9):
        return mem.sb(r + 6 + 4)
    if pos == 5:
        return mem.sb(r + 6 + 3)
    return to_int16(sum(mem.sb(r + 6 + k) for k in range(5)))


def computer_reinsert(e, team, player):
    """1A6D:5749: a computer coach puts a returning player back: next position until
    the player is in the list (6 tries at most), the cursor to him, select."""
    mem = e.mem
    if mem.sw(OPT_NO_DELAY) != 0:
        wait = 0
    elif mem.sw(OPT_FAST) != 0:
        wait = 1
    else:
        wait = 5
    team_off = TEAM1 if team == 1 else TEAM2
    side = side_of(mem, team_off)
    tries = 0
    while True:
        k = 0
        while mem.sw(LIST_N + side * 2) > k and list_entry(mem, side, k) != player:
            k += 1
        if k > 0 and mem.sw(LIST_N + side * 2) > k:
            break
        gametime.delay(mem, e.clock, wait * 2)
        roster_key(e, team_off, team, -3)
        t = tries
        tries += 1
        if t == 6:
            k = 0
            break
    gametime.delay(mem, e.clock, wait * 2)
    move_cursor(e, team_off, k)
    gametime.delay(mem, e.clock, wait * 2)
    roster_key(e, team_off, team, -888)


def replace_special(mem, team_off, k):
    """1A6D:593D: a new special-teams player k (a returner type for a returner, else a
    blocker): the best healthy player not in the lineup, else the weakest starter."""
    index = index_of(team_off)
    mem.set_w(ROSTER_SIZE, mem.sw(ROSTER_SIZE1 if index == 0 else ROSTER_SIZE2))
    cur = mem.sw(SPECIAL_TEAMS + index * 0x14 + k * 2)
    ret = 1 if mem.sb(rec(team_off, cur) + 6 + 1) > 0x32 else 0
    best, pick = 0, cur
    for p in range(mem.sw(ROSTER_SIZE)):
        if p == cur:
            continue
        r = rec(team_off, p)
        if mem.sb(r + 6 + 2) <= 0x32:
            continue
        if mem.sb(r + 6 + 1) > 0x32:
            if ret == 0:
                continue
        elif ret != 0:
            continue
        d = depth_slot(mem, team_off, p)
        if d != -1 and (d <= 0xA or 0xE <= d <= 0x19 or d in (0x1C, 0x1D)):
            continue
        if kick_slot(mem, team_off, p) != -1:
            continue
        if special_slot(mem, team_off, p) != -1:
            continue
        if is_injured(mem, index, p) != 0:
            continue
        v = mem.sb(r + 6) if ret else mem.sb(r + 6 + 2)
        if v > best:
            pick, best = p, v
    if pick == cur:
        best = 0x64
        for d in range(29, -1, -1):
            if d == 0xA:
                continue
            p = depth_byte(mem, team_off, d)
            r = rec(team_off, p)
            if mem.sb(r + 6 + 2) <= 0x32:
                continue
            v = mem.sb(r + 6)
            if ret != 0:
                if v <= 0x32:
                    continue
            else:
                if v > 0x32:
                    continue
                v = mem.sb(r + 6 + 2)
            if v < best:
                pick, best = p, v
    mem.set_w(SPECIAL_TEAMS + index * 0x14 + k * 2, pick)
    return pick


def injury_record(e, index, player, length):
    """1A6D:4B3C: put the player on the injury list with his return time, and set the
    window's three lines and colour for the length."""
    mem = e.mem
    if length == -1:
        return
    now = game_elapsed_sec(mem)
    second = ot = 0
    if now > 0xE10:
        ot = second = 1
    elif now > 0x708:
        second = 1

    def lines(a, b, c, color):
        for dst, src in ((MSG1, a), (MSG2, b), (MSG3, c)):
            mem.set_l(dst, mem.ul(src))
        mem.set_w(MSG_COLOR, color)

    if length > 0x1E or (length > 0xA and ot == 1):
        length = 0x1388
        lines(0x4546, 0x455A, 0x4566, 4)
    elif length > 0xA:
        length = to_int16(second * 0x708 + 0x708 + ot * 0x384)
        lines(0x454A, 0x455A, 0x456A, 5)
    elif length > 5:
        length = to_int16(length * 0x3C + now)
        if second == 0 and length > 0x708:
            length = 0x708
        lines(0x454E, 0x455A, 0x456E, 6)
    else:
        length = to_int16(length * 0x3C + now)
        if second == 0 and length > 0x708:
            length = 0x708
        lines(0x4552, 0x455E, 0x4572, 7)
    n = mem.sw(INJ_COUNT + index * 2)
    mem.set_w(INJ_PLAYER + index * 0x14 + n * 2, player)
    mem.set_w(INJ_RETURN + index * 0x14 + n * 2, length)
    team_off = TEAM1 if index == 0 else TEAM2
    d = depth_slot(mem, team_off, player)
    if d == -1:
        d = kick_slot(mem, team_off, player)
    mem.set_w(INJ_POSITION + index * 0x14 + n * 2, d)
    mem.set_w(INJ_COUNT + index * 2, n + 1)


def _pos_of_target(mem, k):
    """1A6D:1B30: the position whose players can fill entry k (-1: none)."""
    if k == -1:
        return -1
    if k in (33, 32):
        return 0xB
    if k == 99:
        return 0xD
    return mem.sw(POS_OF_DEPTH + k * 2)


def injury_apply(e, team_off, player, length, hurt):
    """1A6D:1675: with hurt, the player goes on the injury list (when length is not 0)
    and the screen's state is set to replace him at his entry; without, only his row is
    redrawn. Then the list of candidates is built (build_list)."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    w = mem.set_w
    side = side_of(mem, team_off)
    d = depth_slot(mem, team_off, player)
    kk = kick_slot(mem, team_off, player)
    st = special_slot(mem, team_off, player)
    if hurt != 0:
        if st != -1:
            replace_special(mem, team_off, st)
        if d != -1:
            w(STATE + side * 2, 1)
            w(TARGET + side * 2, d)
        elif kk != -1:
            w(STATE + side * 2, 4)
            w(TARGET + side * 2, kk)
        elif st != -1:
            w(STATE + side * 2, 9)
            w(TARGET + side * 2, 0x63)
        w(CHOSEN + side * 2, 0)
    w(CURSOR + side * 2, mem.sw(CHOSEN + side * 2))
    team = 1 if team_off == TEAM1 else 2
    index = team - 1
    if hurt != 0:
        if length != 0:
            injury_record(e, index, player, length)
        mem.set_w(ROW_COLOR, 0)
        e.screen.set_color(15)
    draw_row(e, team_off, player, side)
    scr = e.screen
    if kk != -1:
        scr.set_color(5)
        if mem.sw(TARGET + side * 2) != kk:
            if kk == 0x21 and depth_name2(mem, team_off, kk) != 0:
                scr.print_at(_text(mem, depth_name2(mem, team_off, kk)), player, 5)
            else:
                scr.print_at(_text(mem, depth_name(mem, kk)), player, 5)
        elif mem.sw(TARGET + side * 2) == 0x21 and depth_byte(mem, team_off, 0x20) == player:
            scr.print_at(_text(mem, depth_name(mem, 32)), player, 5)
    if d != -1 and mem.sw(STATE + side * 2) >= 3:
        scr.set_color(0xC if d < 0xE else 3)
        if d in (0x1D, 0x1C):
            scr.print_at(_text(mem, depth_name2(mem, team_off, d)), player, 0)
        else:
            scr.print_at(_text(mem, depth_name(mem, d)), player, 0)
    w(COUNTER + side * 2, 0)
    p = _pos_of_target(mem, mem.sw(TARGET + side * 2))
    if p == -1:
        p = position_of(mem, team_off, player)
    p, c = next_position(p, mem.sw(COUNTER + side * 2), LEFTOVER_1B30)
    w(COUNTER + side * 2, c)
    if mem.sw(STATE + side * 2) not in (-1, 9):
        w(CHOOSING + side * 2, 1)
    build_list(e, team_off, player, p, side)
    if mem.sw(STATE + side * 2) != 9:
        sub_wait(mem, team)
    else:
        draw_status(e, player, side, index)


def end_injury_window(e, team):
    """1A6D:45D8: close the team's injury window if one is up."""
    mem = e.mem
    index = 0 if team == 1 else 1
    if mem.sw(SUB_PENDING + index * 2) != 0:
        mem.set_w(SUB_PENDING + index * 2, 0)
        window_close(e, team + 0x1E8)


def wait_key(e, side, n):
    """1A6D:4F6D: wait n tenths for a key (none comes)."""
    mem = e.mem
    if mem.sw(OPT_FAST) != 0:
        gametime.delay(mem, e.clock, n)
        return
    e.clock.timer_start(n)
    while e.clock.timer_tick() != 0:
        pass


def injury_window(e, team, number, pos, *_):
    """1A6D:432B: the window with the player's injury (or return) and his number,
    position and team; a special-teams player only (state 9) needs no substitute, so the
    window waits and closes."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    scr = e.screen
    index = 0 if team == 1 else 1
    team_off = TEAM1 if team == 1 else TEAM2
    row = 0x14
    col = 0 if (team == 1 and mem.sw(SIDE_TEAM1) == -1) or (team == 2 and mem.sw(SIDE_TEAM2) == -1) else 40
    side = side_of(mem, team_off)
    window_open(e, row, col, mem.sw(INJ_WIN_H), mem.sw(INJ_WIN_W), team + 0x1E8)
    mem.set_w(BOX_STYLE, 0)
    scr.set_color(mem.sw(MSG_COLOR))
    scr.clear_window(row, col, 2, len(mem.far_cstr(mem.ul(MSG1))), -3, 0xDB)
    scr.set_color(to_int16(mem.sw(MSG_COLOR) * 0x10))
    scr.print_event('injury', mem.far_cstr(mem.ul(MSG1)), row + 1, col + 1)
    scr.print_event('injury', mem.far_cstr(mem.ul(MSG2)), row + 2, col + 1)
    mem.set_w(BOX_STYLE, 1)
    scr.set_color(mem.sw(MSG_COLOR))
    scr.clear_window(row, col + 0xA, 2, 0x1C, -2, 0x20)
    scr.print_event('injury', mem.cstr(0x0EA9), row + 1, col + 0xC)
    scr.print_event('injury', number, row + 1, col + 0xD)
    c = col + 0xD + len(number)
    scr.print_event('injury', mem.cstr(0x0EAB), row + 1, c)
    scr.print_event('injury', pos, row + 1, c + 2)
    c = c + len(pos) + 3
    scr.print_event('injury', b'for the', row + 1, c)
    scr.print_event('injury', rp.team_name(mem, team), row + 1, c + 8)
    scr.print_event('injury', mem.far_cstr(mem.ul(MSG3)), row + 2, col + 0xC)
    mem.set_w(SUB_PENDING + index * 2, 1)
    if mem.sw(STATE + side * 2) == 9:
        wait_key(e, side, 0x37)
        end_injury_window(e, team)
        from .after import close_roster_window
        close_roster_window(e, team_off)
        mem.set_w(STATE + side * 2, -1)
        sub_done(e, team)


def player_returns(e, index, k, now):
    """1A6D:4681: entry k of the team's injury list is due back: off the list, his row
    redrawn, the "now available" window (not at half time); when he rates above the
    player who took his place and the coach is the computer, he is put back."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    w = mem.set_w
    team_off = TEAM1 if index == 0 else TEAM2
    side = side_of(mem, team_off)
    team = mem.sw(team_off)
    player = mem.sw(INJ_PLAYER + index * 0x14 + k * 2)
    was = mem.sw(INJ_POSITION + index * 0x14 + k * 2)
    r = rec(team_off, player)
    w(INJ_COUNT + index * 2, mem.sw(INJ_COUNT + index * 2) - 1)
    i = k
    while mem.sw(INJ_COUNT + index * 2) > i:
        for t in (INJ_PLAYER, INJ_RETURN, INJ_POSITION):
            w(t + index * 0x14 + i * 2, mem.sw(t + index * 0x14 + (i + 1) * 2))
        i += 1
    for t in (INJ_POSITION, INJ_RETURN, INJ_PLAYER):
        w(t + index * 0x14 + i * 2, 0)
    draw_row(e, team_off, player, side)
    if now != 0x708:
        for dst, src in ((MSG1, 0x4556), (MSG2, 0x4562), (MSG3, 0x4576)):
            mem.set_l(dst, mem.ul(src))
        w(MSG_COLOR, 3)
        injury_window(e, team, itoa(mem.sb(r)), mem.far_cstr(mem.ul(POS_NAMES + mem.sb(r + 1) * 4)), 0)
    if 0 <= was < 0x22 and (mem.sw(REPLAY_ALLOWED) == 0 or (team == 1 and mem.sw(COACH1) == 2)
                            or (team == 2 and mem.sw(COACH2) == 2)):
        holder = depth_byte(mem, team_off, was)
        if rating_sum(mem, team_off, player) > rating_sum(mem, team_off, holder):
            if now != 0x708:
                w(STATE + side * 2, 0 if was < 0x1E else 3)
                w(TARGET + side * 2, was)
                w(CHOSEN + side * 2, 0)
                injury_apply(e, team_off, holder, 0, 0)
                computer_reinsert(e, team, player)
                return
            place(e, team_off, player, was, side)
            draw_row(e, team_off, holder, side)
    gametime.delay(mem, e.clock, 0x28)
    end_injury_window(e, team)
