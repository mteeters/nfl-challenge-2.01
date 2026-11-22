"""The game flow (root 0031 and what it calls): the start of a game, the quarters, the
breaks between them, the half-time and end-of-game statistics screen, overtime and the
coin toss, up to the "Another game" question.

    play_game          0031:000F   the whole game, up to the STATS.LOG writer (0031:0458)
    game_setup         0031:070E   the scoreboard, the clocks and the counters
    play_quarter       0031:07FD   snaps until the quarter's clock has run out
    first_quarter      0031:0B5C   the opening kickoff
    next_quarter       0031:0B88   quarters 2 and 4: the teams change ends
    second_half        0031:0BA8   the second-half kickoff
    overtime_toss      0031:0AB4   the coin toss for overtime
    quarter_break      0031:0C15   the injured players come back (between_quarters)
    end_of_quarter     0031:09F7   "End of quarter" and a wait
    clock_runoff       0AAB:0A59   seconds off the clock between snaps
    between_quarters   ov0 1A6D:500A
    stats_screen       ov7 1E02:0004 / 03EB   the statistics after the half and the game

As in the steps before, the computer-against-computer games press no key: every path that
needs one (a human coach, the statistics pages, quitting, saving) raises
report.NotPorted.

play_game calls e.checkpoint(name) (when the engine has one) at the points the oracle
checker compares: 'quarter' at each play_quarter call, 'quarter_end' after it, 'end' at
0031:0458.
"""
from . import overlays as _overlays
from . import after
from . import coach
from . import fieldview as fv
from . import gametime
from . import report as rp
from . import softfloat as sf
from . import specials as sp
from . import stats
from .crt import sprintf
from .field import team_dir
from .report import NotPorted
from .rng import to_int16
from .situation import hurry_up

QUARTER = 0x57EA
TIMEOUTS1, TIMEOUTS2 = 0x5BDC, 0x5BDE
PLAY_CALL = 0x3CA4
SITUATION = 0x688F
CLOCK_MIN, CLOCK_SEC, CLOCK_RUNNING = 0x6719, 0x6717, 0x66FF
PLAY_CLOCK_ON = 0x66FD
DOS_HOURS, DOS_MINUTES = 0x6701, 0x670F
START_HOURS, START_MINUTES = 0x6703, 0x6705
TWO_MIN_FLAGS = (0x671F, 0x671D, 0x671B, 0x6721, 0x6723)   # 0AAB:038D clears them
LAST_SECONDS = 0x6723           # the last 10 seconds have been run off once (clock_runoff)
SCORE1, SCORE2 = 0x4122, 0x4124
QSCORE1, QSCORE2 = 0x6765, 0x676F
SCORE_COLUMN = 0x4126           # 1: the scoreboard has an overtime column
QUARTER_COLOR = 0x5164
STATS_TEAM1, STATS_TEAM2 = 0x57C0, 0x5796
OPT_FAST, OPT_NO_DELAY = 0x44B2, 0x44B0
GRAPHICS_ON = 0x41A7
COACH1, COACH2 = 0x83CB, 0x83FC
SIDE1, SIDE2 = 0x83CD, 0x83FE   # -1 / 1: the half of the screen of each team's windows
ADVANCED1, ADVANCED2 = coach.ADVANCED1, coach.ADVANCED2
RESUME = 0x4FB5                 # play_game continues a loaded game
SEASON = 0x4FB3                 # a game of a season (SEASON.NFL)
STATS_LOG = 0x3C74              # 1: STATS.LOG is written after the game (step 3.11)
SEASON_GAME, SEASON_GAMES = 0x4EFD, 0x4F01
LAST_QUARTER = 0x3CA0           # the quarter play_quarter last ended
SUDDEN_DEATH = 0x3C7A
QUARTER_OVER = 0x3C72
QUIT, GAME_OVER, GAME_OVER2, GAME_OVER3 = 0x41BF, 0x45CB, 0x3C9C, 0x3C9E
UNDO = 0x41C1
IN_PLAY = 0x41B5
ANOTHER_GAME = 0x3C62
CFG_DELAY = 0x5160
BREAK_PENDING, IN_BREAK, BREAK_DONE = 0x3C76, 0x3C78, 0x8517
KICKOFF_TEAM = 0x842D           # 1: team 2 kicks off the second half
SCOUT1, SCOUT2 = 0x6AF1, 0x6B12
SCOUT_DOWN = 0x68FB
LINEUP_SAVE1, LINEUP_SAVE2 = 0x8559, 0x8585
TEAM1, TEAM2 = 0x516A, 0x5478
SPECIAL_TEAMS = 0x6B61
SPRINTF_BUF = 0x49CF            # far pointer to the statistics screen's sprintf buffer
STATS_FILE = 0x20C8             # "J"
STATS_ROWS, STATS_COLS = 21, 80  # the size of screen file J
LAST_SCREEN = 0x8513
HIDE1, HIDE2 = fv.HIDE1, fv.HIDE2


