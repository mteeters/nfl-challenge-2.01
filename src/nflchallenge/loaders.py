"""The game's data-file loaders, writing into game memory exactly as the original does.

Each function is a transcription of one routine (EXE-relative addresses):

    load_config      ov10 196D:2FF3   CONFIG.NFL
    load_league      ov10 196D:3B11   league.nfl (the file-reading part of the team
                                      selection screen)
    select_teams     ov10 196D:3B11   what the selection screen leaves behind for the
                                      engine: names, coach types, field direction
    load_pbp         ov1  203D:0009   PBP.NFL (play-by-play / animation paths)
    load_playbook    ov1  208E:000A   PLYB.NFL
    load_play_lists  ov1  20C2:0004   PLS.NFL (menus, category weights, the computer
                                      coach's strategy tables 20C2:0602)
    load_curves      ov1  20C2:0872   CURVES.NFL
    load_menus       ov3  196D:0000   the menu screen files B, C, D, E, F (window sizes
                                      used to place the play menus)
    load_team        ov0  196D:0000   <team>.NFL, up to the special-teams pick
                                      (196D:097B, part of step 3.8)

Screen output, the "insert disk" prompts and the window drawing of the play menus are
left out: they do not change the data the engine uses. The loaders' text messages (DOS
output, printf) are kept, in mem.console, as the original prints them; an error exit of
the original (a message, then back to DOS) prints its message and raises LoadError.

Locals that the original does not initialise keep their value from the previous call
or loop pass, as the stack frame does; the transcription keeps them in the same way
where a malformed file could expose it (noted at each place).
"""
import os

from . import crt
from .crt import Stream

# ---- DS addresses
DRIVE = 0x514A                 # drive string from CONFIG.NFL; file names are built at +2
CFG_COLOR, CFG_DELAY, CFG_SPECIAL = 0x515E, 0x5160, 0x5162
G_5164, G_5166 = 0x5164, 0x5166

LEAGUE_COUNT = 0xB12E
LEAGUE_LONG = 0xB138           # far pointers to the full names ("Buffalo Bills")
LEAGUE_SHORT = 0xB1B8          # far pointers to the short names ("Bills")
LEAGUE_COLS = 0xB29C           # teams per column of the selection screen, int[6]
LEAGUE_XY = 0xB284             # screen positions: rows int[6] at B284, columns int[6] at B290
HOME_INDEX, VISITOR_INDEX = 0xB134, 0xB136

COACH1, DIR1, NAME1, LONG1 = 0x83CB, 0x83CD, 0x83CF, 0x83DE
COACH2, DIR2, NAME2, LONG2 = 0x83FC, 0x83FE, 0x8400, 0x840F

PBP_DEF = 0x94D5               # 0x42-byte path records (flag byte set)
PBP_OFF = 0x87C0               # 0x48-byte path records
PBP_DEF_FORMS, PBP_OFF_FORMS = 0xA23D, 0x9468     # far pointers to 22-byte formations
PBP_DEF_FORM_IX, PBP_OFF_FORM_IX = 0xA2A5, 0x94A8  # formation number of each record

PLAY_DIR = 0x7F3D              # 12 bytes per play: id, b1, b4, b3, far name
PLAYBOOK = 0x6B89              # 52 bytes per play
PLAY_COUNT = 0x83C9

CAT_WEIGHTS = 0x689D           # 24 bytes
MENU_OFF, MENU_DEF = 0x6793, 0x681F   # 28-byte window records
WINDOW_POS = 0x4157            # 16 bytes per window colour/position entry (initialised data)
PLS_NAME_PTR = 0x4588          # far pointer to "pls.nfl"
PLS_DATE = 0x457E              # long: revision date as YYMMDD
STRATEGY_ON = 0x44A4
STRATEGY_OFF_TAB, STRATEGY_OFF_N = 0x68FC, 0x6AED
STRATEGY_DEF_TAB, STRATEGY_DEF_N = 0x6A37, 0x6AEF
PLAY_114, PLAY_42, PLAY_31 = 0x6781, 0x864B, 0x678D
PLAY_101, PLAY_106 = 0x6783, 0x6785
PLAY_NOT_FOUND = 0x4584        # far pointer to "Can't find play-id"

CURVE_COUNT, CURVE_FLAG, CURVE_FIRST = 0x5E39, 0x5E61, 0x5E89
CURVE_Y, CURVE_X = 0x5EB1, 0x62C3

TEAM1, TEAM2 = 0x516A, 0x5478
ROSTER_MAX = 0x4512
ROSTER1, ROSTER2 = 0x4514, 0x4516
STYLE_OFF1, STYLE_OFF2, STYLE_DEF1, STYLE_DEF2 = 0x8499, 0x849B, 0x849D, 0x849F
DEPTH_NAMES = 0x43A0           # far pointers to the 37 depth-chart labels ("LT", ...)
DEPTH_SLOTS = 0x4434           # int[37]: depth slot of each label
EXTRA_NAMES = 0x447E           # far pointers to 5 labels that fill a second slot
EXTRA_SLOTS = 0x4492           # int[5]
POS_NAMES = 0x4300             # far pointers to the 11 position names ("P", "QB", ...)
CENT_LABELS = (0x4418, 0x441C)  # far pointers to "5c" / "10c" in the depth labels


