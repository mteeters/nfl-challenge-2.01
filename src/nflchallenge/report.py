"""One snap and its report (root segment 010E): run_play and the run / pass reports.

    run_play           010E:0000   the clock before the snap, the pre-snap picture, the
                                   play by play call, the pauses after it
    report_run         010E:03F9   a run: resolve it, move the ball, print it, then
                                   touchdown / safety / penalty / next down
    report_pass        010E:07A9   the same for a pass (incl. the interception return)
    report_incomplete  010E:0EE4
    report_fumble      010E:0FA7   fumbles and their returns, up to two more
    goal_line_cross    010E:1265   touchdown / safety and the yards to show
    do_snap            010E:1749   resolve_play and the copies of its results; the clock
    next_down          010E:341D   / first_down_check 010E:342F, touchback 010E:3591
    text helpers       010E:13E7 1427 150B 1535 1587 15C1 1613

The statistics update (010E:19DA) is in nflchallenge.stats, the special plays (punts,
kicks, conversions, kneel-downs, spikes, safeties, touchdowns, penalties) in
nflchallenge.specials. The injury and substitution step after the play (010E:32C3)
belongs to step 3.8.
"""
from . import gametime, fieldview as fv, play, situation
from .field import team_dir, yards_to_gain, yards_to_goal
from .lineup import DEF_PLAY_INDEX, OFF_PLAY_INDEX
from .loaders import PLAY_COUNT, PLAY_DIR, PLAYBOOK, TEAM1, TEAM2
from .rng import to_int16
from .screen import fmt_buffer, itoa, msg

# ---- game state
QUARTER, OFFENSE, DEFENSE = 0x57EA, 0x57EC, 0x57EE
DOWN, LINE_TO_GAIN, BALL_ON = 0x672F, 0x6731, 0x6733
SITUATION = 0x688F
COACH_TEAM1, COACH_TEAM2 = 0x83CB, 0x83FC
CLOCK_MIN, CLOCK_SEC, CLOCK_RUNNING = 0x6719, 0x6717, 0x66FF
PLAY_CALL, NEXT_PLAY_CALL = 0x3CA4, 0x5BE4
UNDO = 0x41C1
GRAPHICS_ON = 0x41A7
SHOW_PLAY_NAMES = 0x3CA2
SHOW_PLAYER_NAMES = 0x41C5
EDIT_RESULTS = 0x41CB
IN_PLAY = 0x41B5              # 0 while a snap is being run
OFF_PLAY, DEF_PLAY = 0x8431, 0x8465
KICK_TIME = 0x5C24

# the picture before the snap (statistics, undo)
PRE_SNAP = 0x5BE8             # quarter, situation, play call, offense, defense, direction,
PRE_OFFENSE = 0x5BEE          # ball_on, line to gain, down, clock min, clock sec, offense
# results of the snap, copied by do_snap
R_PLAY_KIND, R_PASS_RESULT, R_SNAP_FUMBLE, R_PENALTY, R_TURNOVER = 0x3CB0, 0x3CAE, 0x3CB4, 0x3CB2, 0x3CB6
PENALTY_PENDING = 0x3CBC
YARDS = 0x5C6C                # yards resolve_play returned
INJURY, INJURY_SLOT, INJURY_TYPE, INJURY_LENGTH = 0x5C56, 0x5C58, 0x5C5A, 0x5C5C
PEN_FLAG, PEN_SPOT = 0x5C5E, 0x5C60
CARRIER, TACKLER, RECOVERER = 0x5C1E, 0x5C20, 0x5C22
TENTHS, RUSH_TIME, CATCH_DEPTH, AFTER_CATCH, OUT_OF_BOUNDS = 0x5C62, 0x5C64, 0x5C66, 0x5C68, 0x5C6A
WAS_OOB = 0x5C76
INJURED, INJ_SLOT, INJ_TYPE, INJ_LENGTH = 0x5C6E, 0x5C70, 0x5C72, 0x5C74
PEN_SPOT_YARDS, PEN_BALL_ON, PEN_DIR = 0x5C2C, 0x5C2E, 0x5C30
STOP_CLOCK = 0x5C3C
ANIMATE = 0x5C78
YARDS_SHOWN, ANIM_SPOT = 0x5C26, 0x5C28
IS_TOUCHDOWN, IS_SAFETY, IS_TOUCHBACK = 0x5C32, 0x5C34, 0x5C36
POSSESSION_CHANGED, GAIN_FOR_MEASURE = 0x5C38, 0x5C3A
END_SPOT = 0x5CB8             # the ball's position after the gain (0-100 from the own goal)
FD_ROLL = 0x5CB6              # the measurement draw of first_down_check
OFF_NAME_ID, DEF_NAME_ID = 0x6787, 0x6789
OFF_NAME, DEF_NAME = 0x5C7A, 0x5C7E      # far pointers to the play names
# per-play statistics flags (cleared by run_play, read by stats_update)
STAT_FLAGS = (0x3CDC, 0x3CDE, 0x3CC0, 0x3CE0, 0x3CE2, 0x3CC2, 0x3CC4, 0x3CC6, 0x3CE4, 0x3CE6,
              0x3CE8, 0x3CEA, 0x3CEC, 0x3CC8, 0x3CCA, 0x3CCC, 0x3CCE, 0x3CD0, 0x3CEE, 0x3CF0,
              0x3CF2, 0x3CF4, 0x3CD2, 0x3CD4, 0x3CD6, 0x3CD8, 0x3CDA)