def _checkpoint(e, name):
    f = getattr(e, 'checkpoint', None)
    if f is not None:
        f(name)


def _tied(mem):
    return coach.get_score(mem, 1) == coach.get_score(mem, 2)


def _gotoxy(e, row, col):
    e.screen.gotoxy(row, col)


# ================================================================== clocks and scoreboard (0AAB, 0C5F)

def init_game_clock(e):
    """0AAB:038D: 15:00, stopped, no warnings given; the time of day at the start."""
    mem = e.mem
    mem.set_w(CLOCK_MIN, 0xF)
    mem.set_w(CLOCK_SEC, 0)
    mem.set_w(CLOCK_RUNNING, 0)
    for a in TWO_MIN_FLAGS:
        mem.set_w(a, 0)
    e.clock.read_dos_time()
    mem.set_w(START_HOURS, mem.sw(DOS_HOURS))
    mem.set_w(START_MINUTES, mem.sw(DOS_MINUTES))


def show_game_clock(e):
    """0AAB:05FD: the clock box (rows 0-2) and the time."""
    e.screen.set_color(0x70)
    for r in range(3):
        e.screen.print_at(b'       ', r, 0)
    gametime.show_minutes(e.mem, e.screen)
    gametime.show_seconds(e.mem, e.screen)


def draw_field(e):
    """0AAB:0150: the field strip and the goal posts (screen only; skipped in fast mode
    without graphics)."""


def show_labels(e):
    """0AAB:0E5E."""
    e.screen.set_color(4)
    e.screen.print_at(b' Yard:', 0, 0x39)
    e.screen.print_at(b' Timeouts', 0, 0x2E)
    e.screen.print_at(b' To Go:', 2, 0x39)
    e.screen.print_at(b' Down:', 1, 0x39)


def start_play_clock(mem):
    """0AAB:05B1."""
    mem.set_w(PLAY_CLOCK_ON, 1)


def stop_play_clock(mem):
    """0AAB:05BF."""
    mem.set_w(PLAY_CLOCK_ON, 0)


def first_down_marker_at_line(e):
    """0AAB:0302: the first-down marker at the line to gain (the ball marker's column
    worked out for that yard line, then put back)."""
    mem = e.mem
    col = mem.sw(fv.BALL_COL)
    ball = mem.sw(fv.BALL_ON)
    ltg = mem.sw(fv.LINE_TO_GAIN)
    d = team_dir(mem, mem.sw(fv.OFFENSE))
    mem.set_w(fv.BALL_ON, ltg)
    c, _row = fv.marker_position(mem)
    if c > 0x45:
        c = 0x45
    if c < 9:
        c = 9
    mem.set_w(fv.BALL_COL, c)
    fv.place_fd_marker(mem, e.screen, ltg, d)
    mem.set_w(fv.BALL_COL, col)
    mem.set_w(fv.BALL_ON, ball)