class LoadError(Exception):
    """The original prints a message and exits to DOS."""


def say(mem, fmt, *args):
    """166D:000A (printf) for the loaders' messages: %s and %d only."""
    out = fmt
    for a in args:
        k = out.index(b'%')
        conv = out[k + 1:k + 2]
        text = a if conv == b's' else str(a).encode()
        out = out[:k] + text + out[k + 2:]
    mem.console += out


def fail(mem, fmt, *args):
    say(mem, fmt, *args)
    raise LoadError(bytes(mem.console).strip().decode('latin-1').splitlines()[-1])


def dos_name(name):
    """The name DOS opens: upper case, the name cut to 8 characters, the extension to 3."""
    base, dot, ext = name.upper().partition('.')
    return base[:8] + (dot + ext[:3] if dot else '')


def find_file(game_dir, name):
    """The file DOS would open for name in game_dir (case-insensitive, 8.3 names), or
    None."""
    want = dos_name(name)
    for f in os.listdir(game_dir):
        if dos_name(f) == want and len(f.partition('.')[0]) <= 8:
            return os.path.join(game_dir, f)
    return None


def open_or_exit(mem, game_dir, name, mode, shown=None):
    """fopen, and on failure 12CA:03D7: "Can't Open <name>" and back to DOS. shown is the
    name the message prints (some callers pass the name with the drive letters)."""
    path = find_file(game_dir, name.decode('latin-1'))
    if path is None:
        fail(mem, b"\nCan't Open %s ", shown if shown is not None else name)
    return Stream.open(path, mode)


CURRENT_DRIVE = b'c'            # the drive the game folder is on, as DOS sees it


def _open(mem, game_dir, name, mode, shown_with_drive=True):
    """12CA:0064: the name is copied after the first two characters of the drive string
    at DS:514A and the whole string is opened ("c:pbp.nfl"). A drive other than the
    game's, or an empty drive string (no values in CONFIG.NFL: the string then starts
    with its NUL), cannot be opened."""
    mem.set_cstr(DRIVE + 2, name)
    full = mem.cstr(DRIVE)
    shown = full if shown_with_drive else name
    if len(full) >= 2 and full[1:2] == b':':
        if full[:1].lower() != CURRENT_DRIVE:
            fail(mem, b"\nCan't Open %s ", shown)
        full = full[2:]
    return open_or_exit(mem, game_dir, full, mode, shown)


def _strncpy(mem, dst, src, n):
    """16B3:0008. The count only limits the padding: the runtime's loop tests it but
    copies the whole string anyway."""
    k = 0
    while True:
        if n:
            n -= 1
        c = src[k] if k < len(src) else 0
        mem.set_b(dst + k, c)
        k += 1
        if c == 0:
            break
    while n:
        n -= 1
        mem.set_b(dst + k, 0)
        k += 1


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def _cdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _cmod(a, b):
    return a - _cdiv(a, b) * b


# ---------------------------------------------------------------- CONFIG.NFL
CONFIG_NAME_PTR = 0x4FDD       # far pointer to "config.nfl"


def load_config(mem, game_dir, mono_display=False):
    """196D:2FF3. Returns 1 if CONFIG.NFL was read, 0 if it is missing (then: drive "b:",
    Color 0 on a monochrome display else 1, Delay 100, Special 0)."""
    mem.set_w(G_5164, 1)
    mem.set_w(G_5166, 1)
    name = mem.far_cstr(mem.ul(CONFIG_NAME_PTR))
    path = find_file(game_dir, name.decode('latin-1'))
    if path is None:
        # (the start-up overlay then opens the interactive set-up screen, 196D:30D9)
        mem.set_b(DRIVE, 0x62)
        mem.set_b(DRIVE + 1, 0x3A)
        mem.set_b(DRIVE + 2, 0)
        mem.set_w(CFG_COLOR, 0 if mono_display else 1)
        mem.set_w(CFG_DELAY, 100)
        mem.set_w(CFG_SPECIAL, 0)
        return 0
    f = Stream.open(path, 'r')
    f.skip_line()
    _n, v = crt.fscanf(f, b'%s %d %d %d')
    for i, val in enumerate(v):
        if i == 0:
            mem.set_cstr(DRIVE, val)
        else:
            mem.set_w((CFG_COLOR, CFG_DELAY, CFG_SPECIAL)[i - 1], val)
    return 1


