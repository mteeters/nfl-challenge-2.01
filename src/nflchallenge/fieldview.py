"""The field strip at the top of the screen and the scoreboard: ball marker, first-down
marker, down, distance and yard line (roots 0AAB, 0B97, 0BFF, 0CB9, 0C5F, 0031).

Even with graphics off the game keeps the marker positions in the data segment and moves
the ball marker a column at a time, waiting between steps - those waits read the clock,
so they are part of the game. Drawing itself is a no-op (see nflchallenge.screen).
"""
from . import gametime
from .field import team_dir
from .rng import to_int16
from .screen import itoa

OFFENSE, DEFENSE = 0x57EC, 0x57EE
DOWN, LINE_TO_GAIN, BALL_ON = 0x672F, 0x6731, 0x6733
SITUATION = 0x688F
BALL_COL, BALL_ROW = 0x672B, 0x672D             # ball marker on the field strip
FD_ROW, FD_COL1, FD_COL2, FD_CHAR = 0x66E1, 0x66DD, 0x66DF, 0x66E3   # first-down marker
FD_SHOWN = 0x4116
FIELD_WIDTH = 0x66D7
HIDE1, HIDE2 = 0x68F7, 0x68F9                   # field strip covered (menus)
POPUP = 0x411C
WIN1, WIN1_LO, WIN1_HI = 0x412C, 0x4138, 0x413A  # open windows over the strip
WIN2, WIN2_LO, WIN2_HI = 0x412E, 0x4140, 0x4142
SCORE1, SCORE2 = 0x4122, 0x4124
QSCORE1, QSCORE2 = 0x6765, 0x676F
QUARTER = 0x57EA
SCORE_ON = 0x41B3


def div(a, b):
    """C int division (toward zero)."""
    q = abs(a) // abs(b)
    return to_int16(q if (a < 0) == (b < 0) else -q)


def set_offense(mem, team):
    """0031:0D34."""
    mem.set_w(OFFENSE, team)
    mem.set_w(DEFENSE, 2 if team == 1 else 1)


def yards_from_own_goal(mem, n):
    """0BFF:00B8: the absolute yard line n yards from the offense's own goal line."""
    return n if team_dir(mem, mem.sw(OFFENSE)) == 1 else to_int16(0x64 - n)


def first_down(mem, screen):
    """0BFF:0001: first down at the ball; move the first-down marker."""
    mem.set_w(DOWN, 1)
    mem.set_w(LINE_TO_GAIN, mem.sw(BALL_ON))
    erase_fd_marker(mem, screen)
    place_fd_marker(mem, screen, mem.sw(BALL_ON), team_dir(mem, mem.sw(OFFENSE)))


def maybe_first_down(mem, screen):
    """0BFF:0032: first down when the ball is past the line to gain by more than 10."""
    if team_dir(mem, mem.sw(OFFENSE)) == 1:
        if to_int16(mem.sw(LINE_TO_GAIN) + 0xA) < mem.sw(BALL_ON):
            first_down(mem, screen)
    elif to_int16(mem.sw(LINE_TO_GAIN) - 0xA) > mem.sw(BALL_ON):
        first_down(mem, screen)


def erase_fd_marker(mem, screen):
    """0AAB:0240."""
    if mem.sw(FD_SHOWN) == 0:
        return
    screen.set_color(2)
    screen.gotoxy(mem.sw(FD_ROW), mem.sw(FD_COL1))
    screen.putch(0x20)
    screen.gotoxy(mem.sw(FD_ROW), mem.sw(FD_COL2))
    screen.putch(0x20)


def draw_fd_marker(mem, screen):
    """0AAB:0296."""
    if mem.sw(FD_SHOWN) == 0:
        return
    if mem.sw(HIDE1) != 0 or mem.sw(HIDE2) != 0:
        return
    screen.gotoxy(mem.sw(FD_ROW), mem.sw(FD_COL1))
    screen.set_color(0xC)
    screen.putch(mem.sw(FD_CHAR))
    screen.gotoxy(mem.sw(FD_ROW), mem.sw(FD_COL2))
    screen.putch(mem.sw(FD_CHAR))