def clock_runoff(e):
    """0AAB:0A59: with the clock running, 6-8 seconds between snaps (15-17 when the
    offense is not in its hurry-up and 27 seconds or more are left; one draw); under 15
    seconds 5, under 12 3, under 10 one second, once."""
    mem = e.mem
    if mem.sw(CLOCK_RUNNING) == 0:
        return
    left = to_int16(mem.sw(CLOCK_MIN) * 0x3C + mem.sw(CLOCK_SEC))
    n = e.rng.random_n(3)                                # RNG 0AAB:0A86
    if left < 0x1B or hurry_up(mem) != 0:
        n += 6
    else:
        n += 0xF
    if left < 0xA:
        if mem.sw(LAST_SECONDS) == 0:
            n = 1
            mem.set_w(LAST_SECONDS, 1)
    elif left < 0xC:
        n = 3
    elif left < 0xF:
        n = 5
    gametime.run_clock(mem, e.screen, n)


def clear_scores(mem):
    """0C5F:0007."""
    mem.set_w(SCORE_COLUMN, 0)
    mem.set_w(SCORE2, 0)
    mem.set_w(SCORE1, 0)
    for k in range(5):
        mem.set_w(QSCORE2 + 2 * k, 0)
        mem.set_w(QSCORE1 + 2 * k, 0)


def overtime_column(mem):
    """0C5F:01E0."""
    mem.set_w(SCORE_COLUMN, 1)


def show_team_names(e):
    """0C5F:03BE."""
    e.screen.set_color(2)
    e.screen.print_at(rp.team_name(e.mem, 1), 2, 0xC)
    e.screen.set_color(4)
    e.screen.print_at(rp.team_name(e.mem, 2), 1, 0xC)


def quarter_color(e, quarter, k):
    """0C5F:057A: the current quarter's number is highlighted."""
    if quarter == k:
        e.mem.set_w(QUARTER_COLOR, 0)
        e.screen.set_color(14)
    else:
        e.screen.set_color(6)


def show_quarters(e):
    """0C5F:0412: the scoreboard's line and quarter numbers (1-4, T or O and T)."""
    mem, scr = e.mem, e.screen
    scr.set_color(6)
    _gotoxy(e, 0, 0xC)
    c = 0xC
    while to_int16(mem.sw(SCORE_COLUMN) * 4 + 0x2A) >= c:
        scr.putch(0xC4)
        c += 1
    q = mem.sw(QUARTER)
    k = 1
    while to_int16(mem.sw(SCORE_COLUMN) + 6) > k:
        quarter_color(e, q, k)
        _gotoxy(e, 0, k * 4 + 0x13)
        if k < 5:
            scr.putch(k + 0x30)
        elif mem.sw(SCORE_COLUMN) != 0 and k == 5:
            scr.putch(0x4F)
        else:
            scr.putch(0x54)
        k += 1


def reset_coach_memory(mem):
    """0FAC:15E8: clock modes, scouting counters, last categories."""
    mem.set_w(coach.CLOCK_MODE1, 0)
    mem.set_w(coach.CLOCK_MODE2, 0)
    mem.set_w(0x4213, 0)
    mem.set_w(0x4215, 0)
    for a in (SCOUT1, SCOUT1 + 1, SCOUT1 + 2, SCOUT2, SCOUT2 + 1, SCOUT2 + 2):
        mem.set_b(a, 0)
    for k in range(2):
        for base in (0x6AF4 + k * 0xF, 0x6B15 + k * 0xF):
            for i in range(4):
                mem.set_b(base + i, 0)
            mem.set_b(base + 8, 2)
            mem.set_b(base + 9, 0)
            mem.set_b(base + 0xA, 0)
    mem.set_b(SCOUT_DOWN, 5)
    mem.set_w(coach.LAST_DEF1, mem.sw(coach.LAST_OFF_CAT))
    mem.set_w(coach.LAST_DEF2, mem.sw(coach.LAST_OFF_CAT))
    mem.set_w(coach.LAST_OFF1, mem.sw(0x678D))
    mem.set_w(coach.LAST_OFF2, mem.sw(0x678D))


def clear_team_stats(mem, at):
    """ov3 197C:0123 / 0138: the 21 words of a team's statistics."""
    for k in range(21):
        mem.set_w(at + 2 * k, 0)


def crowd(e):
    """130A:0980: crowd noise before the snap (two draws; sound only)."""
    n = e.rng.random_n(5) + 2                            # RNG 130A:098F
    f = e.rng.random_n(0x64) + 0x64                      # RNG 130A:09A1
    for _ in range(n):
        sp._sound(e.mem, f, 4)
        sp._sound(e.mem, 0x7FFF, 1)