RUSH, RUSH_YARDS = 0x3CC2, 0x3CC4
PASS_ATT, COMPLETION, INTERCEPTION, PASS_YARDS = 0x3CC6, 0x3CE4, 0x3CE6, 0x3CE8
SACK, SACK_YARDS = 0x3CEA, 0x3CEC
INT_RETURN_YARDS = 0x3CCC
FUMBLE_OFF, FUMBLE_LOST_OFF, FUMBLE_DEF, FUMBLE_LOST_DEF = 0x3CEE, 0x3CF0, 0x3CF2, 0x3CF4
# player slots of the play for the statistics
SLOT_RUSHER, SLOT_PASSER, SLOT_TEAM_OFF, SLOT_TEAM_DEF = 0x5C48, 0x5C4A, 0x5C4C, 0x5C4E
SLOT_RECEIVER, SLOT_SACKER, SLOT_INTERCEPTOR = 0x5C50, 0x5C52, 0x5C54
SLOT_A, SLOT_B, SLOT_C = 0x5C42, 0x5C44, 0x5C46
# the player text of 010E:1613
PL_NUMBER, PL_POS, PL_NAME = 0x5C82, 0x5C86, 0x5C8E
PL_INDEX, PL_POSCODE = 0x5C8C, 0x5C8A
PL_NUMBER_P, PL_POS_P, PL_NAME_P = 0x3CF6, 0x3CFA, 0x3CFE    # far pointers to those
POS_NAMES = 0x4300
TEAM_NAME1, TEAM_NAME2 = 0x83CF, 0x8400
FONT_SIDE = 0x44F8
LAST_ARROW_TEAM = 0x3D02
SCOUT1, SCOUT2 = 0x6AF1, 0x6B12
SCOUT_DOWN = 0x68FB
SCOUT_HUMAN = 0x44A4
OFF_TENDENCIES, DEF_TENDENCIES = 0x68FC, 0x6A37
OFF_TEND_N, DEF_TEND_N = 0x6AED, 0x6AEF


class NotPorted(NotImplementedError):
    """A path of the original this step does not cover yet."""


def _s(mem, a):
    return mem.sw(a)


# ================================================================== run_play

def run_play(e):
    """010E:0000, up to the statistics update (010E:03CD)."""
    mem, scr = e.mem, e.screen
    w = mem.set_w
    w(IN_PLAY, 0)
    scr.set_color(2)
    w(PLAY_CALL, mem.sw(NEXT_PLAY_CALL))
    if mem.sw(SITUATION) == 2 and mem.sw(UNDO) == 0:
        pc = mem.sw(gametime.PLAY_CLOCK)
        runoff = 0
        mode = situation.clock_mode(mem)
        if mem.sw(CLOCK_RUNNING) != 0:
            if pc > 0x1B:
                runoff = 3
            off = mem.sw(OFFENSE)
            if (off == 1 and mem.sw(COACH_TEAM1) == 2) or (off == 2 and mem.sw(COACH_TEAM2) == 2):
                if mode == 3 and pc > 0x18:
                    runoff = to_int16(pc - 0x18)
                elif mode == 0 and pc > 0xD:
                    runoff = to_int16(pc - 0xD)
                elif mode == 2 and pc > 4:
                    runoff = to_int16(pc - 4)
            gametime.run_clock(mem, scr, runoff)
    call = mem.sw(PLAY_CALL)
    if call <= 0x15:
        if mem.sw(UNDO) == 0:
            for k, v in enumerate((mem.sw(QUARTER), mem.sw(SITUATION), call, mem.sw(OFFENSE),
                                   mem.sw(DEFENSE), team_dir(mem, mem.sw(OFFENSE)),
                                   mem.sw(BALL_ON), mem.sw(LINE_TO_GAIN), mem.sw(DOWN),
                                   mem.sw(CLOCK_MIN), mem.sw(CLOCK_SEC))):
                w(PRE_SNAP + 2 * k, v)
            w(0x3CA6, 0)
            w(0x5BFE, mem.sw(OFFENSE))
            if mem.sw(SITUATION) != 1:
                w(0x3CB8, 1)
        for a in (IS_TOUCHDOWN, IS_SAFETY, IS_TOUCHBACK, POSSESSION_CHANGED, GAIN_FOR_MEASURE, 0x3CAA):
            w(a, 0)
        w(0x5C04, mem.sw(OFFENSE))
        if call < 0x14 and mem.sw(UNDO) == 0:
            w(CLOCK_RUNNING, 1)
    for a in STAT_FLAGS:
        w(a, 0)
    w(SLOT_TEAM_OFF, mem.sw(OFFENSE))
    w(SLOT_TEAM_DEF, mem.sw(DEFENSE))
    for a in (SLOT_RUSHER, SLOT_PASSER, SLOT_RECEIVER, SLOT_SACKER, SLOT_INTERCEPTOR,
              SLOT_A, SLOT_B, SLOT_C):
        w(a, -1)
    w(PENALTY_PENDING, 0)
    w(INJURED, 0)
    w(STOP_CLOCK, 0)
    w(ANIMATE, 0)
    handle_key(mem, scr)
    from . import specials
    if call in (1, 2):
        if mem.sw(UNDO) == 0:
            scout_update(mem)
        w(ANIMATE, 1)
        set_arrow_font(mem, arrow_side(mem, mem.sw(OFFENSE)))
        if call == 1:
            report_run(e)
        else:
            report_pass(e)
        gametime.delay(mem, e.clock, 0x14)
    elif call in (3, 5, 6, 10, 12, 17, 18, 19, 20, 21):
        if call not in specials.HANDLERS:
            raise NotPorted('play call %d' % call)
        specials.HANDLERS[call](e)
    if mem.sw(STOP_CLOCK) != 0:
        w(CLOCK_RUNNING, 0)
    handle_key(mem, scr)
    gametime.delay(mem, e.clock, 0x14)
    handle_key(mem, scr)
    gametime.delay(mem, e.clock, 0x14)
    handle_key(mem, scr)
    fv.clear_play_window(mem, scr)


