"""The special plays and the after-play handlers of overlay 7 (segment 1A09), with the
animations of overlay 8 they run even with graphics off (their waits read the clock,
their text is printed, some draw random numbers).

    h_punt / h_punt_play   1A09:0001 / 004F    punt or coffin-corner punt and the return
    h_field_goal           1A09:040A
    h_kickoff, h_onside, h_squib, h_free_kick  1A09:05A7 05DC 0611 0646, h_kick_play 069F
    h_kneel, h_spike       1A09:09A1 / 0A50
    extra_point            1A09:0AA8
    touchdown, score       1A09:0B9C / 0C7C
    safety                 1A09:0DB9
    banner                 1A09:0E2E   "FUMBLE" / "INTERCEPTION" / "SAFETY"
    penalty                1A09:0F28   window 1334, enforce 194D, accept 1A57,
                                       automatic 1D5B, chooser 1DD7, restore 1E5A
    animations (ov8)       20EA:0001 touchdown, 216B:032F kick, 21FD:000F banner
"""
from . import overlays as _overlays
from . import gametime, fieldview as fv, report as rp
from .field import team_dir, yards_to_gain, yards_to_goal
from .lineup import set_lineup
from .report import NotPorted, say
from .rng import to_int16
from .screen import c_sprintf, itoa

div = fv.div

OPT_FAST = 0x44B2
SOUND_ON = 0x3C64
DIR_TEAM1, DIR_TEAM2 = 0x5BE0, 0x5BE2
CFG_COLOR, CFG_DELAY = 0x515E, 0x5160
COLOR_LOCK = 0x5166
KICK_KIND, RETURN_KIND = 0x5C3E, 0x5C40
KICK_YARDS = 0xADFC
KICK_ROLL = 0xADFE
RETURN_SPOT = 0xAE00
KO_SAFETY = 0xAE02            # goal_line_cross's "safety" output on kicks (never used)
RET_OFFENSE, RET_DIR = 0x5C00, 0x5C02
KICK_DONE = 0x3CB8
POINTS_PLAY, POINTS_UNDO = 0x3CA6, 0x3CAA
SCORER, SCORER_UNDO = 0x5BFE, 0x5C04
PRE_SITUATION, PRE_CALL, PRE_OFFENSE, PRE_DEFENSE, PRE_DIR, PRE_BALL, PRE_LTG, PRE_DOWN = (
    0x5BEA, 0x5BEC, 0x5BEE, 0x5BF0, 0x5BF2, 0x5BF4, 0x5BF6, 0x5BF8)
SCORE1, SCORE2 = 0x4122, 0x4124
QSCORE1, QSCORE2 = 0x6765, 0x676F
SCORE_COLUMN = 0x4126
PENALTY_TABLE = 0x4703        # 43 x {code, yards, first down flag, ?, far name}
PEN_AGAINST = 0x3CBE
PEN_DOWN_FLAG = 0x3CBA
PEN_SPOT = 0x5C2A
COACH_TEAM1, COACH_TEAM2 = 0x83CB, 0x83FC
HUMAN_SIDE1, HUMAN_SIDE2 = 0x83CD, 0x83FE
FG_ATT, FG_GOOD, FG_DIST = 0x3CD6, 0x3CD8, 0x3CDA
XP_ATT, XP_GOOD = 0x3CD2, 0x3CD4
PUNT, PUNT_YARDS = 0x3CC8, 0x3CCA
RETURN_YARDS = 0x3CCC
PEN_ACCEPTED, PEN_YARDS = 0x3CCE, 0x3CD0
FIRST_DOWN_PEN = 0x3CC0
POPUPS = 0x84A1               # 10 x {used, id, row, col, height, width, far save}


# ================================================================== helpers (130A, 0C5F, 0B97, 0CB9)

def _sound(mem, freq, dur):
    """130A:09DF: a tone (sound only)."""


def _tune(mem, k):
    """130A:0835: one of three six-note tunes (sound only)."""


def _crowd(e):
    """130A:08B3: 2-4 bars of crowd noise (one draw)."""
    n = e.rng.random_n(3) + 2                            # RNG 130A:08C2
    for _ in range(n):
        for _k in range(8):
            _sound(e.mem, 0, 4)


def whistle(e):
    """130A:0915: the referee's whistle (two draws)."""
    a = e.rng.random_n(5) + 2                            # RNG 130A:0924
    b = e.rng.random_n(0x64) + 0x64                      # RNG 130A:0936
    for _ in range(a * 3):
        _sound(e.mem, b + 0x258, 1)
        _sound(e.mem, b + 0x12C, 1)


def popup_open(e, row, col, height, width, frame, fill, ident):
    """130A:02FB: save the screen under a window (a slot of the window table at DS:84A1)
    and draw it."""
    mem = e.mem
    p = POPUPS
    for _ in range(0xA):
        if mem.sb(p) == 0:
            mem.set_b(p, 1)
            mem.set_w(p + 1, ident)
            mem.set_b(p + 3, row)
            mem.set_b(p + 4, col)
            mem.set_b(p + 5, height + 2)
            mem.set_b(p + 6, width + 2)
            ptr = mem.malloc(to_int16((width + 2) * (height + 2)) * 2)
            mem.set_l(p + 7, ptr)
            return
        p += 0xB
    raise NotPorted('no free window slot (the original stops)')


def popup_close(e, ident):
    """130A:046B: restore the screen under the window with this id and free its slot."""
    mem = e.mem
    p = POPUPS
    for _ in range(0xA):
        if mem.sb(p) != 0 and mem.sw(p + 1) == ident:
            mem.set_b(p, 0)
            mem.free(mem.ul(p + 7))
            return
        p += 0xB


def add_score(mem, points):
    """0C5F:0117: to the offense, by quarter and in total."""
    q = mem.sw(fv.QUARTER)
    if mem.sw(fv.OFFENSE) == 1:
        mem.set_w(QSCORE1 + (q - 1) * 2, mem.sw(QSCORE1 + (q - 1) * 2) + points)
        mem.set_w(SCORE1, mem.sw(SCORE1) + points)
    else:
        mem.set_w(QSCORE2 + (q - 1) * 2, mem.sw(QSCORE2 + (q - 1) * 2) + points)
        mem.set_w(SCORE2, mem.sw(SCORE2) + points)


def show_score(e):
    """0C5F:01EE: the quarter's points and the totals on the scoreboard."""
    mem, scr = e.mem, e.screen
    q = mem.sw(fv.QUARTER)
    col = to_int16(q * 4 + 0x13)
    a = mem.sw(QSCORE1 + (q - 1) * 2)
    b = mem.sw(QSCORE2 + (q - 1) * 2)
    wa = 1 if a > 9 else 0
    wb = 1 if b > 9 else 0
    scr.set_color(3)
    scr.print_at(itoa(a), 2, col - wa)
    if wa == 0:
        scr.print_at(mem.cstr(0x04FD), 2, col - 1)
    scr.print_at(itoa(b), 1, col - wb)
    if wb == 0:
        scr.print_at(mem.cstr(0x04FF), 1, col - 1)
    s1, s2 = mem.sw(SCORE1), mem.sw(SCORE2)
    wa = 1 if s1 > 9 else 0
    wb = 1 if s2 > 9 else 0
    col = to_int16(mem.sw(SCORE_COLUMN) * 4 + 0x27)
    scr.set_color(3)
    scr.print_at(itoa(s1), 2, col - wa)
    if wa == 0:
        scr.print_at(mem.cstr(0x0501), 2, col - 1)
    scr.print_at(itoa(s2), 1, col - wb)
    if wb == 0:
        scr.print_at(mem.cstr(0x0503), 1, col - 1)


def kickoff_spot(e, d):
    """0B97:029D: the ball on the kicking team's 35 (50 - 15 x direction)."""
    mem = e.mem
    mem.set_w(fv.BALL_ON, to_int16(0x32 - d * 0xF))
    fv.show_yard_line(mem, e.screen)
    fv.erase_fd_marker(mem, e.screen)