# ================================================================== the setup and the quarters (0031)

def game_setup(e):
    """0031:070E."""
    mem = e.mem
    e.screen.set_color(5)
    if mem.sw(COACH1) == 1 or mem.sw(COACH2) == 1:
        if mem.sw(OPT_FAST) != 0:                       # 0E39:15BA
            mem.set_w(OPT_FAST, 0)
            mem.set_w(OPT_NO_DELAY, 0)
            mem.set_w(GRAPHICS_ON, mem.sw(0x68ED))
            mem.set_w(0x3C64, mem.sw(0x68EF))
            mem.set_w(0x41C5, mem.sw(0x41E7))
    fast = mem.sw(OPT_FAST)
    mem.set_w(OPT_FAST, 0)
    draw_field(e)
    mem.set_w(OPT_FAST, fast)
    init_game_clock(e)
    coach.reset_play_clock(e)
    show_game_clock(e)
    show_team_names(e)
    clear_scores(mem)
    new_game_counters(mem)
    show_quarters(e)
    sp.show_score(e)
    show_labels(e)
    for a in (SUDDEN_DEATH, 0x41B7, 0x41B9, 0x41BB, 0x41BD, UNDO, 0x3CA8):
        mem.set_w(a, 0)
    mem.set_w(CLOCK_RUNNING, 0)                         # 0AAB:05DA
    stop_play_clock(mem)
    for k in range(16):
        mem.set_w(0x3C7C + 2 * k, 0)


def new_game_counters(mem):
    """0031:0A56: quarter 1, three timeouts each."""
    mem.set_w(QUARTER, 1)
    mem.set_w(TIMEOUTS2, 3)
    mem.set_w(TIMEOUTS1, 3)


def new_period(e):
    """0031:0A6E: the ball marker off, the clocks reset, no play call."""
    mem = e.mem
    fv.erase_ball(mem, e.screen)
    init_game_clock(e)
    show_game_clock(e)
    coach.reset_play_clock(e)
    mem.set_w(PLAY_CALL, 0)


def kickoff_setup(e):
    """0031:0A8F: a kickoff from the kicking team's 35."""
    mem = e.mem
    mem.set_w(SITUATION, 1)
    fv.clear_down_box(mem, e.screen)
    sp.kickoff_spot(e, team_dir(mem, mem.sw(fv.OFFENSE)))


def redraw_board(e):
    """0031:0BF5: the hurry-up indicator, the score, the quarters, the ball."""
    mem = e.mem
    hurry_up(mem)
    sp.show_score(e)
    fv.erase_ball(mem, e.screen)
    show_quarters(e)
    fv.draw_ball(mem, e.screen)


def swap_directions(mem):
    """0031:0CF6."""
    d = mem.sw(sp.DIR_TEAM1)
    mem.set_w(sp.DIR_TEAM1, mem.sw(sp.DIR_TEAM2))
    mem.set_w(sp.DIR_TEAM2, d)


def flip_field(mem):
    """0BFF:0166: the ball and the line to gain seen from the other end."""
    mem.set_w(fv.BALL_ON, to_int16(0x64 - mem.sw(fv.BALL_ON)))
    mem.set_w(fv.LINE_TO_GAIN, to_int16(0x64 - mem.sw(fv.LINE_TO_GAIN)))


def first_quarter(e):
    """0031:0B5C."""
    mem = e.mem
    new_period(e)
    mem.set_w(QUARTER, 1)
    mem.set_w(TIMEOUTS2, 3)
    mem.set_w(TIMEOUTS1, 3)
    coach.show_timeouts(e)
    kickoff_setup(e)
    redraw_board(e)


def next_quarter(e):
    """0031:0B88: quarters 2 and 4 go on from the same spot, the other way."""
    new_period(e)
    flip_field(e.mem)
    swap_directions(e.mem)
    redraw_board(e)
    first_down_marker_at_line(e)