def handle_key(mem, screen):
    """158D:0009 + 0E39:094B with no key waiting (the simulation has no keyboard): the
    shift state (0) and the message pointer the key handler keeps."""
    mem.set_w(0x68F1, 0)
    screen.set_color(5)
    mem.set_l(0x68E5, mem.ds_ptr(0x05E6))


def arrow_side(mem, team):
    """010E:33E8: 2 when the team is the one DS:3D02 names, else 4."""
    if (team == 1 and mem.sw(LAST_ARROW_TEAM) == 1) or (team == 2 and mem.sw(LAST_ARROW_TEAM) == 2):
        return 2
    return 4


def _shift_images(mem, rec, left):
    """130A:0DEF / 0E43: shift every byte of an image (width x height at a far pointer)."""
    n = to_int16(mem.sw(rec) * mem.sw(rec + 2))
    ptr = mem.ul(rec + 4)
    for i in range(max(n, 0)):
        v = mem.far_ub(ptr, i)
        mem.far_set_b(ptr, i, (v >> 1) if left else (v * 2))


def set_arrow_font(mem, side):
    """130A:0CAF: point the field's arrow characters the offense's way (image bits)."""
    if side == mem.sw(FONT_SIDE):
        return
    if side == 2:
        _shift_set(mem, 0, True)
        _shift_set(mem, 0x51, False)
    else:
        _shift_set(mem, 0, False)
        _shift_set(mem, 0x51, True)
    mem.set_w(FONT_SIDE, side)


def _shift_set(mem, a0, right):
    """130A:0CFD (right=True: >> 1) / 130A:0D76 (<< 1)."""
    first = 0xA442 if a0 != 0 else 0xA43A
    _shift_images(mem, first, right)
    rec = 0xA660 + a0 * 8
    for _ in range(a0, a0 + 0x51):
        _shift_images(mem, rec, right)
        rec += 8


# ================================================================== the play records

def copy_play(mem, dest, index):
    """1295:0001: playbook entry index -> the 52-byte play record at dest (an index
    outside the playbook prints an error and waits for a key)."""
    if index < 0 or index >= mem.sw(PLAY_COUNT):
        raise NotPorted('copy_play: index %d outside the playbook' % index)
    src = PLAYBOOK + to_int16(index * 0x34)
    for k in range(8 + 0xB * 4):
        mem.set_b(dest + k, mem.ub(src + k))


def play_name_id(mem, index):
    """1295:02C8: the play directory's word 4, or -1."""
    if index < 0 or index >= mem.sw(PLAY_COUNT):
        return -1
    return mem.sw(PLAY_DIR + index * 0xC + 4)


def play_name_ptr(mem, index):
    """1295:023E: far pointer to the play's name ("Name not found" outside the playbook)."""
    if index < 0 or index >= mem.sw(PLAY_COUNT):
        raise NotPorted('play name outside the playbook')
    return mem.ul(PLAY_DIR + index * 0xC + 8)


def play_type(mem, index):
    """1295:030A: the playbook entry's byte 7, or -1."""
    if index < 0 or index >= mem.sw(PLAY_COUNT):
        return -1
    return mem.sb(PLAYBOOK + to_int16(index * 0x34) + 7)


def _load_plays(mem, def_offset):
    copy_play(mem, OFF_PLAY, mem.sw(OFF_PLAY_INDEX))
    copy_play(mem, DEF_PLAY, mem.sw(DEF_PLAY_INDEX) + def_offset)
    mem.set_w(OFF_NAME_ID, play_name_id(mem, mem.sw(OFF_PLAY_INDEX)))
    mem.set_w(DEF_NAME_ID, play_name_id(mem, mem.sw(DEF_PLAY_INDEX) + def_offset))
    mem.set_l(OFF_NAME, play_name_ptr(mem, mem.sw(OFF_PLAY_INDEX)))
    mem.set_l(DEF_NAME, play_name_ptr(mem, mem.sw(DEF_PLAY_INDEX) + def_offset))


# ================================================================== scouting

def _bump(mem, addr, n):
    """0FAC:1A67: a tendency counter += n, kept within 0..8."""
    v = to_int16(mem.sb(addr) + n)
    mem.set_b(addr, v)
    if mem.sb(addr) > 8:
        mem.set_b(addr, 8)
    if mem.sb(addr) < 0:
        mem.set_b(addr, 0)