# ---------------------------------------------------------------- league.nfl
def load_league(mem, game_dir):
    """The file part of 196D:3B11: team names and the selection screen layout. Returns
    the names as (long, short) byte strings, in league order."""
    f = open_or_exit(mem, game_dir, b'league.nfl', 'r')
    for i in range(6):
        mem.set_w(LEAGUE_XY + 0xC + 2 * i, 0)
        mem.set_w(LEAGUE_XY + 2 * i, 0)
    _n, v = crt.fscanf(f, b'%d')
    if v:
        mem.set_w(LEAGUE_COUNT, v[0])
    f.skip_line()
    line = bytearray(0x4F)      # the original's buffer (a local; kept between passes)
    for i in range(mem.sw(LEAGUE_COUNT)):
        got = f.fgets(0x4F) or b''
        line[:len(got) + 1] = got + b'\0'
        n = len(got)
        if n:
            line[n - 1] = 0                                   # strip the last character (LF)
        # (with an empty read the original clears the byte before its buffer instead)
        s = bytes(line).split(b'\0', 1)[0]
        p = mem.malloc(n)
        mem.far_set_cstr(p, s)
        mem.set_l(LEAGUE_LONG + 4 * i, p)
        cnt, v = crt.fscanf(f, b'%s')
        if cnt == -1:
            continue
        s = v[0]
        p = mem.malloc(len(s) + 1)
        mem.far_set_cstr(p, s)
        mem.set_l(LEAGUE_SHORT + 4 * i, p)
        f.skip_line()
    _n, v = crt.fscanf(f, b'%d %d %d %d %d %d')
    for i, val in enumerate(v):
        mem.set_w(LEAGUE_COLS + 2 * i, val)
    _n, v = crt.fscanf(f, b'%d %d %d %d %d %d %d %d %d %d %d %d')
    order = (0, 6, 1, 7, 2, 8, 3, 9, 4, 10, 5, 11)    # B284, B290, B286, B292, ...
    for i, val in enumerate(v):
        mem.set_w(LEAGUE_XY + 2 * order[i], val)
    return league_names(mem)


def league_names(mem):
    out = []
    for i in range(mem.sw(LEAGUE_COUNT)):
        out.append((mem.far_cstr(mem.ul(LEAGUE_LONG + 4 * i)),
                    mem.far_cstr(mem.ul(LEAGUE_SHORT + 4 * i))))
    return out


def select_teams(mem, home, visitor, coach_home=2, coach_visitor=2, home_direction=1):
    """What the team-selection screen (196D:3B11) leaves for the engine once the teams are
    picked: home and visitor are league indexes. coach 1 = human, 2 = computer;
    home_direction 1 / -1 is the answer to the direction prompt ('r' / 'l'). The league
    names must have been loaded (load_league)."""
    mem.set_w(HOME_INDEX, home)
    mem.set_w(VISITOR_INDEX, visitor)
    mem.set_w(COACH1, coach_home)
    mem.set_w(DIR1, home_direction)
    mem.set_w(DIR2, -home_direction)
    mem.set_w(COACH2, coach_visitor)
    for idx, short, long_ in ((home, NAME1, LONG1), (visitor, NAME2, LONG2)):
        _strncpy(mem, short, mem.far_cstr(mem.ul(LEAGUE_SHORT + 4 * idx)), 0xE)
        mem.set_b(short + 0xE, 0)
        _strncpy(mem, long_, mem.far_cstr(mem.ul(LEAGUE_LONG + 4 * idx)), 0x1D)
        mem.set_b(long_ + 0x1D, 0)


# ---------------------------------------------------------------- PBP.NFL
def load_pbp(mem, game_dir):
    """203D:0009."""
    f = _open(mem, game_dir, b'pbp.nfl', 'rb')
    n_def = n_off = n_def_forms = n_off_forms = 0
    left = f.getc()
    while True:
        t, left = left, left - 1
        if t == 0:
            break
        flag = f.getc()
        if flag:
            rec = PBP_DEF + n_def * 0x42
            n_def += 1
        else:
            rec = PBP_OFF + n_off * 0x48
            n_off += 1
        pos = bytearray(11)
        arg = bytearray(11)
        for i in range(11):
            pos[i] = f.getc() & 0xFF
            arg[i] = f.getc() & 0xFF
        form = bytes(b for pair in zip(pos, arg) for b in pair)
        if flag:
            table, ix, count, limit, msg = PBP_DEF_FORMS, PBP_DEF_FORM_IX + n_def - 1, n_def_forms, 0x1A, 'Too many def. forms'
        else:
            table, ix, count, limit, msg = PBP_OFF_FORMS, PBP_OFF_FORM_IX + n_off - 1, n_off_forms, 0x10, 'Too many off. forms'
        for k in range(count):
            if mem.far_bytes(mem.ul(table + 4 * k), 22) == form:
                mem.set_b(ix, k)
                break
        else:
            if count == limit:
                fail(mem, b'\n' + msg.encode())
            mem.set_b(ix, count)
            p = mem.malloc(0x16)
            mem.set_l(table + 4 * count, p)
            for i, b in enumerate(form):
                mem.far_set_b(p, i, b)
            if flag:
                n_def_forms += 1
            else:
                n_off_forms += 1
        for i in range(11):
            n = f.getc()
            mem.set_w(rec, n)
            size = _s16(n + 3 + flag)
            p = mem.malloc(size)
            mem.set_l(rec + 2, p)
            for k in range(max(size, 0)):
                mem.far_set_b(p, k, f.getc())
            rec += 6
        if flag == 0:
            n = f.getc()
            mem.set_w(rec, n)
            p = mem.malloc(_s16(n + 2))
            mem.set_l(rec + 2, p)
            for k in range(max(_s16(n), 0)):
                mem.far_set_b(p, k, f.getc())
    return n_off, n_def