def second_half(e):
    """0031:0BA8."""
    mem = e.mem
    new_period(e)
    mem.set_w(TIMEOUTS2, 3)
    mem.set_w(TIMEOUTS1, 3)
    coach.show_timeouts(e)
    fv.set_offense(mem, 2 if mem.sw(KICKOFF_TEAM) == 1 else 1)
    swap_directions(mem)
    kickoff_setup(e)
    redraw_board(e)


def overtime_toss(e):
    """0031:0AB4: one draw; the winner receives."""
    mem = e.mem
    new_period(e)
    mem.set_w(TIMEOUTS2, 3)
    mem.set_w(TIMEOUTS1, 3)
    coach.show_timeouts(e)
    if e.rng.random_n(2) != 0:                           # RNG 0031:0AD8
        team, d, text = 1, mem.sw(SIDE2), b'Visiting team wins the toss.'
    else:
        team, d, text = 2, mem.sw(SIDE1), b'Home team wins the toss.'
    fv.set_offense(mem, team)
    sp.set_dirs(mem, team, d)
    sp._sound(mem, 0x370, 6)                            # 130A:0821
    coach.message(e, text)
    gametime.delay(mem, e.clock, 0x28)
    kickoff_setup(e)
    redraw_board(e)


def end_break(mem):
    """0031:0C84."""
    if mem.sw(BREAK_PENDING) != 0:
        mem.set_w(BREAK_PENDING, 0)
        start_play_clock(mem)


def quarter_break(e):
    """0031:0C15."""
    mem = e.mem
    for a in (0x41B7, 0x41B9, 0x41BB, 0x41BD):
        mem.set_w(a, 0)
    stop_play_clock(mem)
    mem.set_w(BREAK_PENDING, 1)
    mem.set_w(IN_BREAK, 1)
    between_quarters(e)
    mem.set_w(IN_BREAK, 0)
    end_break(mem)


def end_of_quarter(e):
    """0031:09F7."""
    mem = e.mem
    coach.message(e, b'End of quarter, press any key to continue')
    if mem.sw(COACH1) == 1 or mem.sw(COACH2) == 1:
        raise NotPorted('end of quarter: waiting for a key (human coach)')
    q = mem.sw(QUARTER)
    gametime.delay(mem, e.clock, 0x32 if q in (2, 4) else 0x1E)
    fv.clear_play_window(mem, e.screen)


# ================================================================== between quarters (ov0)

def save_lineups(mem):
    """ov0 1A6D:52D9: each team's 34 starting places and its 10 special-teams players
    (low bytes), kept at DS:8559 / 8585."""
    for team, save, special in ((TEAM1, LINEUP_SAVE1, SPECIAL_TEAMS),
                                (TEAM2, LINEUP_SAVE2, SPECIAL_TEAMS + 0x14)):
        p = save
        for k in range(0x22):
            mem.set_b(p, mem.ub(team + 0x2E1 + k))
            p += 1
        for k in range(0xA):
            mem.set_b(p, mem.ub(special + 2 * k))
            p += 1


def between_quarters(e):
    """ov0 1A6D:500A: injured players come back (with the coach level held at Normal);
    a human coach gets the roster screen; before the first snap of the game the starting
    lineups are kept."""
    _overlays.enter(e.mem, 0)                  # the thunk to ov0
    mem = e.mem
    adv1, adv2 = mem.sw(ADVANCED1), mem.sw(ADVANCED2)
    mem.set_w(ADVANCED2, 0)
    mem.set_w(ADVANCED1, 0)
    after.injury_returns(e)
    mem.set_w(0x68F3, 0)
    mem.set_w(0x68F5, 0)
    mem.set_w(BREAK_PENDING, 1)
    mem.set_w(BREAK_DONE, 0)
    if mem.sw(COACH1) == 1 or mem.sw(COACH2) == 1:
        raise NotPorted('between quarters: the roster screen of a human coach')
    gametime.delay(mem, e.clock, 0x1E)
    mem.set_w(BREAK_DONE, 1)
    if mem.sw(QUARTER) == 1 and gametime.clock_left_sec(mem) >= 0x384:
        save_lineups(mem)
    mem.set_w(ADVANCED1, adv1)
    mem.set_w(ADVANCED2, adv2)