def _tendency_index(mem, index, which):
    """0FAC:1AA6: the row of the tendency table whose first byte is the play index."""
    if which == 0x63:
        p, n = OFF_TENDENCIES, mem.sw(OFF_TEND_N)
    else:
        p, n = DEF_TENDENCIES, mem.sw(DEF_TEND_N)
    for k in range(n):
        if mem.sb(p) == index:
            return k
        p += 7
    return 0


def scout_update(mem):
    """0FAC:1768: what each side has seen the other call (downs 1-3)."""
    down = mem.sw(DOWN)
    if down == 4:
        return
    own, opp = (SCOUT1, SCOUT2) if mem.sw(OFFENSE) == 1 else (SCOUT2, SCOUT1)
    k = 0 if down < 3 else 1
    own_row = own + 3 + k * 0xF
    opp_row = opp + 3 + k * 0xF
    mem.set_b(SCOUT_DOWN, down)
    if mem.sw(SCOUT_HUMAN) == 0:
        t = play_type(mem, mem.sw(DEF_PLAY_INDEX) + 1)
        t = to_int16(t - 3) if t > 3 else 0
        if t > 1:
            n, flag = t, 1
        else:
            n, flag = -1, 0
        _bump(mem, opp_row + 8, n)
        mem.set_b(opp + 1, flag)
        return
    row = OFF_TENDENCIES + _tendency_index(mem, mem.sw(OFF_PLAY_INDEX), 0x63) * 7
    kind = mem.sb(row + 1)
    if kind < 3:
        a, b = 2, -1
        _bump(mem, own_row + 1, 2 if kind == 1 else -1)
    else:
        a, b = -1, 2
        _bump(mem, own_row + 3, 2 if kind == 6 else -1)
    _bump(mem, own_row, a)
    _bump(mem, own_row + 2, b)
    mem.set_b(own, kind)
    row = DEF_TENDENCIES + _tendency_index(mem, mem.sw(DEF_PLAY_INDEX), 0x64) * 7
    kind = mem.sb(row + 1)
    blitz = mem.sb(row + 4)
    t = mem.sb(row + 5)
    if t > 1:
        n, flag = t, 1
    else:
        n, flag = -1, 0
    _bump(mem, opp_row + 8, n)
    mem.set_b(opp + 1, flag)
    if kind < 2:
        n, flag = -1, 0
    else:
        n, flag = 2, 1
    _bump(mem, opp_row + 9, n)
    mem.set_b(opp + 2, flag)
    _bump(mem, opp_row + 0xA, 2 if blitz >= 1 else -1)


# ================================================================== snap

def do_snap(e, kind):
    """010E:1749: resolve_play, then the copies of its results, the injury, the penalty
    spot, and the clock (kickoffs inside the last two minutes of a half take no time)."""
    mem = e.mem
    w = mem.set_w
    y = play.resolve_play(mem, e.rng, kind, (R_PLAY_KIND, R_PASS_RESULT, R_SNAP_FUMBLE,
                                             R_PENALTY, R_TURNOVER))
    w(INJURY_SLOT, mem.sw(play.INJURED_SLOT))
    w(INJURY_TYPE, mem.sw(play.INJURY_TYPE))
    w(INJURY_LENGTH, mem.sw(play.INJURY_LENGTH))
    w(INJURY, mem.sw(play.INJURY))
    w(PEN_SPOT, mem.sw(play.PENALTY_SPOT_YARDS))
    w(PEN_FLAG, mem.sw(play.PENALTY_FLAG))
    w(CARRIER, mem.sw(play.BALL_CARRIER))
    w(TACKLER, mem.sw(play.TACKLER))
    w(RECOVERER, mem.sw(play.RECOVERED_BY))
    w(TENTHS, mem.sw(play.PLAY_TENTHS))
    w(RUSH_TIME, mem.sw(play.PASS_RUSH_TIME))
    w(CATCH_DEPTH, mem.sw(play.CATCH_DEPTH))
    w(AFTER_CATCH, mem.sw(play.YARDS_AFTER_CATCH))
    w(OUT_OF_BOUNDS, mem.sw(play.OUT_OF_BOUNDS))
    w(WAS_OOB, mem.sw(OUT_OF_BOUNDS))
    if mem.sw(EDIT_RESULTS) != 0:
        raise NotPorted('the result editor (DS:41CB)')
    if mem.sw(INJURY) != 0:
        w(INJURED, 1)
        w(INJ_SLOT, mem.sw(INJURY_SLOT))
        w(INJ_TYPE, mem.sw(INJURY_TYPE))
        w(INJ_LENGTH, mem.sw(INJURY_LENGTH))
    if mem.sw(PEN_FLAG) != 0:
        w(PEN_SPOT_YARDS, mem.sw(PEN_SPOT))
        w(PEN_BALL_ON, mem.sw(BALL_ON))
        w(PEN_DIR, team_dir(mem, mem.sw(OFFENSE)))
    if mem.sw(UNDO) == 0:
        if mem.sw(SITUATION) != 1:
            gametime.run_clock(mem, e.screen, fv.div(mem.sw(TENTHS), 0xA))
        else:
            left = gametime.clock_left_sec(mem)
            q = mem.sw(QUARTER)
            if left < 0x78 and (q == 2 or q >= 4) and kind in (6, 0xC, 0xA):
                w(TENTHS, 0)
            w(KICK_TIME, to_int16(mem.sw(TENTHS) + mem.sw(KICK_TIME)))
    if mem.sw(WAS_OOB) != 0:
        w(STOP_CLOCK, 1)
    return y