def score_marker(e, how):
    """0B97:03F1: the ball marker for a score of kind how (0 touchdown, 2 / 3 field goal
    wide, 4 short, 5 blocked: nothing)."""
    mem = e.mem
    d = team_dir(mem, mem.sw(fv.OFFENSE))
    if d == 1:
        col, ch = 0x45, 16
    else:
        col, ch = 9, 17
    e.screen.set_color(0xC)
    if how == 0:
        col = to_int16(col + d * 4)
        mem.set_w(fv.BALL_ROW, 0xC)
    elif how == 2:
        col = to_int16(col + d * 4)
        mem.set_w(fv.BALL_ROW, to_int16(d * 3 + 0xC))
    elif how == 3:
        col = to_int16(col + d * 4)
        mem.set_w(fv.BALL_ROW, to_int16(0xC - d * 3))
    elif how == 4:
        col = 0xF if d == -1 else 0x3F
        mem.set_w(fv.BALL_ROW, 0xB)
    elif how == 5:
        col = to_int16(d + mem.sw(fv.BALL_COL))
    else:
        return
    mem.set_w(fv.BALL_COL, col)
    e.screen.putch(ch)


def score_shown(mem):
    """0CB9:136D."""
    mem.set_w(fv.SCORE_ON, 1)


def score_cleared(e):
    """0CB9:137B."""
    mem = e.mem
    if mem.sw(fv.SCORE_ON) != 0:
        fv.erase_ball(mem, e.screen)
        fv.draw_ball(mem, e.screen)
        mem.set_w(fv.SCORE_ON, 0)


def redraw_after_animation(e):
    """010E:13C7: field strip, first-down marker, ball, hurry-up indicator."""
    from .situation import hurry_up
    mem = e.mem
    fv.draw_fd_marker(mem, e.screen)
    fv.draw_ball(mem, e.screen)
    hurry_up(mem)


def set_dirs(mem, team, d):
    """0031:0CC0: team moves in direction d, the other the other way."""
    if team == 1:
        mem.set_w(DIR_TEAM1, d)
        mem.set_w(DIR_TEAM2, to_int16(-d))
    else:
        mem.set_w(DIR_TEAM2, d)
        mem.set_w(DIR_TEAM1, to_int16(-d))


# ================================================================== punts

def h_punt(e):
    """1A09:0001: a normal punt from beyond the opponent's 55, else a coffin-corner punt."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    if yards_to_goal(mem) > 0x37:
        say(e, b'Punt...')
        mem.set_w(KICK_KIND, 3)
        mem.set_w(RETURN_KIND, 4)
    else:
        say(e, b'Coffin Corner Punt...')
        mem.set_w(KICK_KIND, 8)
        mem.set_w(RETURN_KIND, 9)
    h_punt_play(e)


def return_text(e, n):
    """1A09:03C7."""
    if n > 0:
        say(e, b'Returned')
    elif n == 0:
        say(e, b'No Return.')
    else:
        say(e, b'Returned, Loss')


def h_punt_play(e):
    """1A09:004F."""
    mem = e.mem
    w = mem.set_w
    w(KICK_YARDS, rp.do_snap(e, mem.sw(KICK_KIND)))
    tb, sf = rp.goal_line_cross(e, mem.sw(KICK_YARDS))
    w(rp.IS_TOUCHBACK, tb)
    w(rp.IS_SAFETY, sf)
    fv.move_ball(mem, e.clock, e.screen, mem.sw(rp.ANIM_SPOT), mem.sw(fv.BALL_ON), 0x7D0)
    if mem.sw(rp.R_PASS_RESULT) == 6:
        say(e, b'Block!')
        if mem.sw(KICK_YARDS) < 0:
            say(e, b'Loss')
        elif mem.sw(KICK_YARDS) == 0:
            say(e, b'No Loss.')
        if mem.sw(KICK_YARDS) != 0:
            rp.yards_text(e, mem.sw(rp.YARDS_SHOWN))
        if mem.sw(rp.R_TURNOVER) == 1:
            say(e, b'Turnover,')
            fv.change_possession(mem, e.screen)
            w(rp.POSSESSION_CHANGED, 1)
            if mem.sw(rp.IS_SAFETY) != 0:
                w(rp.IS_TOUCHDOWN, 1)
            w(rp.IS_SAFETY, 0)
        else:
            if mem.sw(rp.IS_TOUCHBACK) != 0:
                w(rp.IS_TOUCHDOWN, 1)
            w(rp.IS_TOUCHBACK, 0)
        rp.recovered_by_team(e)
    else:
        if mem.sw(KICK_KIND) == 8:
            if mem.sw(rp.IS_TOUCHBACK) == 0:
                say(e, mem.cstr(0x1911))
                rp.yard_line_text(e)
            else:
                rp.yards_text(e, mem.sw(rp.ANIM_SPOT))
        else:
            rp.yards_text(e, mem.sw(rp.ANIM_SPOT))
        w(PUNT, 1)
        w(PUNT_YARDS, mem.sw(rp.YARDS_SHOWN))
        fv.change_possession(mem, e.screen)
        if mem.sw(rp.IS_TOUCHBACK) == 0:
            w(KICK_YARDS, rp.do_snap(e, mem.sw(RETURN_KIND)))
            w(rp.PENALTY_PENDING, mem.sw(rp.R_PENALTY))
            w(RET_OFFENSE, mem.sw(fv.OFFENSE))
            w(RET_DIR, team_dir(mem, mem.sw(fv.OFFENSE)))
            td, tb = rp.goal_line_cross(e, mem.sw(KICK_YARDS))
            w(rp.IS_TOUCHDOWN, td)
            w(rp.IS_TOUCHBACK, tb)
            kind = mem.sw(rp.R_PLAY_KIND)
            if kind == 8:
                if mem.sw(rp.IS_TOUCHBACK) != 0:
                    w(rp.YARDS_SHOWN, 0)
                    w(rp.ANIM_SPOT, 0)
                    w(rp.IS_TOUCHBACK, 0)
                if mem.sw(rp.YARDS_SHOWN) < -3:
                    say(e, b'Muffed catch,')
                    rp.recovered_by_team(e)
                    say(e, b'Loss')
                else:
                    return_text(e, mem.sw(rp.YARDS_SHOWN))
                w(RETURN_YARDS, mem.sw(rp.YARDS_SHOWN))
                w(rp.SLOT_A, 0x15)
            elif kind == 9:
                say(e, b'Fair Catch, No Return.')
            elif kind == 0xA:
                k = mem.sw(KICK_YARDS)
                if k < 0:
                    say(e, b'Down ball, bounced back,')
                elif k > 0:
                    say(e, b'Down ball, bounced,')
                else:
                    say(e, b'Down ball, No Return.')
            else:
                say(e, b'Punt out of bounds, No Return.')
            fv.move_ball(mem, e.clock, e.screen, mem.sw(rp.ANIM_SPOT), mem.sw(fv.BALL_ON), 0x1770)
            if mem.sw(rp.YARDS_SHOWN) != 0:
                rp.yards_text(e, mem.sw(rp.YARDS_SHOWN))
            if (mem.sw(rp.IS_TOUCHDOWN) == 0 and mem.sw(rp.IS_TOUCHBACK) == 0
                    and mem.sw(rp.R_SNAP_FUMBLE) == 1):
                rp.report_fumble(e)
    if mem.sw(rp.IS_TOUCHBACK) != 0:
        say(e, b'Touchback.')
    elif mem.sw(rp.IS_TOUCHDOWN) != 0:
        say(e, b'Touchdown!')
    elif mem.sw(rp.IS_SAFETY) != 0:
        say(e, b'Safety!')
    if mem.sw(rp.PENALTY_PENDING) > 0:
        penalty(e)
    if mem.sw(rp.IS_TOUCHBACK) != 0:
        rp.touchback(e)
    elif mem.sw(rp.IS_TOUCHDOWN) != 0:
        touchdown(e)
    elif mem.sw(rp.IS_SAFETY) != 0:
        safety(e)
    elif mem.sw(rp.PENALTY_PENDING) == 0:
        if mem.sw(rp.R_PASS_RESULT) == 6 and mem.sw(rp.POSSESSION_CHANGED) == 0:
            rp.next_down(e)
        else:
            w(fv.SITUATION, 2)
            w(rp.STOP_CLOCK, 1)
            fv.first_down(mem, e.screen)


# ================================================================== field goals

def h_field_goal(e):
    """1A09:040A."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    w = mem.set_w
    rp.do_snap(e, 5)
    say(e, b'Field goal...')
    w(rp.SLOT_C, 0xA)
    w(FG_ATT, 1)
    fv.erase_fd_marker(mem, e.screen)
    if mem.sw(rp.R_PLAY_KIND) == 0xC:
        w(FG_DIST, to_int16(yards_to_goal(mem) + 0x11))
        w(FG_GOOD, 1)
        score_shown(mem)
        score(e, 3, 0)
        say(e, b'Score!')
        kickoff_spot(e, team_dir(mem, mem.sw(fv.OFFENSE)))
        w(fv.SITUATION, 1)
    else:
        pr = mem.sw(rp.R_PASS_RESULT)
        if pr == 7:
            score(e, 0, 3)
            say(e, b'Wide, left.')
        elif pr == 8:
            score(e, 0, 2)
            say(e, b'Wide, right.')
        elif pr == 9:
            score(e, 0, 4)
            say(e, b'Short.')
        else:
            score(e, 0, 5)
            say(e, b'Blocked!')
        gametime.delay(mem, e.clock, 0x1E)
        fv.set_offense(mem, mem.sw(fv.DEFENSE))
        if yards_to_goal(mem) > 0x50:
            say(e, b'Touchback.')
            rp.touchback(e)
        else:
            fv.move_ball(mem, e.clock, e.screen, 0, mem.sw(PRE_BALL), -2)
            fv.first_down(mem, e.screen)
            fv.show_down_and_distance(mem, e.screen)
            w(fv.SITUATION, 2)
        fv.draw_fd_marker(mem, e.screen)
    from .situation import hurry_up
    hurry_up(mem)