def place_fd_marker(mem, screen, spot, d):
    """0AAB:01C7: the first-down marker at the ball marker's column (and 5 x d further),
    a half-block character by the parity of the yard line and the direction."""
    erase_fd_marker(mem, screen)
    even = (div(spot, 2) * 2) == spot
    if even:
        ch = 0xDD if d == 1 else 0xDE
    else:
        ch = 0xDE if d == 1 else 0xDD
    mem.set_w(FD_CHAR, ch)
    mem.set_w(FD_ROW, 4)
    mem.set_w(FD_COL1, mem.sw(BALL_COL))
    mem.set_w(FD_COL2, to_int16(d * 5 + mem.sw(BALL_COL)))
    mem.set_w(FD_SHOWN, 1)
    draw_fd_marker(mem, screen)


def _covered(mem, lo, hi):
    """0B97:0002: the ball marker's column is within lo..hi."""
    return 0 if (mem.sw(BALL_COL) < lo or mem.sw(BALL_COL) > hi) else 1


def _windows_cover(mem):
    if mem.sw(WIN1) != 0 and _covered(mem, mem.sw(WIN1_LO), mem.sw(WIN1_HI)):
        return True
    if mem.sw(WIN2) != 0 and _covered(mem, mem.sw(WIN2_LO), mem.sw(WIN2_HI)):
        return True
    return False


def marker_position(mem, row_addr=None):
    """0B97:0026: (column, row) of the ball marker for the ball's yard line: one column
    per two yards from column 14, odd yard lines rounded towards the offense's goal."""
    b = mem.sw(BALL_ON)
    if div(b, 2) * 2 != b:
        if team_dir(mem, mem.sw(OFFENSE)) != -1:
            b -= 1
        else:
            b += 1
    return to_int16(div(b, 2) + 0xE), 0xC


def erase_ball(mem, screen):
    """0B97:0543: erase the ball marker (the field line under it is redrawn)."""
    if mem.sw(HIDE1) != 0 or mem.sw(HIDE2) != 0:
        return
    if mem.sw(POPUP) != 0:
        return
    if mem.sw(BALL_ROW) == 0 and mem.sw(BALL_COL) == 0:
        return
    if _windows_cover(mem):
        return
    screen.gotoxy(mem.sw(BALL_ROW), mem.sw(BALL_COL))
    screen.set_color(2)
    col = mem.sw(BALL_COL)
    if col == 9 or to_int16(mem.sw(FIELD_WIDTH) + 9 - 1) == col:
        screen.putch(0xBA)
    elif to_int16(col - 9) == div(to_int16(col - 9), 5) * 5:
        screen.putch(0xB3)
    elif 9 < col < 0xE or 0x40 < col < 0x45:
        screen.set_color(3)
        screen.putch(0xB0)
    else:
        screen.putch(0x20)


def draw_ball(mem, screen):
    """0B97:030A: put the ball marker at the ball's position."""
    if mem.sw(HIDE1) != 0 or mem.sw(HIDE2) != 0:
        return
    col, row = marker_position(mem)
    mem.set_w(BALL_ROW, row)
    if col > 0x45:
        col = 0x45
    if col < 9:
        col = 9
    mem.set_w(BALL_COL, col)
    if mem.sw(POPUP) != 0:
        return
    if _windows_cover(mem):
        return
    screen.gotoxy(mem.sw(BALL_ROW), mem.sw(BALL_COL))
    screen.set_color(0xC)
    screen.putch(0x10 if team_dir(mem, mem.sw(OFFENSE)) == 1 else 0x11)