def goal_line_cross(e, yards):
    """010E:1265: past the goal line ahead a touchdown, behind the own goal a safety;
    sets yards_shown and anim_spot. Returns (touchdown, safety)."""
    mem = e.mem
    w = mem.set_w
    spot = to_int16(0x64 - yards_to_goal(mem) + yards)
    w(END_SPOT, spot)
    td = sf = 0
    if spot > 0x64:
        td = 1
        shown = to_int16(yards - to_int16(spot - 0x64))
        w(YARDS_SHOWN, shown)
        w(ANIM_SPOT, to_int16(e.rng.random_n(4) + shown + 2))  # RNG 010E:12B5
        if shown == 0:
            w(YARDS_SHOWN, 1)
    elif spot < 0:
        sf = 1
        shown = to_int16(yards - spot)
        w(YARDS_SHOWN, shown)
        w(ANIM_SPOT, to_int16(shown - e.rng.random_n(4) - 2))  # RNG 010E:12FE
        if shown == 0:
            w(YARDS_SHOWN, -1)
    else:
        w(YARDS_SHOWN, yards)
        w(ANIM_SPOT, yards)
    return td, sf


# ================================================================== text

def team_name(mem, team):
    """12CA:0042."""
    return mem.cstr(TEAM_NAME1 if team == 1 else TEAM_NAME2)


def player_text(mem, slot, team):
    """010E:1613: the number, position and name of the player in a lineup slot (0-21)
    into DS:5C82 / 5C86 / 5C8E."""
    mem.set_b(PL_POS, 0)
    mem.set_b(PL_NUMBER, 0)
    mem.set_b(PL_NAME, 0)
    mem.set_w(PL_INDEX, -1)
    mem.set_w(PL_POSCODE, -1)
    if slot < 0 or slot > 0x15:
        return
    t = TEAM1 if team == 1 else TEAM2
    s = slot - 0xB if slot > 0xA else slot
    mem.set_w(PL_INDEX, mem.sb(t + 0x303 + s))
    p = t + 2 + to_int16(mem.sw(PL_INDEX) * 0xF)
    number = mem.sb(p)
    mem.set_w(PL_POSCODE, mem.sb(p + 1))
    mem.set_cstr(PL_POS, mem.far_cstr(mem.ul(POS_NAMES + to_int16(mem.sw(PL_POSCODE) * 4))))
    mem.set_cstr(PL_NUMBER, itoa(number))
    name = mem.far_cstr(mem.ul(p + 0xB))
    if len(name) > 0:
        mem.set_cstr(PL_NAME, name)


def _ptr_text(mem, addr):
    return mem.far_cstr(mem.ul(addr))


def say(e, text):
    msg(e.mem, e.screen, text)


def say_player(e, slot, team, first, last_fmt, mid_fmt_addr):
    """The "<first> #NN, POS Name<last>" pattern of the reports: the number with first,
    then the position (format at mid_fmt_addr) and the name with last_fmt - or the
    position alone with last_fmt when the player has no name."""
    mem = e.mem
    player_text(mem, slot, team)
    say(e, fmt_buffer(mem, first, _ptr_text(mem, PL_NUMBER_P)))
    if len(_ptr_text(mem, PL_NAME_P)) > 0:
        say(e, fmt_buffer(mem, mem.cstr(mid_fmt_addr), _ptr_text(mem, PL_POS_P)))
        say(e, fmt_buffer(mem, last_fmt, _ptr_text(mem, PL_NAME_P)))
    else:
        say(e, fmt_buffer(mem, last_fmt, _ptr_text(mem, PL_POS_P)))


def show_play_names(e):
    """010E:13E7: "<offense play> vs <defense play> /"."""
    mem = e.mem
    say(e, mem.far_cstr(mem.ul(OFF_NAME)))
    say(e, b' vs')
    say(e, mem.far_cstr(mem.ul(DEF_NAME)))
    say(e, mem.cstr(0x0396))


def tackled_by(e):
    """010E:1427."""
    mem = e.mem
    if mem.sw(SHOW_PLAYER_NAMES) == 0:
        return
    first = b'Tackled by #%s,' if mem.sw(WAS_OOB) == 0 else b'Pushed out of bounds by #%s,'
    say_player(e, mem.sw(TACKLER), mem.sw(DEFENSE), first, b'%s.', 0x03C5)


def recovered_by_team(e):
    """010E:150B."""
    say(e, fmt_buffer(e.mem, b'Recovered by the %s.', team_name(e.mem, e.mem.sw(OFFENSE))))


def gained(e, n):
    """010E:1535: "Gained" / "Lost" / "No Gain." and the yards."""
    if n > 0:
        say(e, b'Gained')
    elif n < 0:
        say(e, b'Lost')
    else:
        say(e, b'No Gain.')
    yards_text(e, n)