# ---------------------------------------------------------------- PLYB.NFL
def _signed_byte(f):
    """208E:0316: a byte above 200 is taken as negative (stored as the same byte)."""
    v = f.getc()
    return v - 0x100 if v > 0xC8 else v


def load_playbook(mem, game_dir):
    """208E:000A."""
    f = _open(mem, game_dir, b'plyb.nfl', 'rb', shown_with_drive=False)
    count = f.getc()
    mem.set_w(PLAY_COUNT, count)
    if count > 0x61:
        fail(mem, b'Bad %s\n', b'plyb.nfl')
    d, p = PLAY_DIR, PLAYBOOK
    for _ in range(count):
        mem.set_w(d, f.getc())
        mem.set_w(d + 2, f.getc())
        f.getc()
        mem.set_w(d + 6, f.getc())
        mem.set_w(d + 4, f.getc())
        n = f.getc()
        name = mem.malloc(n + 1)
        mem.set_l(d + 8, name)
        for k in range(n):
            mem.far_set_b(name, k, f.getc())
        mem.far_set_b(name, max(n, 0), 0)
        for k in range(8):
            mem.set_b(p + k, _signed_byte(f))
        f.getc()
        for k in range(44):
            mem.set_b(p + 8 + k, _signed_byte(f))
        d += 0xC
        p += 0x34
    return count


def find_play(mem, play_id):
    """1295:01BA: index of the play with this id in the play directory, -1 if none."""
    for i in range(mem.sw(PLAY_COUNT)):
        if mem.sw(PLAY_DIR + 0xC * i) == play_id:
            return i
    return -1


# ---------------------------------------------------------------- PLS.NFL
def _revision_date(mem, f):
    """20C2:04E7: the first six digits of the line, MMDDYY, as the long YYMMDD."""
    line = f.fgets(0x64) or b''
    digits = bytearray(7)
    n = 0
    for c in line:
        if 0x30 <= c <= 0x39:
            digits[n] = c
            if n < 6:
                n += 1
    if n == 6:
        d = digits
        mem.set_l(PLS_DATE, crt.atol(bytes((d[4], d[5], d[0], d[1], d[2], d[3]))))


def load_play_lists(mem, game_dir):
    """20C2:0004. Needs the playbook (load_playbook) for the play ids."""
    for i in range(0x18):
        mem.set_b(CAT_WEIGHTS + i, 0)
    mem.set_w(PLAY_114, find_play(mem, 114))
    mem.set_w(PLAY_42, find_play(mem, 42))
    mem.set_w(PLAY_31, find_play(mem, 31))
    f = _open(mem, game_dir, mem.far_cstr(mem.ul(PLS_NAME_PTR)), 'r', shown_with_drive=False)
    save = mem.malloc(0x4B0)          # screen save area for the loading screen
    f.skip_line()
    _revision_date(mem, f)
    hi, lo = mem.sw(PLS_DATE + 2), mem.uw(PLS_DATE)
    if hi >= 0xC and (hi != 0xC or lo > 0xFB71):     # after 1985-08-01
        mem.set_w(STRATEGY_ON, 1)
    win = None
    v4 = [0, 0, 0, 0]                 # window, entries, assoc, colour (kept on a short read)
    while True:
        n, v = crt.fscanf(f, b'%d %d %d %d')
        v4[:len(v)] = v
        if n <= 0:
            break
        window, entries, assoc, colour = v4
        if window == 10:
            win = MENU_OFF
        if window == 20:
            win = MENU_DEF
        if win is None:
            # the original writes through an uninitialised pointer here
            raise LoadError('play list window %d before window 10' % window)
        mem.set_w(win + 8, window)
        mem.set_w(win + 0xA, entries)
        mem.set_w(win + 0xC, assoc)
        mem.set_w(win + 0xE, colour)
        pos = WINDOW_POS + _s16(assoc * 0x10)
        mem.set_w(win, mem.uw(pos) - entries - 2)
        mem.set_w(win + 2, mem.uw(pos + 2) + 2)
        mem.set_w(win + 4, entries + 2)
        mem.set_l(win + 0x10, mem.malloc(_s16(mem.sw(win + 4) * mem.sw(win + 2) * 2)))
        plays = mem.malloc(entries)
        cats = mem.malloc(entries)
        mem.set_l(win + 0x14, plays)
        mem.set_l(win + 0x18, cats)
        ip = ic = 0
        pid = cat = 0
        for _ in range(max(entries, 0)):
            _n, v = crt.fscanf(f, b'%d %d')
            if len(v) > 0:
                pid = v[0]
            if len(v) > 1:
                cat = v[1]
            ix = find_play(mem, pid)
            mem.far_set_b(plays, ip, ix)
            ip += 1
            ix = ((ix & 0xFF) ^ 0x80) - 0x80          # the byte, sign-extended
            if window == 0x14:
                if pid == 101:
                    mem.set_w(PLAY_101, ix)
                if pid == 106:
                    mem.set_w(PLAY_106, ix)
            if ix == mem.sw(PLAY_42) and cat == 10:
                cat = 9
            if ix == -1:
                say(mem, b'%s', mem.far_cstr(mem.ul(PLAY_NOT_FOUND)))
                say(mem, b' - %d\n', pid)
            if 0 <= cat < 0x18:
                mem.far_set_b(cats, ic, cat)
                ic += 1
                mem.set_b(CAT_WEIGHTS + cat, mem.ub(CAT_WEIGHTS + cat) + 1)
            else:
                say(mem, b'\nBad rg %d ', cat)
        win += 0x1C
    mem.free(save)
    if mem.sw(STRATEGY_ON):
        frame = {}
        _strategy_table(mem, f, 0x63, frame)
        _strategy_table(mem, f, 0x64, frame)