# ================================================================== kickoffs

def _kick_start(e, text, kick, ret):
    mem = e.mem
    say(e, text)
    if mem.sw(KICK_DONE) != 0:
        mem.set_w(rp.KICK_TIME, 0)
    mem.set_w(KICK_KIND, kick)
    mem.set_w(RETURN_KIND, ret)
    h_kick_play(e)


def h_kickoff(e):
    """1A09:05A7."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    _kick_start(e, b'Kickoff...', 6, 7)


def h_onside(e):
    """1A09:05DC."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    _kick_start(e, b'Onside kick...', 0xA, 11)


def h_squib(e):
    """1A09:0611."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    _kick_start(e, b'Squib kick...', 0xC, 13)


def h_free_kick(e):
    """1A09:0646: after a safety, from the kicking team's 20."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    fv.erase_fd_marker(mem, e.screen)
    fv.move_ball(mem, e.clock, e.screen, 0, fv.yards_from_own_goal(mem, 0x14), -2)
    gametime.delay(mem, e.clock, 0xA)
    say(e, b'Free kick...')
    mem.set_w(rp.KICK_TIME, 0)
    mem.set_w(KICK_KIND, 20)
    mem.set_w(RETURN_KIND, 7)
    h_kick_play(e)


def h_kick_play(e):
    """1A09:069F: the kick, the change of possession, the return (a kickoff caught in the
    end zone is brought out when past the 20, at 16-20 half the time, else a touchback);
    the kick's time is run off the clock afterwards."""
    mem = e.mem
    w = mem.set_w
    fv.erase_fd_marker(mem, e.screen)
    w(KICK_YARDS, rp.do_snap(e, mem.sw(KICK_KIND)))
    w(rp.PENALTY_PENDING, mem.sw(rp.R_PENALTY))
    kicker = mem.sw(fv.OFFENSE)
    tb, sf = rp.goal_line_cross(e, mem.sw(KICK_YARDS))
    w(rp.IS_TOUCHBACK, tb)
    w(KO_SAFETY, sf)
    fv.move_ball(mem, e.clock, e.screen, mem.sw(rp.ANIM_SPOT), mem.sw(fv.BALL_ON), 0x7D0)
    rp.yards_text(e, mem.sw(rp.ANIM_SPOT))
    if mem.sw(rp.R_PLAY_KIND) > 0:
        fv.change_possession(mem, e.screen)
        w(rp.STOP_CLOCK, 1)
        w(KICK_YARDS, rp.do_snap(e, mem.sw(RETURN_KIND)))
        w(rp.PENALTY_PENDING, mem.sw(rp.R_PENALTY))
        w(RET_OFFENSE, mem.sw(fv.OFFENSE))
        w(RET_DIR, team_dir(mem, mem.sw(fv.OFFENSE)))
        if mem.sw(KICK_KIND) == 0x14:
            w(rp.PENALTY_PENDING, 0)
        td, sf = rp.goal_line_cross(e, mem.sw(KICK_YARDS))
        w(rp.IS_TOUCHDOWN, td)
        w(rp.IS_SAFETY, sf)
        if mem.sw(RETURN_KIND) == 0xB:
            if mem.sw(rp.R_TURNOVER) == 1:
                say(e, b'Turnover,')
                fv.change_possession(mem, e.screen)
                w(rp.STOP_CLOCK, 0)
                w(rp.POSSESSION_CHANGED, 1)
            rp.recovered_by_team(e)
        elif mem.sw(RETURN_KIND) == 7:
            w(RETURN_SPOT, to_int16(0x64 - yards_to_goal(mem) + mem.sw(rp.YARDS_SHOWN)))
            if mem.sw(rp.IS_TOUCHBACK) != 0:
                w(rp.IS_SAFETY, 0)
                if mem.sw(RETURN_SPOT) > 0x14:
                    w(rp.IS_TOUCHBACK, 0)
                elif mem.sw(RETURN_SPOT) > 0xF:
                    w(KICK_ROLL, e.rng.rand10000())      # RNG 1A09:07F1
                    if mem.sw(KICK_ROLL) < 0x1389:
                        w(rp.IS_TOUCHBACK, 0)
                if mem.sw(rp.IS_TOUCHBACK) != 0:
                    w(rp.PENALTY_PENDING, 0)
                    w(rp.R_SNAP_FUMBLE, 0)
                    w(rp.R_TURNOVER, 0)
            if mem.sw(RETURN_SPOT) < 0xC or mem.sw(rp.YARDS_SHOWN) < 3:
                say(e, b'Muffed catch,')
        kicker = mem.sw(fv.OFFENSE)
        if mem.sw(rp.IS_TOUCHBACK) != 0:
            say(e, b'Touchback.')
        else:
            return_text(e, mem.sw(rp.YARDS_SHOWN))
            if mem.sw(rp.YARDS_SHOWN) != 0:
                fv.move_ball(mem, e.clock, e.screen, mem.sw(rp.ANIM_SPOT), mem.sw(fv.BALL_ON), 0x1770)
                rp.yards_text(e, mem.sw(rp.YARDS_SHOWN))
                w(RETURN_YARDS, mem.sw(rp.YARDS_SHOWN))
                w(rp.SLOT_B, 0x15)
            if (mem.sw(rp.IS_TOUCHDOWN) == 0 and mem.sw(rp.IS_SAFETY) == 0
                    and mem.sw(rp.R_SNAP_FUMBLE) == 1):
                rp.report_fumble(e)
            if mem.sw(rp.IS_TOUCHDOWN) != 0:
                say(e, b'Touchdown!')
            elif mem.sw(rp.IS_SAFETY) != 0:
                say(e, b'Safety!')
    if mem.sw(rp.PENALTY_PENDING) > 0:
        penalty(e)
        if mem.sw(rp.PENALTY_PENDING) > 0:
            kicker = mem.sw(fv.OFFENSE)
    if mem.sw(rp.UNDO) == 0:
        if mem.sw(rp.PENALTY_PENDING) > 0 and mem.sw(fv.SITUATION) == 1:
            w(KICK_DONE, 0)
        else:
            keep = mem.sw(fv.OFFENSE)
            w(fv.OFFENSE, kicker)
            gametime.run_clock(mem, e.screen, div(mem.sw(rp.KICK_TIME), 0xA))
            w(fv.OFFENSE, keep)
            w(KICK_DONE, 1)
    if mem.sw(rp.IS_TOUCHBACK) != 0:
        rp.touchback(e)
    elif mem.sw(rp.IS_TOUCHDOWN) != 0:
        touchdown(e)
    elif mem.sw(rp.IS_SAFETY) != 0:
        safety(e)
    elif mem.sw(rp.PENALTY_PENDING) == 0:
        w(fv.SITUATION, 2)
        fv.first_down(mem, e.screen)