def yard_line_text(e):
    """010E:1587."""
    b = e.mem.sw(BALL_ON)
    if b > 0x32:
        b = to_int16(0x64 - b)
    say(e, fmt_buffer(e.mem, b'%d yardline.', b))


def yards_text(e, n):
    """010E:15C1: "N yards." / "1 yard." (nothing for 0)."""
    if n < 0:
        n = to_int16(-n)
    if n > 1:
        say(e, fmt_buffer(e.mem, b'%d yards.', n))
    elif n == 1:
        say(e, b'1 yard.')


# ================================================================== downs

def next_down(e):
    """010E:341D."""
    e.mem.set_w(DOWN, e.mem.sw(DOWN) + 1)
    first_down_check(e)


def first_down_check(e):
    """010E:342F: first down past the marker (on the marker: a measurement, 70% with a
    gain); fourth down; turnover on downs."""
    mem = e.mem
    fmt = b'First down %s.'
    mem.set_w(SITUATION, 2)
    need = yards_to_gain(mem)
    mem.set_w(FD_ROLL, e.rng.rand10000())                # RNG 010E:3455
    if need < 0 or (need == 0 and mem.sw(FD_ROLL) < 0x1B59 and mem.sw(GAIN_FOR_MEASURE) > 0):
        fv.first_down(mem, e.screen)
        say(e, fmt_buffer(mem, fmt, team_name(mem, mem.sw(OFFENSE))))
    if mem.sw(DOWN) == 4:
        mem.set_w(SITUATION, 3)
        need = yards_to_gain(mem)
        say(e, b'Fourth down,')
        if yards_to_goal(mem) < need:
            say(e, b'GOAL to go.')
        elif need == 0:
            say(e, b'INCHES to go.')
        else:
            say(e, fmt_buffer(mem, b'%d to go.', need))
    if mem.sw(DOWN) > 4:
        fv.change_possession(mem, e.screen)
        mem.set_w(STOP_CLOCK, 1)
        say(e, fmt_buffer(mem, fmt, team_name(mem, mem.sw(OFFENSE))))
        fv.first_down(mem, e.screen)


def touchback(e):
    """010E:3591: ball on the offense's 20, first down."""
    mem = e.mem
    gametime.delay(mem, e.clock, 0xA)
    mem.set_w(CLOCK_RUNNING, 0)
    mem.set_w(BALL_ON, fv.yards_from_own_goal(mem, 0x14))
    fv.erase_ball(mem, e.screen)
    fv.draw_ball(mem, e.screen)
    fv.first_down(mem, e.screen)
    fv.show_down_and_distance(mem, e.screen)
    mem.set_w(SITUATION, 2)


def after_report(e):
    """The end of both reports: penalty, touchdown, touchback, safety or next down."""


# ================================================================== reports

def _common_start(e, kind, def_offset):
    mem = e.mem
    _load_plays(mem, def_offset)
    if mem.sw(SHOW_PLAY_NAMES) != 0:
        show_play_names(e)
    mem.set_w(YARDS, do_snap(e, kind))
    mem.set_w(PENALTY_PENDING, mem.sw(R_PENALTY))
    if mem.sw(R_PLAY_KIND) == 0:
        mem.set_w(ANIMATE, 0)
    td, sf = goal_line_cross(e, mem.sw(YARDS))
    mem.set_w(IS_TOUCHDOWN, td)
    mem.set_w(IS_SAFETY, sf)
    handle_key(mem, e.screen)
    if (mem.sw(IS_TOUCHDOWN) != 0 or mem.sw(IS_SAFETY) != 0) and mem.sw(R_SNAP_FUMBLE) == 1:
        mem.set_w(R_SNAP_FUMBLE, 0)
        mem.set_w(R_TURNOVER, 0)
    if mem.sw(GRAPHICS_ON) != 0 and mem.sw(ANIMATE) != 0:
        raise NotPorted('the play animation (graphics on)')
    return 0x1770


def report_run(e):
    """010E:03F9."""
    mem = e.mem
    w = mem.set_w
    wait = _common_start(e, 1, 0)
    if mem.sw(R_PLAY_KIND) > 0:
        say(e, b'Run...')
        fv.move_ball(mem, e.clock, e.screen, mem.sw(ANIM_SPOT), mem.sw(BALL_ON), wait)
    kind = mem.sw(R_PLAY_KIND)
    if kind == 2:
        say(e, b'Fumble on handoff,' if mem.sw(R_SNAP_FUMBLE) == 2 else b'Fumble on snap,')
        recovered_by_team(e)
        gained(e, mem.sw(YARDS_SHOWN))
        w(FUMBLE_OFF, 1)
    elif kind == 1:
        gained(e, mem.sw(YARDS_SHOWN))
        if mem.sw(SHOW_PLAYER_NAMES) != 0:
            say_player(e, mem.sw(CARRIER), mem.sw(OFFENSE), b'Carried by #%s,', b'%s.', 0x0214)
        w(RUSH, 1)
        w(RUSH_YARDS, mem.sw(YARDS_SHOWN))
        w(GAIN_FOR_MEASURE, mem.sw(YARDS_SHOWN))
        w(SLOT_RUSHER, mem.sw(CARRIER))
        if mem.sw(IS_TOUCHDOWN) == 0 and mem.sw(IS_SAFETY) == 0 and mem.sw(R_SNAP_FUMBLE) == 1:
            report_fumble(e)
    if mem.sw(GRAPHICS_ON) != 0 and mem.sw(ANIMATE) != 0:
        raise NotPorted('the play animation (graphics on)')
    if mem.sw(R_PLAY_KIND) > 0:
        if mem.sw(IS_TOUCHDOWN) != 0:
            say(e, b'Touchdown!')
        else:
            tackled_by(e)
            if mem.sw(IS_SAFETY) != 0:
                say(e, b'Safety!')
    _finish(e, touchback_possible=False)