# ================================================================== the statistics screen (ov7)

def _st32(x):
    return sf.st32(x)[0]


def team_stats_column(e, team):
    """ov7 1E02:03EB: one team's column of the statistics screen."""
    mem, scr = e.mem, e.screen
    color = rp.arrow_side(mem, team)
    if team == 1:
        st, col = STATS_TEAM1, 0x43
    else:
        st, col = STATS_TEAM2, 0x33
    w = lambda k: mem.sw(st + k)                        # noqa: E731
    first_downs = to_int16(w(0) + w(2) + w(4))
    passes = to_int16(w(0xE) + w(0x16))
    pass_yards = to_int16(w(0x14) - w(0x18))
    plays = to_int16(w(0xA) + passes)
    yards = to_int16(w(0xC) + pass_yards)
    K = lambda a: mem.ul(a) | mem.ul(a + 4) << 32      # noqa: E731
    pct = _st32(K(0x49D3))
    if w(8) > 0:
        pct = _st32(sf.mul(sf.div(sf.i2d(w(8)), sf.i2d(w(6))), K(0x49DB)))
    per_play = _st32(K(0x49E3))
    if plays > 0:
        per_play = _st32(sf.div(sf.i2d(yards), sf.i2d(plays)))
    per_rush = _st32(K(0x49EB))
    if w(0xA) > 0:
        per_rush = _st32(sf.div(sf.i2d(w(0xC)), sf.i2d(w(0xA))))
    per_pass = _st32(K(0x49F3))
    if passes > 0:
        per_pass = _st32(sf.div(sf.i2d(pass_yards), sf.i2d(passes)))
    per_punt = _st32(K(0x49FB))
    if w(0x1A) > 0:
        per_punt = _st32(sf.div(sf.i2d(w(0x1C)), sf.i2d(w(0x1A))))
    t = w(0x28)
    mins, secs = fv.div(t, 0x3C), to_int16(t - fv.div(t, 0x3C) * 0x3C)
    buf = mem.ul(SPRINTF_BUF)

    def out(text, row, right=0xB):
        mem.far_set_cstr(buf, text)
        scr.print_at(text, row, to_int16(col + right - len(text)))

    if mem.sw(STATS_LOG) == 1 and team == 1:
        scr.set_color(7)
        text = sprintf(b'Game %1d of %1d', mem.sw(SEASON_GAME) + 1, mem.sw(SEASON_GAMES))
        mem.far_set_cstr(buf, text)
        scr.print_at(text, 1, 0x23)
    scr.set_color(color + 8)
    name = rp.team_name(mem, team)
    scr.print_at(name, 1, to_int16(col + 0xB - len(name)))
    scr.set_color(color)
    ld = sf.ld32
    out(sprintf(b'%1d', first_downs), 3)
    out(sprintf(b'%1d - %1d - %1d', w(0), w(2), w(4)), 4)
    out(sprintf(b'%1d - %1d - %1.1f%%', w(8), w(6), ld(pct)), 5, 0xC)
    out(sprintf(b'%02d:%02d', mins, secs), 6)
    out(sprintf(b'%1d', yards), 8)
    out(sprintf(b'%1d - %1.1f', plays, ld(per_play)), 9)
    out(sprintf(b'%1d', w(0xC)), 0xA)
    out(sprintf(b'%1d - %1.1f', w(0xA), ld(per_rush)), 0xB)
    out(sprintf(b'%1d', pass_yards), 0xC)
    out(sprintf(b'%1d - %1d - %1d', w(0xE), w(0x10), w(0x12)), 0xD)
    out(sprintf(b'%1.1f', ld(per_pass)), 0xE)
    out(sprintf(b'%1d - %1d', w(0x16), w(0x18)), 0xF)
    out(sprintf(b'%1d - %1.1f', w(0x1A), ld(per_punt)), 0x11)
    out(sprintf(b'%1d', w(0x1E)), 0x12)
    out(sprintf(b'%1d - %1d', w(0x20), w(0x22)), 0x13)
    out(sprintf(b'%1d - %1d', w(0x24), w(0x26)), 0x14)