# ================================================================== kneel, spike, extra point

def h_kneel(e):
    """1A09:09A1: -1 yard (0 on the own 1), 10 seconds."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    set_lineup(mem, 0x11)
    mem.set_w(rp.YARDS_SHOWN, 0 if yards_to_goal(mem) > 0x63 else -1)
    if mem.sw(rp.UNDO) == 0:
        gametime.run_clock(mem, e.screen, 0xA)
    say(e, b'Run,')
    gametime.delay(mem, e.clock, 5)
    say(e, b'QB downs ball,')
    fv.move_ball(mem, e.clock, e.screen, mem.sw(rp.YARDS_SHOWN), mem.sw(fv.BALL_ON), 0x1770)
    rp.gained(e, mem.sw(rp.YARDS_SHOWN))
    mem.set_w(rp.RUSH, 1)
    mem.set_w(rp.RUSH_YARDS, mem.sw(rp.YARDS_SHOWN))
    mem.set_w(rp.SLOT_RUSHER, 0xA)
    rp.next_down(e)


def h_spike(e):
    """1A09:0A50."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    mem.set_w(rp.CLOCK_RUNNING, 0)
    set_lineup(mem, 0x12)
    mem.set_w(rp.YARDS_SHOWN, 0)
    say(e, b'Pass,')
    gametime.delay(mem, e.clock, 5)
    say(e, b'thrown away, Incomplete, No Gain.')
    mem.set_w(rp.PASS_ATT, 1)
    mem.set_w(rp.SLOT_PASSER, 10)
    rp.next_down(e)


def extra_point(e):
    """1A09:0AA8: good below 9801, wide below 9901, else blocked."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    w = mem.set_w
    fv.move_ball(mem, e.clock, e.screen, 0, fv.yards_from_own_goal(mem, 0x61), -2)
    fv.erase_fd_marker(mem, e.screen)
    gametime.delay(mem, e.clock, 0xA)
    say(e, b'Extra point...')
    _crowd(e)
    set_lineup(mem, 5)
    w(rp.SLOT_C, 0xA)
    w(XP_ATT, 1)
    w(KICK_ROLL, e.rng.rand10000())                      # RNG 1A09:0B02
    r = mem.sw(KICK_ROLL)
    if r < 0x2649:
        score(e, 1, 0)
        say(e, b'Score!')
        w(XP_GOOD, 1)
    elif r < 0x26AD:
        score(e, 0, 2)
        say(e, b'Wide.')
    else:
        score(e, 0, 5)
        say(e, b'Blocked!')
    kickoff_spot(e, team_dir(mem, mem.sw(fv.OFFENSE)))
    w(fv.SITUATION, 1)
    score_shown(mem)


# ================================================================== scores

def _animation_window_open(e):
    """0CB9:13BF + the save of rows 20-24 (screen only)."""


def _animation_window_close(e):
    """1537:000F, 1548:0009, 010E:13C7, the restore of rows 20-24."""
    redraw_after_animation(e)


def touchdown(e):
    """1A09:0B9C: 6 points, the touchdown animation."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    w = mem.set_w
    w(rp.CLOCK_RUNNING, 0)
    add_score(mem, 6)
    show_score(e)
    w(POINTS_PLAY, 6)
    w(SCORER, mem.sw(fv.OFFENSE))
    if mem.sw(rp.UNDO) != 0:
        w(POINTS_UNDO, 6)
        w(SCORER_UNDO, mem.sw(fv.OFFENSE))
    if mem.sw(OPT_FAST) == 0:
        _animation_window_open(e)
        w(COLOR_LOCK, 0)
        anim_touchdown(e)
        w(COLOR_LOCK, 1)
        gametime.delay(mem, e.clock, 5)
        _animation_window_close(e)
    else:
        _tune(mem, 0)
    fv.erase_fd_marker(mem, e.screen)
    score_shown(mem)
    w(fv.SITUATION, 4)


def score(e, points, how):
    """1A09:0C7C: the kick animation (unless blocked), points, the ball marker."""
    mem = e.mem
    w = mem.set_w
    if mem.sw(OPT_FAST) == 0:
        if how != 5:
            _animation_window_open(e)
            w(COLOR_LOCK, 0)
            anim_kick(e, how)
            w(COLOR_LOCK, 1)
            if points > 0:
                _tune(mem, 2 if points == 3 else 1)
            gametime.delay(mem, e.clock, 5)
            _animation_window_close(e)
    elif points > 0:
        _tune(mem, 2 if points == 3 else 1)
    fv.erase_ball(mem, e.screen)
    score_marker(e, how)
    w(rp.CLOCK_RUNNING, 0)
    add_score(mem, points)
    show_score(e)
    w(POINTS_PLAY, to_int16(points + mem.sw(POINTS_PLAY)))
    w(SCORER, mem.sw(fv.OFFENSE))
    if mem.sw(rp.UNDO) != 0:
        w(POINTS_UNDO, to_int16(points + mem.sw(POINTS_UNDO)))
        w(SCORER_UNDO, mem.sw(fv.OFFENSE))


def safety(e):
    """1A09:0DB9: 2 points to the defense, the SAFETY banner, a free kick next."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    w = mem.set_w
    fv.set_offense(mem, mem.sw(fv.DEFENSE))
    w(rp.CLOCK_RUNNING, 0)
    add_score(mem, 2)
    show_score(e)
    w(POINTS_PLAY, 2)
    w(SCORER, mem.sw(fv.OFFENSE))
    if mem.sw(rp.UNDO) != 0:
        w(POINTS_UNDO, 2)
        w(SCORER_UNDO, mem.sw(fv.OFFENSE))
    fv.set_offense(mem, mem.sw(fv.DEFENSE))
    banner(e, b'SAFETY')
    fv.erase_fd_marker(mem, e.screen)
    w(fv.SITUATION, 5)


def banner(e, text):
    """1A09:0E2E: the big banner (one draw picks its tune)."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    if mem.sw(OPT_FAST) != 0:
        return
    _animation_window_open(e)
    mem.set_w(COLOR_LOCK, 0)
    anim_banner(e, text, e.rng.random_n(11))             # RNG 1A09:0E6E
    mem.set_w(COLOR_LOCK, 1)
    gametime.delay(mem, e.clock, 30)
    _animation_window_close(e)


# ================================================================== overlay 8: big letters

FONT_WIDTH = 0x4BFF            # word per character: its width
FONT = 0x4A2B                  # 0x27 characters x 3 rows: far pointers to the row strings
FONT_READY = 0x4C4D


def _char_index(c):
    """2091:0000: digits 1-10, capitals 11-36, blank 37, '-' 38, else 0."""
    if 0x30 <= c <= 0x39:
        return c - 0x30 + 1
    if 0x41 <= c <= 0x5A:
        return c - 0x41 + 0xB
    if c == 0x20 or 9 <= c <= 13:
        return 0x25
    if c == 0x2D:
        return 0x26
    return 0


def big_width(mem, text):
    """2091:006D: the width of text in big letters."""
    n = 0
    for c in text:
        n = to_int16(n + mem.sw(FONT_WIDTH + _char_index(c) * 2) + 1)
    return to_int16(n + 1)