def _strategy_table(mem, f, which, frame):
    """20C2:0602: the computer coach's strategy table (99 = offense, 100 = defense). The
    two calls share one stack frame, so values a short line does not set carry over."""
    if which == 0x63:
        out, count_at, limit = STRATEGY_OFF_TAB, STRATEGY_OFF_N, 0x2D
    else:
        out, count_at, limit = STRATEGY_DEF_TAB, STRATEGY_DEF_N, 0x1A
    line = f.fgets(0x64) or b''
    _n, v = crt.sscanf(line, b'%*s %d')
    if v:
        mem.set_w(count_at, v[0])
    if mem.sw(count_at) > limit:
        fail(mem, b'Bad %s\n', mem.far_cstr(mem.ul(PLS_NAME_PTR)))
    f.skip_line()
    names = ('id', 'option', 'attack', 'm2m', 'blitz', 'protect', 'recv')
    for _ in range(max(mem.sw(count_at), 0)):
        line = f.fgets(0x64) or b''
        _n, v = crt.sscanf(line, b'%d %d %d %d %d %d %d')
        for k, val in enumerate(v):
            frame[names[k]] = val
        g = lambda k: frame.get(k, 0)
        ix = find_play(mem, g('id'))
        if ix == -1:
            say(mem, b'%s', mem.far_cstr(mem.ul(PLAY_NOT_FOUND)))
            say(mem, b' - %d\n', g('id'))
        mem.set_b(out, ix)
        option = g('option')
        over = 0
        if option > 100:
            over = 1
            option -= 100
        tens, ones = _cdiv(option, 10), _cmod(option, 10)
        if over:
            ones += 0xB
        elif tens > 3 and ones >= 8:
            ones += 1
        if ix == mem.sw(PLAY_42) and ones == 10:
            ones = 9
        mem.set_b(out + 1, tens)
        mem.set_b(out + 2, ones)
        mem.set_b(out + 3, g('attack'))
        m2m, protect = g('m2m'), g('protect')
        if over:
            m2m = _cdiv(m2m, 10)
            protect = _cmod(protect, 10)
            frame['m2m'], frame['protect'] = m2m, protect
        mem.set_b(out + 4, m2m)
        mem.set_b(out + 5, g('blitz'))
        mem.set_b(out + 6, protect)
        frame['option'] = option
        out += 7


# ---------------------------------------------------------------- CURVES.NFL
def load_curves(mem, game_dir):
    """20C2:0872, including the load-time adjustment of curve 1 (Running)."""
    f = _open(mem, game_dir, b'curves.nfl', 'r')
    curve = entry = 0
    f.skip_line()
    cnt_flag = [0, 0]
    n, v = crt.fscanf(f, b'%d %d')
    cnt_flag[:len(v)] = v
    while n > 0:
        if curve > 0x14:
            fail(mem, b'Bad %s\n', mem.cstr(DRIVE))
        count, flag = cnt_flag
        mem.set_w(CURVE_COUNT + 2 * curve, count)
        mem.set_w(CURVE_FLAG + 2 * curve, flag)
        mem.set_w(CURVE_FIRST + 2 * curve, entry)
        for _ in range(max(count, 0)):
            if entry > 0x209:
                fail(mem, b'Bad %s\n', mem.cstr(DRIVE))
            _n, v = crt.fscanf(f, b'%d %d')
            if len(v) > 0:
                mem.set_w(CURVE_Y + 2 * entry, v[0])
            if len(v) > 1:
                mem.set_w(CURVE_X + 2 * entry, v[1])
            entry += 1
        _n, v = crt.fscanf(f, b'%d')
        if not v or v[0] != 999:
            fail(mem, b'Bad %s\n', mem.cstr(DRIVE))
        curve += 1
        f.skip_line()
        f.skip_line()
        n, v = crt.fscanf(f, b'%d %d')
        cnt_flag[:len(v)] = v
    count, first = mem.sw(CURVE_COUNT + 2), mem.sw(CURVE_FIRST + 2)
    for k in range(max(count - 1, 0)):
        a = CURVE_Y + 2 * (first + k)
        mem.set_w(a, mem.uw(a) - 1)
    return curve