def stats_screen(e):
    """ov7 1E02:0004: the first page of the statistics (both teams) over the field; a
    computer-only game shows it for 18 seconds (fast mode off) and goes on."""
    _overlays.enter(e.mem, 7)                  # the thunk to ov7
    mem, scr = e.mem, e.screen
    scr.set_color(5)
    coach.clear_message(e)
    save = mem.malloc(0xFA0)                            # the screen under it (1529:0000)
    shot = mem.malloc(STATS_ROWS * STATS_COLS * 2 + 3)  # screen file J (130A:0AB0)
    mem.set_l(LAST_SCREEN, shot)
    team_stats_column(e, 2)
    team_stats_column(e, 1)
    coach.message(e, b'Use PgUp and PgDn for additional stats, any other key to continue')
    if mem.sw(COACH1) == 1 or mem.sw(COACH2) == 1:
        raise NotPorted('statistics screen: waiting for a key (human coach)')
    fast = mem.sw(OPT_FAST)
    mem.set_w(OPT_FAST, 0)
    gametime.delay(mem, e.clock, 180)
    mem.set_w(OPT_FAST, fast)
    # no key waiting: 1582:0007 and 158D:0009 give -1, which leaves the screen
    coach.clear_message(e)
    mem.free(shot)
    mem.free(save)


def _key_check(e):
    """0031:0240 / 02D4: a key waiting (Alt-S saves the game); none in these games."""


# ================================================================== play_quarter and play_game

def run_snap(e):
    """010E:0000: the snap, its statistics and what follows it."""
    mem = e.mem
    rp.run_play(e)
    if mem.sw(UNDO) == 0:
        stats.stats_update(e)
        after.after_play(e)
    elif mem.sw(SITUATION) not in (4, 5):
        raise NotPorted('an undone play replayed (ov7 1A09:2033)')
    mem.set_w(IN_PLAY, 1)


def play_quarter(e):
    """0031:07FD."""
    mem = e.mem
    sw = mem.sw
    mem.set_w(QUARTER_OVER, 0)
    while True:
        if gametime.clock_left_sec(mem) <= 0 and sw(SITUATION) != 4:
            break
        coach.reset_play_clock(e)
        fv.clear_play_window(mem, e.screen)
        _gotoxy(e, 24, 0xF)
        coach.select_plays(e)
        while sw(QUIT) != 0 or sw(GAME_OVER) != 0:
            mem.set_w(QUIT, 0)
            if sw(GAME_OVER) != 0:
                mem.set_w(GAME_OVER, 0)
                if sw(QUARTER) >= 5:
                    if sw(SUDDEN_DEATH) != 0 and (not _tied(mem) or gametime.clock_left_sec(mem) == 0):
                        break
                elif sw(QUARTER) == 4 and gametime.clock_left_sec(mem) == 0:
                    break
            coach.select_plays(e)
        if sw(GAME_OVER2) != 0:
            raise NotPorted('the game was ended from the keyboard')
        end_break(mem)
        coach.close_all_windows(e)
        if sw(UNDO) == 0:
            if gametime.clock_left_sec(mem) == 0 and sw(SITUATION) != 4:
                break
            if sw(SUDDEN_DEATH) != 0:
                if sw(QUARTER) < 5 or not _tied(mem):
                    return
        crowd(e)
        _gotoxy(e, 24, 0xF)
        run_snap(e)
        if sw(GAME_OVER2) != 0:
            raise NotPorted('the game was ended from the keyboard')
        if sw(SITUATION) in (1, 5):
            fv.clear_down_box(mem, e.screen)
        else:
            fv.show_down_and_distance(mem, e.screen)
        clock_runoff(e)
        if sw(OPT_FAST) != 0:
            gametime.delay(mem, e.clock, 0x14)
        sp.score_cleared(e)
        if sw(SUDDEN_DEATH) != 0:
            if sw(QUARTER) < 5 or not _tied(mem):
                return
    q = sw(QUARTER)
    if q < 4 or (q == 4 and _tied(mem)):
        mem.set_w(QUARTER_OVER, 1)