def _font_prepare(mem):
    """2091:0228: once: the font's characters other than blanks get bit 7 (z -> 0xDC)."""
    if mem.sw(FONT_READY) != 0:
        return
    mem.set_w(FONT_READY, 1)
    for k in range(0x27 * 3):
        p = mem.ul(FONT + k * 4)
        i = 0
        while True:
            v = mem.far_ub(p, i)
            if v == 0:
                break
            if v != 0x20:
                mem.far_set_b(p, i, 0xDC if v == 0x7A else v + 0x80)
            i += 1


def _big_char(e, c, row, col):
    """2091:00C2: one big letter (three rows); returns its width + 1."""
    mem = e.mem
    k = _char_index(c)
    for r in range(3):
        e.screen.print_at(mem.far_cstr(mem.ul(FONT + r * 4)), row, col)
        e.screen.print_at(mem.far_cstr(mem.ul(FONT + k * 0xC + r * 4)), row, col + 1)
        row += 1
    return to_int16(mem.sw(FONT_WIDTH + k * 2) + 1)


def big_text(e, text, row, align):
    """2091:0160: text in big letters at row (align 'r' right, 'c' centred)."""
    mem = e.mem
    _font_prepare(mem)
    col = 0
    if align == 0x72:
        col = to_int16(0x50 - big_width(mem, text))
    elif align == 0x63:
        col = div(to_int16(80 - big_width(mem, text)), 2)
    for c in text:
        col = to_int16(col + _big_char(e, c, row, col))
    for r in range(3):
        e.screen.print_at(mem.far_cstr(mem.ul(FONT + r * 4)), r + row, col)


# ---- banner (21FD)

SOUND_PTR = 0xB002
LAST_NOTE = 0x4EFB


def _banner_note(mem):
    """21FD:0254: the banner tune's next note (sound only; keeps its place)."""
    if mem.sw(SOUND_ON) == 0:
        return
    p = mem.uw(SOUND_PTR)
    if mem.sw(p) == mem.sw(LAST_NOTE):
        mem.set_w(SOUND_PTR, p + 2)
    else:
        mem.set_w(SOUND_PTR, p + 2)
        mem.set_w(LAST_NOTE, mem.sw(p))


def _banner_frame(e):
    """21FD:0167: the frame of arrows, drawn from the middle outwards."""
    mem = e.mem
    e.screen.set_color(3)
    arrows = mem.cstr(0x4E88)
    row = 4
    while row < 0x18:
        if row == 0xC or row == 0x12:
            _banner_note(mem)
        col = 2
        for k in range(0xD):
            if (row + k) % 2 != 0:
                e.screen.print_at(arrows, 0x1B - row, col)
                if row > 0xE:
                    e.screen.print_at(b'    ', 0x27 - row, col)
            else:
                e.screen.print_at(arrows, row, col)
                if row > 0xE:
                    e.screen.print_at(b'    ', row - 0xC, col)
            col += 6
        row += 2


def _banner_flash(e, text):
    """21FD:00A7."""
    mem = e.mem
    _banner_note(mem)
    e.screen.set_color(4)
    gametime.delay(mem, e.clock, 5)
    _banner_note(mem)
    e.screen.set_color(9)
    big_text(e, text, 11, 0x63)
    gametime.delay(mem, e.clock, 5)
    _banner_note(mem)
    e.screen.set_color(1)
    big_text(e, text, 11, 0x63)
    gametime.delay(mem, e.clock, 5)


def anim_banner(e, text, tune):
    """21FD:000F."""
    _overlays.enter(e.mem, 8)                  # the thunk to ov8
    mem = e.mem
    mem.set_l(SOUND_PTR, mem.ds_ptr(0x4E8D))
    if 0 <= tune < 0xB:
        mem.set_w(SOUND_PTR, mem.uw(SOUND_PTR) + tune * 5 * 2)
    e.screen.set_color(0xC)
    _banner_frame(e)
    gametime.delay(mem, e.clock, 2)
    _banner_flash(e, text)
    gametime.delay(mem, e.clock, 0x14)


# ---- touchdown (20EA, 20BF)

PAGES_READY, PAGES_N, PAGES = 0x4C4F, 0x4C50, 0x4C52


def _pages_open(mem, n):
    """20BF:0007 + 0039: n screen pages for the animation (far heap)."""
    if mem.sb(PAGES_READY) == 0 and 0 < n <= 4:
        mem.set_w(PAGES_N, n)
    for k in range(mem.sw(PAGES_N)):
        mem.set_l(PAGES + k * 4, mem.malloc(0xD20))
    mem.set_b(PAGES_READY, 1)


def _pages_close(mem):
    """20BF:0083."""
    for k in range(mem.sw(PAGES_N) - 1, -1, -1):
        mem.free(mem.ul(PAGES + k * 4))
    mem.set_b(PAGES_READY, 0)


def _page(mem, k):
    """20BF:0263 / 00C9: select or show page k (screen only)."""
    if k < 0 or k >= mem.sw(PAGES_N):
        return
    if mem.sb(PAGES_READY) == 0:
        _pages_open(mem, mem.sw(PAGES_N))


def _random_color(e, base):
    """20EA:07B4: two draws."""
    a = e.rng.random_n(2)                                # RNG 20EA:07C3
    b = e.rng.random_n(0x10)                             # RNG 20EA:07D2
    e.screen.set_color(to_int16(div(b, 2) * 0x10 + base) if a else to_int16(base * 0x10 + b))


TD_TEXT = 0xAE36               # 9 x 40 bytes: the "TOUCHDOWN" picture as '*' and blanks
TD_PICTURE = 0x4C64            # 9 far pointers to its rows
TD_BAR = 0xAF9E                # 0x17 x 0xB1, NUL
TD_COLORS, TD_COLOR_I = 0x4C88, 0xAFBA
TD_NOTES = 0x4C8E
TD_TEXT_COLOR = 0xAFB6


def anim_touchdown(e):
    """20EA:0001 / 00A3."""
    _overlays.enter(e.mem, 8)                  # the thunk to ov8
    mem = e.mem
    _pages_open(mem, 3)
    name = rp.team_name(mem, mem.sw(fv.OFFENSE))
    if mem.sw(CFG_COLOR) in (1, 2):
        cs = [e.rng.random_n(7) + 1 for _ in range(4)]
        args = (cs[3], cs[2], cs[1], cs[0])
    else:
        args = (0, 7, 15, 7)
    _td_show(e, bytes(name), *args)
    _pages_close(mem)