def _finish(e, touchback_possible):
    from . import specials
    mem = e.mem
    if mem.sw(PENALTY_PENDING) > 0:
        specials.penalty(e)
    if mem.sw(IS_TOUCHDOWN) != 0:
        specials.touchdown(e)
    elif touchback_possible and mem.sw(IS_TOUCHBACK) != 0:
        touchback(e)
    elif mem.sw(IS_SAFETY) != 0:
        specials.safety(e)
    elif mem.sw(PENALTY_PENDING) == 0:
        if mem.sw(POSSESSION_CHANGED) != 0:
            fv.first_down(mem, e.screen)
        else:
            next_down(e)
        fv.show_down_and_distance(mem, e.screen)


def report_pass(e):
    """010E:07A9."""
    mem = e.mem
    w = mem.set_w
    wait = _common_start(e, 2, 1)
    if mem.sw(R_PLAY_KIND) > 0:
        say(e, b'Pass...')
        fv.move_ball(mem, e.clock, e.screen, mem.sw(ANIM_SPOT), mem.sw(BALL_ON), wait)
    kind = mem.sw(R_PLAY_KIND)
    if kind == 4:
        say(e, b'Fumble on snap,')
        recovered_by_team(e)
        gained(e, mem.sw(YARDS_SHOWN))
        w(FUMBLE_OFF, 1)
    elif kind >= 3:
        w(GAIN_FOR_MEASURE, mem.sw(YARDS_SHOWN))
        if kind == 5:
            say(e, b'Scramble, Run,')
        elif kind == 6:
            say(e, b'Scramble,')
        pr = mem.sw(R_PASS_RESULT)
        if pr == 0:
            gained(e, mem.sw(YARDS_SHOWN))
            if mem.sw(SHOW_PLAYER_NAMES) != 0 and kind != 5:
                say_player(e, mem.sw(CARRIER), mem.sw(OFFENSE), b'Caught by #%s,', b'%s.', 0x0279)
            if kind != 5:
                w(PASS_ATT, 1)
                w(COMPLETION, 1)
                w(PASS_YARDS, mem.sw(YARDS_SHOWN))
                w(SLOT_PASSER, 0xA)
                w(SLOT_RECEIVER, mem.sw(CARRIER))
            else:
                w(RUSH, 1)
                w(RUSH_YARDS, mem.sw(YARDS_SHOWN))
                w(SLOT_RUSHER, mem.sw(CARRIER))
        elif pr == 1:
            report_incomplete(e)
            w(STOP_CLOCK, 1)
            w(PASS_ATT, 1)
            w(SLOT_PASSER, 10)
        elif pr == 3:
            say(e, b'Sack!')
            gained(e, mem.sw(YARDS_SHOWN))
            w(SACK, 1)
            w(SACK_YARDS, mem.sw(YARDS_SHOWN))
            w(SLOT_SACKER, mem.sw(TACKLER))
        elif pr == 2:
            _interception(e, wait)
        elif pr == 4:
            report_incomplete(e)
        if mem.sw(IS_TOUCHDOWN) == 0 and mem.sw(IS_SAFETY) == 0 and mem.sw(R_SNAP_FUMBLE) == 1:
            report_fumble(e)
    if mem.sw(GRAPHICS_ON) != 0 and mem.sw(ANIMATE) != 0:
        raise NotPorted('the play animation (graphics on)')
    if mem.sw(R_PLAY_KIND) > 0:
        if mem.sw(IS_TOUCHDOWN) != 0:
            say(e, b'Touchdown!')
        elif mem.sw(IS_TOUCHBACK) != 0:
            say(e, b'Touchback.')
        else:
            if mem.sw(R_PASS_RESULT) in (0, 3):
                tackled_by(e)
            if mem.sw(IS_SAFETY) != 0:
                say(e, b'Safety!')
    _finish(e, touchback_possible=True)