def move_ball(mem, clk, screen, gain, ball_on, wait):
    """0B97:0080: move the ball gain yards (in the offense's direction) from ball_on;
    with wait = -2 it jumps, otherwise the marker steps a column at a time with a pause
    of wait / 2000 tenths between steps."""
    if wait == -2:
        erase_ball(mem, screen)
        mem.set_w(BALL_ON, to_int16(team_dir(mem, mem.sw(OFFENSE)) * gain + ball_on))
        draw_ball(mem, screen)
        return
    d = team_dir(mem, mem.sw(OFFENSE))
    target = to_int16(to_int16(div(to_int16(gain * 5), 0xA) * d) + mem.sw(BALL_COL))
    step = d if gain >= 0 else to_int16(-d)
    if div(gain, 2) * 2 != gain:                   # an odd gain: half a column more
        if div(ball_on, 2) * 2 != ball_on:          # from an odd yard line going forward,
            if d == step:                            # from an even one going back
                target = to_int16(target + step)
        elif d != step:
            target = to_int16(target + step)
    mem.set_w(BALL_ON, to_int16(d * gain + ball_on))
    if mem.sw(HIDE1) != 0 or mem.sw(HIDE2) != 0:
        return
    if target > 0x45:
        target = 0x45
    if target < 9:
        target = 9
    screen.set_color(0xC)
    row = mem.sw(BALL_ROW)
    screen.gotoxy(row, mem.sw(BALL_COL))
    ch = 0x10 if d == 1 else 0x11
    col = mem.sw(BALL_COL)
    while col != target:
        screen.set_color(2)
        erase_ball(mem, screen)
        col = to_int16(col + step)
        screen.set_color(0xC)
        mem.set_w(BALL_COL, col)
        if _windows_cover(mem):
            continue
        screen.gotoxy(row, col)
        screen.putch(ch)
        gametime.delay(mem, clk, div(wait, 0x7D0))


def change_possession(mem, screen):
    """0B97:027B: the defense takes over."""
    from .situation import hurry_up
    erase_ball(mem, screen)
    set_offense(mem, mem.sw(DEFENSE))
    draw_ball(mem, screen)
    hurry_up(mem)


def show_down(mem, screen):
    """0BFF:0070."""
    screen.set_color(3)
    screen.print_at(itoa(mem.sw(DOWN)), 1, 0x42)


def show_yard_line(mem, screen):
    """0BFF:026C: the yard line (0-50) or "1 FOOT"."""
    b = mem.sw(BALL_ON)
    if b > 0x32:
        b = to_int16(0x64 - b)
    screen.set_color(3)
    if b == 0:
        screen.print_at(b'1 FOOT', 0, 0x41)
        return
    screen.print_at(_cfield(b), 0, 0x41)


def _cfield(n):
    """The string 0BFF:02EE leaves: six blanks, then itoa(n) written over them from
    column 1 (n < 10) or 0, ending at its NUL."""
    buf = bytearray(b'      \0')
    s = itoa(n) + b'\0'
    start = 1 if n < 0xA else 0
    buf[start:start + len(s)] = s
    return bytes(buf).split(b'\0')[0]


def show_to_go(mem, screen):
    """0BFF:0183: yards to go, "GOAL" or "INCHES"."""
    from .field import yards_to_gain
    n = yards_to_gain(mem)
    if mem.sw(SITUATION) == 1:
        n = 0xA
    text = _cfield(n)
    screen.set_color(3)
    d = team_dir(mem, mem.sw(OFFENSE))
    if d == 1 and to_int16(mem.sw(BALL_ON) + n) >= 0x64:
        screen.print_at(b'GOAL  ', 2, 0x41)
    elif d == -1 and to_int16(mem.sw(BALL_ON) - n) <= 0:
        screen.print_at(b'GOAL  ', 2, 0x41)
    elif n == 0:
        screen.print_at(b'INCHES', 2, 0x41)
    else:
        screen.print_at(text, 2, 0x41)


def clear_down_box(mem, screen):
    """0BFF:035C."""
    screen.set_color(2)


def show_down_and_distance(mem, screen):
    """0CB9:139A: down, yard line and distance (or a blank box after a score)."""
    if mem.sw(SCORE_ON) != 0:
        clear_down_box(mem, screen)
    else:
        show_down(mem, screen)
        show_yard_line(mem, screen)
        show_to_go(mem, screen)


def clear_play_window(mem, screen):
    """0BFF:03B0: the play window is cleared before the next play (unless a flag asks to
    keep it once)."""
    if mem.sw(0x411A) != 0:
        mem.set_w(0x411A, 0)
        return
    mem.set_w(0x6735, 0xF)
    mem.set_w(0x6737, 20)
    screen.set_color(2)
    screen.clear_window(20, 15, 3, 55, 0x20, 0x20)