def _td_show(e, name, a2, a3, a4, a5):
    mem = e.mem
    scr = e.screen
    mem.set_w(TD_COLOR_I, 0)
    mem.set_w(TD_TEXT_COLOR, 14)
    for r in range(9):
        p = mem.ul(TD_PICTURE + r * 4)
        k = 0
        while mem.far_ub(p, k) != 0:
            mem.set_b(TD_TEXT + r * 0x28 + k, 0x2A if mem.far_ub(p, k) != 0x20 else 0x20)
            k += 1
        mem.set_b(TD_TEXT + r * 0x28 + k, 0)
    for k in range(0x17):
        mem.set_b(TD_BAR + k, 0xB1)
    mem.set_b(TD_BAR + 0x17, 0)
    scr.set_color(0xE)
    for k in range(3):
        _page(mem, k)
    notes = TD_NOTES
    pick = to_int16(e.rng.random_n(7) + 1)      # RNG 20EA:0222 (rand() * 7 + 1)
    for k in range(3):
        _page(mem, k)
        row, width, col, height = 0xA, -1, 0x1E, 16
        while row >= 0:
            if mem.sw(SOUND_ON) != 0 and k == 0:
                if mem.sw(CFG_DELAY) > 0x64:
                    e.clock.timer_start(div(mem.sw(CFG_DELAY), 0x12C))
                    while e.clock.timer_tick() != 0:
                        pass
                notes += 2
            _random_color(e, pick)
            if mem.sw(CFG_COLOR) not in (1, 2):
                scr.set_color(mem.sw(TD_COLORS + mem.sw(TD_COLOR_I) * 2))
                mem.set_w(TD_COLOR_I, mem.sw(TD_COLOR_I) + 1)
                if mem.sw(TD_COLOR_I) > 2:
                    mem.set_w(TD_COLOR_I, 0)
            if row >= 0xA:
                scr.print_at(mem.cstr(TD_BAR), 10, 0x1D)
            row -= 1
            width += 2
            col -= 3
            height += 6
    _page(mem, 0)
    for k in range(3):
        _page(mem, k)
        scr.set_color(0)
        for r in range(9):
            scr.set_color((9, 0xC, 0xF)[(r + k) % 3])
            scr.print_at(mem.cstr(TD_TEXT + r * 0x28), r + 3, 0x14)
        for r in range(2, -1, -1):
            scr.set_color(a5 * 0x10 + a4 if k != r else a3 * 0x10 + a2)
    _page(mem, 0)
    upper = bytes(c - 0x20 if 0x61 <= c <= 0x7A else c for c in name)
    for k in range(3):
        _page(mem, k)
        start = div(to_int16(80 - big_width(mem, upper)), 2)
        wid = big_width(mem, upper)
        scr.set_color(a4)
        scr.set_color(mem.sw(TD_TEXT_COLOR))
        big_text(e, upper, 17, 0x63)
        scr.set_color(a3 * 0x10 + a2)
        pos = to_int16(2 - k)
        while True:
            lim = to_int16(wid * 2 + (0xA if k == 0 else (9 if wid % 3 == 0 else 0xA)))
            if not lim > pos:
                break
            if wid + 1 > pos:
                r_, c_ = 0x10, to_int16(start - 1 + pos)
            elif wid + 5 >= pos:
                scr.print_at(mem.cstr(0x4C62), to_int16(pos + 0x10 - wid - 1), to_int16(start + 1 + wid))
                r_, c_ = to_int16(pos + 0x10 - wid - 1), to_int16(wid + start)
            elif wid * 2 + 6 > pos:
                r_, c_ = 0x14, to_int16(wid + start - (pos - wid - 5))
            else:
                scr.print_at(mem.cstr(0x4C62), to_int16(0x14 - (pos - wid * 2 - 6)), to_int16(start - 2))
                r_, c_ = to_int16(0x14 - (pos - wid * 2 - 6)), to_int16(start - 1)
            scr.print_at(mem.cstr(0x4C62), r_, c_)
            pos = to_int16(pos + 3)
    k = 0x2D
    while k > 1:
        _page(mem, k % 3)
        k -= 1
    _page(mem, 1)
    scr.set_color(a5 * 0x10 + a4)
    gametime.delay(mem, e.clock, 0xA)


# ---- kick (216B)

KICK_COLORS = 0x4CA8           # 6 words: field / end zone / goal post colours
GROUND_ROW = 0x4CA6
POST_L, POST_R, POST_C = 0xAFFC, 0xAFFE, 0xB000
KICK_PIECES = 0xAFBE


def _kick_color(mem, row, col):
    """216B:026B: the background colours of the 4 cells at row, col..col+3 (goal post,
    cross bar, sky, field or end zone)."""
    if row >= mem.sw(GROUND_ROW):
        base = mem.sw(KICK_COLORS + 8)
    elif row > 0x12:
        base = mem.sw(KICK_COLORS + 2)
    else:
        base = mem.sw(KICK_COLORS)
    for k in range(4):
        c = to_int16(col + k)
        if _in_post(mem, row, c):
            v = mem.sw(KICK_COLORS + 6) if _in_bar(mem, row, c) else mem.sw(KICK_COLORS + 4)
        else:
            v = base
        mem.set_w(0xAFF4 + k * 2, v)


def _in_post(mem, row, col):
    if row < 5:
        return 0
    if row < 0x11:
        return 1 if ((col >= mem.sw(POST_L) and mem.sw(POST_L) + 1 > col)
                     or (col <= mem.sw(POST_R) and mem.sw(POST_R) - 1 < col)) else 0
    if row < 0x12:
        return 1 if mem.sw(POST_L) <= col <= mem.sw(POST_R) else 0
    if row < 0x16:
        return 1 if mem.sw(POST_C) <= col < mem.sw(POST_C) + 3 else 0
    return 0


def _in_bar(mem, row, col):
    return 1 if (0x12 <= row < 0x16 and mem.sw(POST_C) <= col < mem.sw(POST_C) + 3) else 0


def _kick_ball(e, row, col, mode):
    """216B:0001: the ball (4 cells) at row, col (screen and sound only)."""


def anim_kick(e, how):
    """216B:032F: the ball's flight past the goal posts; how picks the path."""
    _overlays.enter(e.mem, 8)                  # the thunk to ov8
    mem = e.mem
    scr = e.screen
    if mem.sw(CFG_COLOR) in (0, 4, 3, 5, 6):
        for k, v in enumerate((0, 0, 7, 7, 0, 15)):
            mem.set_w(KICK_COLORS + k * 2, v)
    if how > 4:
        how = 4
    steps = mem.sw(0x4CB4 + how * 2)
    rows, cols, modes = 0x4CBE + how * 0x1E, 0x4D54 + how * 0x1E, 0x4DEA + how * 0x1E
    left = bytes((196, 196, 191))
    right = bytes((218, 196, 196))
    for k in range(3):
        mem.set_b(KICK_PIECES + k, 219)
    mem.set_b(0xAFC1, 223)
    mem.set_b(0xAFC2, 0)
    for k in range(0x1E):
        mem.set_b(0xAFC3 + k, 219)
    mem.set_b(0xAFE1, 0)
    for k in range(0xC):
        mem.set_b(0xAFE2 + k, 219)
    mem.set_b(0xAFEE, 0)
    for k, v in enumerate((17, 219, 219, 16, 0)):
        mem.set_b(0xAFEF + k, v)
    scr.set_color(mem.sw(KICK_COLORS) * 0x10)
    scr.set_color(mem.sw(KICK_COLORS + 2) * 0x10)
    scr.set_color(mem.sw(KICK_COLORS + 8) * 0x10 + mem.sw(0xAFBC))
    scr.set_color(mem.sw(KICK_COLORS + 4))
    mem.set_w(POST_L, 0x18)
    mem.set_w(POST_R, to_int16(mem.sw(POST_L) + 0x1E - 1))
    mem.set_w(POST_C, 0x26)
    scr.print_at(mem.cstr(0xAFC3), 0x11, mem.sw(POST_L))
    scr.set_color(mem.sw(KICK_COLORS + 2) * 0x10 + mem.sw(KICK_COLORS + 6))
    scr.set_color(mem.sw(KICK_COLORS) * 0x10 + 0xE)
    if how in (0, 2):
        scr.print_at(right, 4, mem.sw(POST_L))
        scr.print_at(right, 4, mem.sw(POST_R))
    else:
        scr.print_at(left, 4, to_int16(mem.sw(POST_L) - 2))
        scr.print_at(left, 4, to_int16(mem.sw(POST_R) - 2))
    for k in range(steps):
        r, c = mem.sw(rows + k * 2), mem.sw(cols + k * 2)
        _kick_color(mem, r, c)
        _kick_ball(e, r, c, mem.sw(modes + k * 2))
        if k > 3:
            r, c = mem.sw(rows + (k - 4) * 2), mem.sw(cols + (k - 4) * 2)
            _kick_color(mem, r, c)
            _kick_ball(e, r, c, 2)
        gametime.delay(mem, e.clock, 1)
    k = to_int16(steps - 4)
    while to_int16(steps - 1) > k:
        r, c = mem.sw(rows + k * 2), mem.sw(cols + k * 2)
        _kick_color(mem, r, c)
        _kick_ball(e, r, c, 2)
        gametime.delay(mem, e.clock, 1)
        k += 1
    if mem.sw(modes + (steps - 1) * 2) > 4:
        r, c = mem.sw(rows + (steps - 1) * 2), mem.sw(cols + (steps - 1) * 2)
        _kick_color(mem, r, c)
        _kick_ball(e, r, c, 2)


# ================================================================== penalties

def penalty_automatic(mem):
    """1A09:1D5B: penalties that are always enforced."""
    p = mem.sw(rp.PENALTY_PENDING)
    return 1 if p in (0x19, 0x39, 0x3A, 0x14, 0x15, 0x16, 0x17, 0x18, 0x2B, 0x2C) or p > 0x5A else 0