# ---------------------------------------------------------------- menu screens
MENU_SAVE = 0x6891             # far pointer: 0x1E0-byte save area of the menus
MENU_FILE = 0x15AF             # name of the next screen file ("B", then C, D, E, F)
MENU_WINDOWS = ((0x4157, 0x4144), (0x4167, 0x4147), (0x4177, 0x414C), (0x4187, 0x414F),
                (0x4197, 0x4152))  # window entry (WINDOW_POS) and its DS text
LAST_SCREEN = 0x8513           # far pointer to the last screen file read


def read_screen(mem, game_dir, name):
    """130A:0AB0: a screen file (rows byte, columns byte, then the screen). Returns
    (pointer, rows, columns). The colour conversion of the screen (130A:0B88) is display
    only and not ported."""
    f = open_or_exit(mem, game_dir, name, 'rb')
    rows = f.getc()
    cols = f.getc()
    n = _s16(rows * cols * 2)
    p = mem.malloc(n + 3)
    mem.set_l(LAST_SCREEN, p)
    data = f.fgets(n + 1) or b''
    for i, c in enumerate(data + b'\0'):
        mem.far_set_b(p, i, c)
    return p, rows, cols


def load_menus(mem, game_dir):
    """ov3 196D:0000: reads the five menu screens and sets the size of each window in the
    window table (DS:4157, 16 bytes per window); the play menus of PLS.NFL are placed
    from it."""
    mem.set_l(MENU_SAVE, mem.malloc(0x1E0))
    for entry, text in MENU_WINDOWS:
        mem.set_l(entry + 8, mem.ds_ptr(text))
    for entry, _text in MENU_WINDOWS:
        p, rows, cols = read_screen(mem, game_dir, mem.cstr(MENU_FILE))
        mem.set_l(entry + 0xC, p)
        mem.set_w(entry + 2, cols)
        mem.set_w(entry + 4, rows)
        mem.set_b(MENU_FILE, mem.ub(MENU_FILE) + 1)


# ---------------------------------------------------------------- team files
def mark_cent_labels(mem):
    """115C:0AF7: the depth labels "5c" and "10c" get the cent sign 0x9B."""
    mem.far_set_b(mem.ul(CENT_LABELS[0]), 1, 0x9B)
    mem.far_set_b(mem.ul(CENT_LABELS[1]), 2, 0x9B)


def _lookup(mem, names_at, n, s):
    for i in range(n):
        if mem.far_cstr(mem.ul(names_at + 4 * i)) == s:
            return i
    return -1


def roster_size(mem, team):
    return mem.sw(ROSTER1 if team == TEAM1 else ROSTER2)


def player_index(mem, team, number):
    """115C:053F: first player with this number, -1 if none."""
    n = roster_size(mem, team)
    mem.set_w(ROSTER_MAX, n)
    for i in range(n):
        if mem.sb(team + 2 + 0xF * i) == number:
            return i
    return -1


class _PlayerFrame:
    """The locals of 196D:05F7. It is called from the same place for every roster line,
    so a line with fewer fields leaves the previous player's values in the others."""

    def __init__(self):
        self.nums = [0] * 12      # number, ft, in, wt, yrs, speed, tenths, 5 ratings
        self.pos = b''
        self.words = [b''] * 4


PLAYER_FORMAT = b'%d %s %d\'%d" %d %d %d.%d %d %d %d %d %d %s %s %s %s'
# (low, high) limits of fr.nums, applied in this order
PLAYER_LIMITS = ((0, 100), (5, 7), (0, 11), (100, 400), (1, 30), (4, 7), (0, 9),
                 (50, 99), (50, 99), (50, 99), (50, 99), (50, 99))