def _pre_quarter(e):
    """0031:0060-0170: the setup of the quarter play_game is at; False when no quarter is
    played (overtime with the score not tied)."""
    mem = e.mem
    sw = mem.sw
    q = sw(QUARTER)
    if q == 1:
        first_quarter(e)
        quarter_break(e)
    elif q == 2 or q == 4:
        next_quarter(e)
    elif q == 3:
        quarter_break(e)
    elif q == 5 and _tied(mem):
        coach.message(e, b'SUDDEN DEATH !!!')
        fast = sw(OPT_FAST)
        mem.set_w(OPT_FAST, 0)
        gametime.delay(mem, e.clock, 40)
        mem.set_w(OPT_FAST, fast)
        quarter_break(e)
        mem.set_w(SUDDEN_DEATH, 1)
    else:
        return False
    return True


def _post_quarter(e):
    """0031:0185-0308: after a quarter (or a skipped overtime): the statistics screen and
    the second half or overtime after quarters 2 and 4, "End of quarter" after 1 and 3;
    then the next quarter."""
    mem = e.mem
    sw = mem.sw
    if sw(GAME_OVER2) != 0:
        raise NotPorted('the game was ended from the keyboard')
    q = sw(QUARTER)
    if q in (2, 4):
        mem.set_w(QUARTER, q + 1)
        if sw(HIDE1) == 0 and sw(HIDE2) == 0:
            stats_screen(e)
            if sw(QUARTER) == 3:
                second_half(e)
            elif _tied(mem):
                overtime_column(mem)
                overtime_toss(e)
            _key_check(e)
        elif sw(QUARTER) == 3:
            second_half(e)
        elif _tied(mem):
            overtime_column(mem)
            overtime_toss(e)
        mem.set_w(QUARTER, sw(QUARTER) - 1)
        reset_coach_memory(mem)
    elif sw(SUDDEN_DEATH) != 0 and q == 5:
        if sw(HIDE1) == 0 and sw(HIDE2) == 0:
            stats_screen(e)
            _key_check(e)
    elif q in (1, 3):
        end_of_quarter(e)
    mem.set_w(QUARTER, sw(QUARTER) + 1)


def game_start(e):
    """0031:000F-007D: the game set up, up to the first quarter's play_quarter."""
    mem = e.mem
    if mem.sw(RESUME) != 0:
        raise NotPorted('a loaded game continued (DS:4FB5)')
    game_setup(e)
    clear_team_stats(mem, STATS_TEAM2)
    clear_team_stats(mem, STATS_TEAM1)
    reset_coach_memory(mem)
    mem.set_w(QUARTER, 1)
    _pre_quarter(e)


def game_between(e):
    """From the return of play_quarter to the next play_quarter call (True) or to the
    end of the game at 0031:0458 (False)."""
    mem = e.mem
    mem.set_w(LAST_QUARTER, mem.sw(QUARTER))
    while True:
        _post_quarter(e)
        if mem.sw(QUARTER) > 5:
            game_end(e)
            return False
        if _pre_quarter(e):
            return True


def game_end(e):
    """0031:030F-0458: "Another game?"; the computers answer yes."""
    mem = e.mem
    sw = mem.sw
    mem.set_w(QUARTER, sw(LAST_QUARTER))
    mem.set_w(PLAY_CALL, 0)
    mem.set_w(IN_PLAY, 1)
    if sw(SEASON) != 0:
        coach.message(e, b'Another Season.nfl Game (y/n)?')
    else:
        coach.message(e, b'Another Game (y/n)?')
    if sw(COACH1) != 2 or sw(COACH2) != 2:
        raise NotPorted('"Another game": waiting for a key (human coach)')
    # the computers wait CFG_DELAY x 180 (60 / 120 in fast mode) polls of the keyboard
    # for a key, then answer yes (130A:07F9 is a tone)
    mem.set_w(ANOTHER_GAME, 1)


def play_game(e):
    """0031:000F up to the STATS.LOG writer (0031:0458), where DS:3C62 (another game) is
    set as the original leaves it."""
    game_start(e)
    while True:
        _checkpoint(e, 'quarter')
        play_quarter(e)
        _checkpoint(e, 'quarter_end')
        if not game_between(e):
            break
    _checkpoint(e, 'end')