def penalty_chooser(mem):
    """1A09:1DD7: the team that accepts or declines (the non-offending one)."""
    p = mem.sw(rp.PENALTY_PENDING)
    if p < 0x1E:
        return mem.sw(PRE_DEFENSE)
    if p < 0x32:
        return mem.sw(PRE_OFFENSE)
    if p < 0x46:
        return mem.sw(PRE_DEFENSE)
    if p < 0x5A:
        return mem.sw(PRE_OFFENSE)
    return mem.sw(PRE_OFFENSE)


def restore_pre_snap(mem):
    """1A09:1E5A."""
    w = mem.set_w
    w(fv.SITUATION, mem.sw(PRE_SITUATION))
    w(rp.PLAY_CALL, mem.sw(PRE_CALL))
    w(fv.OFFENSE, mem.sw(PRE_OFFENSE))
    w(fv.DEFENSE, mem.sw(PRE_DEFENSE))
    set_dirs(mem, mem.sw(PRE_OFFENSE), mem.sw(PRE_DIR))
    w(fv.BALL_ON, mem.sw(PRE_BALL))
    w(fv.LINE_TO_GAIN, mem.sw(PRE_LTG))
    w(fv.DOWN, mem.sw(PRE_DOWN))
    w(rp.IS_TOUCHDOWN, 0)
    w(rp.IS_SAFETY, 0)
    w(rp.POSSESSION_CHANGED, 0)


RETURN_FOULS = (0x35, 0x36, 0x37, 0x38, 0x47, 0x48, 0x49, 0x4A)