def _read_player(mem, line, rec, fr):
    """196D:05F7: one roster line into the 15-byte player record at DS:rec."""
    n, v = crt.sscanf(line, PLAYER_FORMAT)
    for k, val in enumerate(v):        # format order: number, pos, then 11 numbers, 4 words
        if k == 0:
            fr.nums[0] = val
        elif k == 1:
            fr.pos = val
        elif k < 13:
            fr.nums[k - 1] = val
        else:
            fr.words[k - 13] = val
    x = fr.nums
    for i, (lo, hi) in enumerate(PLAYER_LIMITS):
        if x[i] > hi:
            x[i] = hi
        if x[i] < lo:
            x[i] = lo
    # the name: as many words as the count says (it counts the 3 literals ' " . too)
    name = b''
    for i in range(max(n - 0x10, 0)):
        name += fr.words[i]
        if i < n - 0x11:
            name += b' '
    p = mem.malloc(len(name) + 1)
    mem.set_l(rec + 0xB, p)
    mem.far_set_cstr(p, name)
    mem.set_b(rec, x[0])
    mem.set_b(rec + 1, _lookup(mem, POS_NAMES, 0xB, fr.pos))
    mem.set_b(rec + 2, x[1] * 12 + x[2])
    mem.set_b(rec + 3, x[3] - 150)
    mem.set_b(rec + 4, x[4])
    mem.set_b(rec + 5, x[5] * 10 + x[6])
    for i in range(5):
        mem.set_b(rec + 6 + i, x[7 + i])


def _style(c):
    c = crt.tolower(c)
    return 1 if c == 0x61 else 0 if c == 0x63 else 2       # a(ggressive) / c(onservative)


def load_team(mem, game_dir, team):
    """196D:0000 for the team record at DS:team (TEAM1 or TEAM2), ending with the
    special-teams pick (196D:097B)."""
    mark_cent_labels(mem)
    slot = mem.sw(team)
    name = mem.cstr(NAME1 if slot == 1 else NAME2)
    f = _open(mem, game_dir, name + b'.nfl', 'r')        # message shows "c:Bills.nfl"
    # 12CA:008A appends ".nfl" after the whole string at DS:514A, drive letters included
    f.skip_line()
    # 196D:038A: the number in the column-header line ("Players: 49")
    line = f.fgets(0x50) or b''
    num = 0
    for c in line:
        if 0x30 <= c <= 0x39:
            num = _s16(num * 10 + c - 0x30)
    if num < 0x20 or num > 0x31:
        num = 0x31
    mem.set_w(ROSTER1 if slot == 1 else ROSTER2, num)
    mem.set_w(ROSTER_MAX, max(mem.sw(ROSTER1), mem.sw(ROSTER2)))
    f.skip_line()
    # 196D:0450: the players, then find the STARTERS line
    n = roster_size(mem, team)
    mem.set_w(ROSTER_MAX, n)
    for i in range(n):
        p = mem.ul(team + 2 + 0xF * i + 0xB)
        if p:
            mem.free(p)
    fr = _PlayerFrame()
    for i in range(n):
        line = f.fgets(0x5A) or b''
        _read_player(mem, line, team + 2 + 0xF * i, fr)
    i, found = n, False
    word = b''
    while i < 0x33 and not found:
        line = f.fgets(0x50) or b''
        _c, v = crt.sscanf(line, b'%s')
        if v:
            word = v[0]
        if len(word) > 3:
            word = crt.strupr(word)
            if word == b'STARTERS':
                found = True
        i += 1
    if not found:
        fail(mem, b"\nWrong team size %d or Can't find STARTERS", mem.sw(ROSTER_MAX))
    # the depth chart
    for k in range(0x22):
        mem.set_b(team + 0x2E1 + k, 0xFF)
    label, number = b'', 0
    for _ in range(0x20):
        cnt, v = crt.fscanf(f, b'%s %d')
        if len(v) > 0:
            label = v[0]
        if len(v) > 1:
            number = v[1]
        if cnt == 0 or cnt == -1:
            continue
        k = _lookup(mem, DEPTH_NAMES, 0x25, label)
        if k == -1:
            say(mem, b'\nBad starter label %s', label)
            f.skip_line()
            continue
        slot_ = mem.sw(DEPTH_SLOTS + 2 * k)
        mem.set_b(team + 0x2E1 + slot_, player_index(mem, team, number))
        if mem.sb(team + 0x2E1 + slot_) == -1:
            say(mem, b'\nStarter %d not found', slot_)
        k = _lookup(mem, EXTRA_NAMES, 5, label)
        if k != -1:
            slot_ = mem.sw(EXTRA_SLOTS + 2 * k)
            mem.set_b(team + 0x2E1 + slot_, player_index(mem, team, number))
            if mem.sb(team + 0x2E1 + slot_) == -1:
                say(mem, b'\nStarter %d not found', slot_)
        f.skip_line()
    for k in range(0x22):
        if mem.sb(team + 0x2E1 + k) == -1:
            fail(mem, b'\nNot enough starters')
    # coaching styles
    f.skip_line()
    _c, v = crt.fscanf(f, b'%1s')
    c1 = v[0][0] if v and v[0] else 0
    mem.set_w(STYLE_OFF1 if team == TEAM1 else STYLE_OFF2, _style(c1))
    f.skip_line()
    f.skip_line()
    _c, v = crt.fscanf(f, b'%1s')
    c2 = v[0][0] if v and v[0] else c1
    mem.set_w(STYLE_DEF1 if team == TEAM1 else STYLE_DEF2, _style(c2))
    pick_special_teams(mem, team)