def _interception(e, wait):
    from . import specials
    mem = e.mem
    w = mem.set_w
    say(e, b'thrown')
    if mem.sw(YARDS_SHOWN) > 0:
        yards_text(e, mem.sw(YARDS_SHOWN))
    else:
        say(e, b'behind the line.')
    say(e, b'Interception!')
    if mem.sw(SHOW_PLAYER_NAMES) != 0:
        say_player(e, mem.sw(RECOVERER), mem.sw(DEFENSE), b'Picked off by #%s,', b'%s.', 0x02C3)
    w(PASS_ATT, 1)
    w(INTERCEPTION, 1)
    w(SLOT_PASSER, 10)
    w(SLOT_INTERCEPTOR, mem.sw(RECOVERER))
    fv.change_possession(mem, e.screen)
    w(STOP_CLOCK, 1)
    w(POSSESSION_CHANGED, 1)
    if mem.sw(GRAPHICS_ON) == 0:
        specials.banner(e, b'INTERCEPTION')
    if mem.sw(IS_TOUCHDOWN) != 0:
        w(IS_TOUCHBACK, 1)
        w(IS_TOUCHDOWN, 0)
    elif mem.sw(IS_SAFETY) != 0:
        w(IS_TOUCHDOWN, 1)
        w(IS_SAFETY, 0)
    if mem.sw(IS_TOUCHDOWN) != 0:
        return
    w(YARDS, do_snap(e, 0xE))
    td, sf = goal_line_cross(e, mem.sw(YARDS))
    w(IS_TOUCHDOWN, td)
    w(IS_SAFETY, sf)
    if mem.sw(IS_TOUCHBACK) != 0:
        w(END_SPOT, to_int16(0x64 - yards_to_goal(mem) + mem.sw(YARDS_SHOWN)))
        if mem.sw(END_SPOT) > 0x10:
            w(IS_TOUCHBACK, 0)
        if mem.sw(IS_TOUCHBACK) != 0:
            w(PENALTY_PENDING, 0)
            w(R_SNAP_FUMBLE, 0)
            w(R_TURNOVER, 0)
    if mem.sw(IS_TOUCHBACK) != 0:
        return
    if mem.sw(GRAPHICS_ON) != 0:
        raise NotPorted('the play animation (graphics on)')
    say(e, b'Runback,')
    fv.move_ball(mem, e.clock, e.screen, mem.sw(ANIM_SPOT), mem.sw(BALL_ON), wait)
    gained(e, mem.sw(YARDS_SHOWN))
    w(INT_RETURN_YARDS, mem.sw(YARDS_SHOWN))
    w(GAIN_FOR_MEASURE, to_int16(mem.sw(GAIN_FOR_MEASURE) - mem.sw(YARDS_SHOWN)))


def report_incomplete(e):
    """010E:0EE4."""
    mem = e.mem
    if mem.sw(SHOW_PLAYER_NAMES) != 0:
        say_player(e, mem.sw(CARRIER), mem.sw(OFFENSE), b'Intended for #%s,', b'%s,', 0x0328)
    say(e, b'Incomplete, No Gain.')


def report_fumble(e):
    """010E:0FA7: the fumble, who recovered it, the return; again if the recovering side
    fumbles, at most twice more."""
    from . import specials
    mem = e.mem
    w = mem.set_w
    count = 1
    again = 1
    wait = 0x1770
    while again:
        say(e, b'Fumble,')
        if mem.sw(PRE_OFFENSE) == mem.sw(OFFENSE):
            w(FUMBLE_OFF, 1)
        else:
            w(FUMBLE_DEF, 1)
        w(NEXT_PLAY_CALL, 0xF)
        if mem.sw(R_TURNOVER) == 1:
            if mem.sw(PRE_OFFENSE) == mem.sw(OFFENSE):
                w(FUMBLE_LOST_OFF, 1)
            else:
                w(FUMBLE_LOST_DEF, 1)
            fv.change_possession(mem, e.screen)
            w(STOP_CLOCK, 1)
            w(POSSESSION_CHANGED, 0 if mem.sw(POSSESSION_CHANGED) != 0 else 1)
        if mem.sw(SHOW_PLAYER_NAMES) != 0:
            say_player(e, mem.sw(RECOVERER), mem.sw(OFFENSE), b'Recovered by #%s,', b'%s,', 0x0362)
            say(e, fmt_buffer(mem, b'for the %s.', team_name(mem, mem.sw(OFFENSE))))
        w(YARDS, do_snap(e, 0xF))
        count += 1
        td, sf = goal_line_cross(e, mem.sw(YARDS))
        w(IS_TOUCHDOWN, td)
        w(IS_SAFETY, sf)
        if td or sf:
            w(R_SNAP_FUMBLE, 0)
            w(R_TURNOVER, 0)
            again = 0
        elif mem.sw(R_SNAP_FUMBLE) != 1:
            again = 0
        elif count > 2:
            w(R_SNAP_FUMBLE, 0)
            w(R_TURNOVER, 0)
            again = 0
        if mem.sw(GRAPHICS_ON) != 0 and mem.sw(ANIMATE) != 0:
            raise NotPorted('the play animation (graphics on)')
        fv.move_ball(mem, e.clock, e.screen, mem.sw(ANIM_SPOT), mem.sw(BALL_ON), wait)
        if mem.sw(IS_TOUCHDOWN) != 0 or mem.sw(IS_SAFETY) != 0:
            gained(e, mem.sw(YARDS_SHOWN))
        else:
            say(e, b'Ball on')
            yard_line_text(e)
        if mem.sw(POSSESSION_CHANGED) != 0:
            w(GAIN_FOR_MEASURE, to_int16(mem.sw(GAIN_FOR_MEASURE) - mem.sw(YARDS_SHOWN)))
        else:
            w(GAIN_FOR_MEASURE, to_int16(mem.sw(YARDS_SHOWN) + mem.sw(GAIN_FOR_MEASURE)))
    if mem.sw(POSSESSION_CHANGED) != 0:
        say(e, b'Turnover!')
        if mem.sw(GRAPHICS_ON) == 0 or mem.sw(ANIMATE) == 0:
            specials.banner(e, b'FUMBLE')