def penalty(e):
    """1A09:0F28: spot of the foul, the window, accept or decline, enforcement."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem = e.mem
    w = mem.set_w
    w(PEN_DOWN_FLAG, 0)
    code = mem.sw(rp.PENALTY_PENDING)
    if code == 0x19:
        w(rp.PEN_SPOT_YARDS, 0)
        w(rp.PEN_BALL_ON, mem.sw(fv.BALL_ON))
        w(rp.PEN_DIR, team_dir(mem, mem.sw(fv.OFFENSE)))
        if mem.sw(rp.UNDO) == 0:
            raise NotPorted('delay of game (pre-snap picture)')
        w(POINTS_UNDO, 0)
    spot_yards = mem.sw(rp.PEN_SPOT_YARDS)
    if code in (0xC, 0xD) and mem.sw(PRE_SITUATION) == 1:
        n = min(mem.sw(rp.RUSH_YARDS), spot_yards)
        w(PEN_SPOT, to_int16(to_int16(n * mem.sw(rp.PEN_DIR)) + mem.sw(rp.PEN_BALL_ON)))
    elif code in (0x47, 0x48, 0x49, 0x4A):
        n = min(mem.sw(RETURN_YARDS), spot_yards)
        w(PEN_SPOT, to_int16(to_int16(n * mem.sw(rp.PEN_DIR)) + mem.sw(rp.PEN_BALL_ON)))
    else:
        w(PEN_SPOT, to_int16(to_int16(mem.sw(rp.PEN_DIR) * spot_yards) + mem.sw(rp.PEN_BALL_ON)))
    if mem.sw(PEN_SPOT) < 0 or mem.sw(PEN_SPOT) > 0x64:
        if code == 0x29:
            w(rp.CLOCK_RUNNING, 0)
            w(rp.PASS_ATT, 1)
            w(rp.SLOT_PASSER, 10)
        w(rp.PENALTY_PENDING, 0)
        return
    rec = PENALTY_TABLE
    k = 0
    while k < 0x2B and mem.sw(rec) != code:
        rec += 0xC
        k += 1
    if k == 0x2B:
        w(rp.PENALTY_PENDING, 0)
        return
    w(rp.CLOCK_RUNNING, 0)
    whistle(e)
    flag = mem.sw(rec + 4)
    yards = penalty_window(e, mem.sw(rec + 2), flag, mem.ul(rec + 8))
    if penalty_accept(e, yards, flag):
        code = mem.sw(rp.PENALTY_PENDING)
        if code in (0x4B, 0x4C):
            fv.erase_fd_marker(mem, e.screen)
        fv.erase_ball(mem, e.screen)
        restore_pre_snap(mem)
        if code in RETURN_FOULS:
            w(fv.OFFENSE, mem.sw(RET_OFFENSE))
            w(fv.DEFENSE, mem.sw(PRE_OFFENSE))
            set_dirs(mem, mem.sw(RET_OFFENSE), mem.sw(RET_DIR))
            w(fv.SITUATION, 2)
        elif code in (0x4B, 0x4C):
            w(fv.SITUATION, 2)
        from .situation import hurry_up
        hurry_up(mem)
        score_cleared(e)
        penalty_enforce(e, mem.sw(PEN_SPOT), yards, flag)
        w(PEN_ACCEPTED, 1)
        w(PEN_YARDS, yards)
        if code == 0x19:
            raise NotPorted('delay of game statistics')
        w(PEN_DOWN_FLAG, mem.sw(rec + 6))
        if (code == 0xC and mem.sw(PRE_SITUATION) == 2) or (code == 0xD and mem.sw(PRE_SITUATION) == 2):
            w(PEN_DOWN_FLAG, 0)
        if flag == 1:
            fv.first_down(mem, e.screen)
        elif flag == -1:
            rp.next_down(e)
        if mem.sw(fv.SITUATION) != 1:
            fv.show_down_and_distance(mem, e.screen)
            fv.draw_fd_marker(mem, e.screen)
            if mem.sw(fv.DOWN) == 4:
                w(fv.SITUATION, 3)
        else:
            fv.clear_down_box(mem, e.screen)
            fv.show_yard_line(mem, e.screen)
            fv.erase_fd_marker(mem, e.screen)
    else:
        w(rp.PENALTY_PENDING, 0)
    popup_close(e, 0x320)


def _put_on(mem, auto, team, spot):
    fmt = b'%s will be put on %d yardline.' if auto else b'Accepting will put %s on %d yardline.'
    return c_sprintf(fmt, rp.team_name(mem, team), spot)


def penalty_window(e, yards, flag, name_ptr):
    """1A09:1334: the penalty window; returns the yards to enforce (half the distance to
    the goal at most), signed."""
    mem = e.mem
    w = mem.set_w
    against = 2 if penalty_chooser(mem) == 1 else 1
    w(PEN_AGAINST, against)
    auto = penalty_automatic(mem)
    foul_at = to_int16(to_int16(mem.sw(rp.PEN_DIR) * mem.sw(rp.PEN_SPOT_YARDS)) + mem.sw(rp.PEN_BALL_ON))
    if foul_at > 0x32:
        foul_at = to_int16(0x64 - foul_at)
    n = abs(yards)
    keep_off, keep_def = mem.sw(fv.OFFENSE), mem.sw(fv.DEFENSE)
    keep_dir = team_dir(mem, mem.sw(fv.OFFENSE))
    keep_ball = mem.sw(fv.BALL_ON)
    w(fv.OFFENSE, mem.sw(PRE_OFFENSE))
    w(fv.DEFENSE, mem.sw(PRE_DEFENSE))
    set_dirs(mem, mem.sw(PRE_OFFENSE), mem.sw(PRE_DIR))
    code = mem.sw(rp.PENALTY_PENDING)
    if code in RETURN_FOULS:
        w(fv.OFFENSE, mem.sw(RET_OFFENSE))
        w(fv.DEFENSE, mem.sw(PRE_OFFENSE))
        set_dirs(mem, mem.sw(RET_OFFENSE), mem.sw(RET_DIR))
    w(fv.BALL_ON, mem.sw(PEN_SPOT))
    team = mem.sw(fv.OFFENSE)
    half = 0
    ytg = yards_to_goal(mem)
    if (yards > 0 and div(ytg, 2) < yards) or (yards < 0 and to_int16(-yards) > div(to_int16(100 - ytg), 2)):
        n = div(ytg, 2) if yards > 0 else div(to_int16(100 - ytg), 2)
        half = 1
    signed = n if yards >= 0 else to_int16(-n)
    new_spot = to_int16(to_int16(team_dir(mem, mem.sw(fv.OFFENSE)) * signed) + mem.sw(PEN_SPOT))
    if new_spot > 0x32:
        new_spot = to_int16(0x64 - new_spot)
    w(fv.OFFENSE, keep_off)
    w(fv.DEFENSE, keep_def)
    set_dirs(mem, keep_off, keep_dir)
    w(fv.BALL_ON, keep_ball)
    lines = 3
    title = c_sprintf(b'Penalty, %s,', mem.far_cstr(name_ptr))
    if code > 0x5A:
        return _offsetting_window(e, title, signed)
    put_on = _put_on(mem, auto, team, new_spot)
    called = c_sprintf(b'Called against the %s at the %d,', rp.team_name(mem, against), foul_at)
    if flag == 1:
        if code not in (0x47, 0x48, 0x49, 0x4A):
            lines += 1
    elif flag == -1:
        lines += 1
    if yards != 0:
        lines += 1
    width = max(len(title), len(put_on))
    width = max(width, len(called))
    col = to_int16(0x28 - div(width, 2) - 3)
    e.screen.set_color(0xC)
    popup_open(e, 0xD, col, lines, width + 2, -2, 0x20, 0x320)
    scr = e.screen
    scr.print_event('penalty', title, 0xE, col + 2)
    scr.print_event('penalty', called, 0xF, col + 2)
    row = 3
    if half:
        scr.print_event('penalty', b'Half the distance to the goal,', row + 0xD, col + 2)
        row += 1
    elif n != 0:
        scr.print_event('penalty', c_sprintf(b'* * * %d yard penalty, * * * ', n), row + 0xD, 0x1A)
        row += 1
    scr.print_event('penalty', put_on, row + 0xD, col + 2)
    row += 1
    if flag == 1:
        if code not in (0x47, 0x48, 0x49, 0x4A):
            scr.print_event('penalty', b'* * * Automatic first down. * * *', row + 0xD, 0x18)
    elif flag == -1:
        # printed at 1A09:190C, past the range oracle/pbp.py keeps as the penalty window,
        # so the reference play-by-play leaves this line out (issue #34)
        scr.print_at(b'* * * Loss of down. * * *', row + 0xD, 0x1C)
    gametime.delay(mem, e.clock, 0x14)
    gametime.delay(mem, e.clock, 0x14)
    return signed


# The width of the "Called against" line in penalty_window (bp-0x36) is never set for
# offsetting penalties: the slot keeps what was last written there. With the sound on
# that is a frame pointer saved under the tone routine of the referee's whistle
# (130A:0915 -> 130A:09DF -> 15A6:0004), which penalty calls just before the window:
# the window's own frame pointer - 0x1E, a stack address near the top of the data
# segment and so negative as a signed int; it is never the longest line (issue #17).
# In every offsetting penalty of the oracle's games it is 0xFED4 (the window's bp 0xFEF2).
OFFSETTING_STALE_WIDTH = -0x12C


def _offsetting_window(e, title, signed):
    """1A09:1334 for offsetting penalties (codes above 0x5A): three lines, "Offsetting
    Penalties," and "Yardage Cancelled." under the title. The width is the longest of the
    title, 21 and the stale slot (OFFSETTING_STALE_WIDTH)."""
    mem = e.mem
    if mem.sw(SOUND_ON) == 0:
        # without the tone routine the slot holds what the whistle's draws left there
        raise NotPorted('offsetting penalties with the sound off (another stale width)')
    width = max(len(title), 0x15)
    width = max(width, OFFSETTING_STALE_WIDTH)
    col = to_int16(0x28 - div(width, 2) - 3)
    e.screen.set_color(0xC)
    popup_open(e, 0xD, col, 3, width + 2, -2, 0x20, 0x320)
    scr = e.screen
    scr.print_event('penalty', title, 0xE, col + 2)
    scr.print_event('penalty', b'Offsetting Penalties,', 0xF, col + 2)
    scr.print_event('penalty', b'Yardage Cancelled.', 0x10, col + 2)
    gametime.delay(mem, e.clock, 0x14)
    gametime.delay(mem, e.clock, 0x14)
    return signed


def penalty_enforce(e, spot, yards, flag):
    """1A09:194D."""
    mem = e.mem
    mem.set_w(fv.BALL_ON, spot)
    fv.draw_ball(mem, e.screen)
    was_first = 0
    if mem.sw(PRE_SITUATION) in (1, 2) and yards_to_gain(mem) < 0:
        was_first = 1
    td, sf = rp.goal_line_cross(e, yards)
    if (td or sf) and (spot == 0 or spot == 0x64):
        mem.set_w(rp.YARDS_SHOWN, 0)
    gametime.delay(mem, e.clock, 0xA)
    fv.move_ball(mem, e.clock, e.screen, mem.sw(rp.YARDS_SHOWN), mem.sw(fv.BALL_ON), 0x1770)
    if was_first == 0:
        need = yards_to_gain(mem)
        if need < 0 or flag == 1 or (need == 0 and mem.sw(rp.YARDS_SHOWN) != 0):
            if mem.sw(PRE_SITUATION) in (1, 2) or mem.sw(rp.PENALTY_PENDING) in (0x4B, 0x4C):
                mem.set_w(FIRST_DOWN_PEN, 1)
            fv.first_down(mem, e.screen)
    fv.maybe_first_down(mem, e.screen)


def penalty_accept(e, yards, flag):
    """1A09:1A57: automatic penalties are taken; a computer coach declines by rule, a
    human is asked."""
    mem = e.mem
    if penalty_automatic(mem):
        return 1
    team = penalty_chooser(mem)
    coach = mem.sw(COACH_TEAM1 if team == 1 else COACH_TEAM2)
    ytg = yards_to_goal(mem)
    need = yards_to_gain(mem)
    ball = mem.sw(fv.BALL_ON)
    if coach != 2:
        raise NotPorted('a human coach accepts or declines')
    code = mem.sw(rp.PENALTY_PENDING)
    gain = mem.sw(rp.GAIN_FOR_MEASURE)
    down = mem.sw(fv.DOWN)
    if code < 0x1E:
        if mem.sw(rp.IS_SAFETY) != 0:
            return 0
        if mem.sw(rp.POSSESSION_CHANGED) != 0:
            return 0
        if gain < 0:
            if to_int16(yards + 5) >= gain:
                return 0
            if yards == -5:
                return 0
        if ytg > 0x28:
            if yards == -5 and down == 3:
                return 0
        elif to_int16(abs(yards) + gain) < 0xA and need > 1:
            return 0
        if down == 4 and need >= 1:
            return 0
        return 1
    if code < 0x32:
        if mem.sw(rp.POSSESSION_CHANGED) == 0:
            if mem.sw(rp.IS_TOUCHDOWN) != 0:
                return 0
            if flag != 1 and need > 0 and to_int16(gain - 3) > yards:
                return 0
            if gain > 0 and gain > yards and need < 0:
                return 0
        return 1
    if code < 0x46:
        if mem.sw(fv.OFFENSE) == mem.sw(PRE_DEFENSE) and mem.sw(rp.POSSESSION_CHANGED) == 0:
            if mem.sw(rp.IS_TOUCHDOWN) != 0:
                return 0
            if code in (0x33, 0x34, 0x3C):
                target = to_int16(to_int16(mem.sw(PRE_DIR) * yards) + mem.sw(PEN_SPOT))
                if mem.sw(RET_DIR) < 0:
                    if to_int16(ball - target) < 0x28:
                        return 0
                elif to_int16(target - ball) < 0x28:
                    return 0
        return 1
    if code < 0x5A:
        if mem.sw(fv.OFFENSE) == mem.sw(PRE_OFFENSE) and mem.sw(rp.POSSESSION_CHANGED) != 0:
            return 0
    return 1


HANDLERS = {3: h_punt, 5: h_field_goal, 6: h_kickoff, 10: h_onside, 12: h_squib,
            17: h_kneel, 18: h_spike, 19: safety, 20: h_free_kick, 21: extra_point}