SPECIAL_TEAMS = 0x6B61          # 2 x 10 words: the special-teams players of team 1, team 2


def _starter(slot):
    """The depth-chart entries whose players 196D:097B leaves off the special teams:
    0-10, 14-25, 28 and 29 (-1 = not a starter)."""
    return slot != -1 and (slot <= 0xA or 0xE <= slot <= 0x19 or slot in (0x1C, 0x1D))


def _depth_slot(mem, team, player):
    """120E:0424."""
    for k in range(0x1D, -1, -1):
        if mem.sb(team + 0x2E1 + k) == player:
            return k
    return -1


def _kick_slot(mem, team, player):
    """120E:0464."""
    for k in range(0x21, 0x1D, -1):
        if mem.sb(team + 0x2E1 + k) == player:
            return k
    return -1


def pick_special_teams(mem, team):
    """196D:097B: the ten special-teams players. Five from positions 0, 1 and 6 by the
    rating at +8 of the player record, five from the other positions by the rating at +6;
    players who start (_starter) or kick, punt or return are left out. Each group takes the
    first five eligible players, then each later player with a higher rating replaces the
    group's lowest. The original's quirks are kept: the second group starts from the
    first group's lowest place (LA) and replaces among all ten places from its own start."""
    k = 0 if team == TEAM1 else 1
    n = mem.sw(ROSTER1 if k == 0 else ROSTER2)
    mem.set_w(ROSTER_MAX, n)
    base = SPECIAL_TEAMS + k * 0x14

    def rec(i):
        return (team + 2 + i * 0xF) & 0xFFFF

    def eligible(i, group1):
        pos = mem.ub(rec(i) + 1)
        if (pos in (0, 1, 6)) != group1:
            return False
        return not _starter(_depth_slot(mem, team, i)) and _kick_slot(mem, team, i) == -1

    def rating(i, off):
        return mem.ub(rec(i) + off)

    def fill(first, last, group1, off, low, low_at):
        count = first
        i = 0
        while i < n:                                   # the first players
            if eligible(i, group1):
                mem.set_w(base + count * 2, i)
                if rating(i, off) < low:
                    low, low_at = rating(i, off), count
                count += 1
                if count == last:
                    break
            i += 1
        while True:                                    # the rest replace the lowest
            i += 1
            if i >= n:
                return count, low_at
            if not eligible(i, group1) or rating(i, off) <= low:
                continue
            mem.set_w(base + low_at * 2, i)
            low = rating(i, off)
            j = first
            end = count if last == 5 else 0xA
            while j < end:
                if j != low_at:
                    r = rating(mem.uw(base + j * 2), off)
                    if r < low:
                        low, low_at = r, j
                j += 1

    count, low_at = fill(0, 5, True, 8, 100, 0)
    fill(count, 0xA, False, 6, 100, low_at)


# ---------------------------------------------------------------- all of it
class UnknownTeam(ValueError):
    """A team name the league doesn't have; .names lists the ones it has."""

    def __init__(self, short, names):
        self.names = names
        super().__init__('no team %r in this league; its teams: %s' % (short, ', '.join(names)))


def team_index(mem, short):
    """League index of a team by its short name (case-insensitive), as the selection
    screen lists them."""
    shorts = [s for _l, s in league_names(mem)]
    names = [s.lower() for s in shorts]
    want = short.lower().encode('latin-1') if isinstance(short, str) else short.lower()
    if want not in names:
        raise UnknownTeam(short if isinstance(short, str) else short.decode('latin-1'),
                          [s.decode('latin-1') for s in shorts])
    return names.index(want)


def load_game_data(mem, game_dir, home, visitor, after=None):
    """Everything main() (0000:0000) and the start-up overlay load before the first game,
    in the original's order: CONFIG.NFL, league.nfl and the team selection (computer
    coaches, home team defending 'r'), the menu screens, PBP.NFL, PLYB.NFL, PLS.NFL, CURVES.NFL, then the
    two team files (team1 = home). home / visitor are short names ("Bills").
    after(step) is called after each step with the step's name."""
    def done(step):
        if after:
            after(step)
    if not load_config(mem, game_dir):
        done('config')
        # the original now shows its interactive set-up screen (196D:30D9), not ported
        raise LoadError('CONFIG.NFL not found: the original asks for the display settings on screen')
    done('config')
    load_league(mem, game_dir)
    done('league')
    select_teams(mem, team_index(mem, home), team_index(mem, visitor))
    done('selected')
    load_menus(mem, game_dir)
    done('menus')
    load_pbp(mem, game_dir)
    done('pbp')
    load_playbook(mem, game_dir)
    done('plyb')
    load_play_lists(mem, game_dir)
    done('pls')
    load_curves(mem, game_dir)
    done('curves')
    mem.set_w(TEAM1, 1)
    mem.set_w(TEAM2, 2)
    load_team(mem, game_dir, TEAM1)
    done('team1')
    load_team(mem, game_dir, TEAM2)
    done('team2')
