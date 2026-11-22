"""STATS.LOG and AVGSTATS.LOG (overlay 9, segment 2091), written after each game when the
game runs with statistics logging (DS:3C74 = 1, the /l switch).

    write_logs         2091:0000   STATS.LOG: the game's team and individual statistics;
                                   the season accumulators; AVGSTATS.LOG after the last
                                   game of a session of several
    team_section       2091:04F8   the line score and the team statistics of two teams
    add_totals         2091:0F73   the season sums (time of possession: a running average)
    keep_minimum       2091:11AE / keep_maximum 2091:147A
    average            2091:1746   the sums divided by the number of games
    individual         2091:1B3E   the eight individual sections, each team in turn
    sort_players       ov7 1E02:273B   insertion sort of a section's players (most first)

The files are written through the C runtime's buffered text-mode streams (LogFile): LF
becomes CR LF and a full 2,048-byte buffer goes to the disk at once.

The original's bug of issue #3 is reproduced: the kicking section of a team without a
kicking entry calls fprintf without its file, so the runtime takes the string
" *** None ***" (DS:34B2) for the FILE and the far pointer that lies above the arguments
on the stack - the local at bp-34h, left there by an earlier section - for the format.
Unless that "format" is an empty string, the runtime finds the file number 0x2D25,
prints "WRITE" and ends the program (exit code 0x8E) without flushing: STATS.LOG keeps
only its full 2,048-byte blocks. Slot follows what each section leaves in that stack
slot; the pointer reaches the data segment (the last kicker the home team's section
listed) or the interrupt vector table at the start of memory, whose byte the port takes
as non-zero, as on DOS (see docs/port/3.11-outputs.md and issue #36).
"""
from . import overlays as _overlays
from . import arith
from . import softfloat as sf
from .coach import clear_message, message, get_score
from .crt import sprintf
from .loaders import CURRENT_DRIVE, DRIVE
from .report import NotPorted, TEAM_NAME1, TEAM_NAME2, POS_NAMES
from .rng import to_int16

STATS_LOG = 0x3C74
GAME_NO, GAMES = 0x4EFD, 0x4EFF             # games logged so far; games of the session
SEASON = 0x4FB3
WINS1, WINS2 = 0xB112, 0xB10E               # float: games won by team 1 / team 2
STATS_FILE, AVG_FILE = 0xB116, 0xB11A       # far pointers to the FILEs (DOS heap)
CUR_TEAM, CUR_REC, CUR_INDEX = 0xB11E, 0xB122, 0xB126
ROSTER_COUNT = 0x4512
ROSTER_SIZE1, ROSTER_SIZE2 = 0x4514, 0x4516
TEAM1, TEAM2 = 0x516A, 0x5478
STATS_TEAM1, STATS_TEAM2 = 0x57C0, 0x5796
QSCORE1, QSCORE2 = 0x6765, 0x676F
VERSION = 0x3D04                            # far pointer to "2.01"
CFG_SPECIAL = 0x5162
# season accumulators: (sums, score sum), (minimum, score), (maximum, score) per team
SUM1, SUM2, SUMSC1, SUMSC2 = 0xB030, 0xB006, 0xB05C, 0xB05A
MIN1, MIN2, MINSC1, MINSC2 = 0xB088, 0xB05E, 0xB0B4, 0xB0B2
MAX1, MAX2, MAXSC1, MAXSC2 = 0xB0E0, 0xB0B6, 0xB10C, 0xB10A
FAKE_FILE = 0x34B2                          # " *** None ***": the kicking section's FILE
FAKE_FD = 0x2D25                            # the file number the runtime reads there

# the individual sections: (title, header, team 1 list, team 2 list, team 1 count,
# team 2 count, record size)
RUSHERS = (0x2FD6, 0x2FE8, 0x5844, 0x57F0, 0x3C7E, 0x3C7C, 7)
PASSING = (0x309A, 0x30AC, 0x58CE, 0x5898, 0x3C82, 0x3C80, 9)
RECEIVERS = (0x315D, 0x3171, 0x5990, 0x5904, 0x3C86, 0x3C84, 7)
INTERCEPTIONS = (0x3223, 0x323B, 0x5A54, 0x5A1C, 0x3C8A, 0x3C88, 7)
SACKS = (0x32ED, 0x32FD, 0x5AB0, 0x5A8C, 0x3C8E, 0x3C8C, 3)
PUNT_RETURNS = (0x337F, 0x3396, 0x5AFE, 0x5AD4, 0x3C92, 0x3C90, 7)
KICK_RETURNS = (0x33FE, 0x3418, 0x5B52, 0x5B28, 0x3C96, 0x3C94, 7)
KICKING = (0x3480, 0x3492, 0x5BAC, 0x5B7C, 0x3C9A, 0x3C98, 8)
NONE = b' *** None ***\n'
ROW7 = b' %-2d  %-2s    %3d  %3d  %4.1f  %3d  %2d'
# the 0.0 / 100.0 / 1.0 / 0.5 constants each expression loads (DS:4F03...)
K_WIN, K_WIN2, K_TIE, K_TIE2 = 0x4F03, 0x4F0B, 0x4F13, 0x4F1B
K_TEAM = (0x4F23, 0x4F2B, 0x4F33, 0x4F3B, 0x4F43, 0x4F4B,
          0x4F53, 0x4F5B, 0x4F63, 0x4F6B, 0x4F73, 0x4F7B)
K_AVG_PUNT = 0x4F83
K_ROW = {RUSHERS: 0x4F8B, RECEIVERS: 0x4F93, INTERCEPTIONS: 0x4F9B, PUNT_RETURNS: 0x4FA3,
         KICK_RETURNS: 0x4FAB}


SLOT_PROBE = None          # a function(team, off, seg) the oracle checker sets


class ProgramExit(Exception):
    """The original ends the program here: code, and what it prints to stderr."""

    def __init__(self, code, message):
        super().__init__('%s (exit code %d)' % (message, code))
        self.code = code
        self.message = message


class LogFile:
    """A file opened by the runtime in text mode: the bytes on the disk and a 2,048-byte
    buffer that goes to the disk when full (13F3:0D66) and at fclose. The runtime fills
    the buffer only up to the next 2 KB boundary of the file position (13F3:0CDE: the
    limit is 2048 - position % 2048), so a file opened for appending writes its first
    block short and every later write ends on a boundary (issue #45)."""

    BUFSIZE = 0x800

    def __init__(self, disk):
        self.disk = disk                # the bytearray of the file on the "disk"
        self.buf = bytearray()
        self.limit = self.BUFSIZE - (len(disk) & (self.BUFSIZE - 1))

    def write(self, text):
        for c in text:
            if c == 0x0A:
                self._put(0x0D)
            self._put(c)

    def _put(self, c):
        self.buf.append(c)
        if len(self.buf) >= self.limit:
            self.disk += self.buf
            self.buf = bytearray()
            self.limit = self.BUFSIZE

    def close(self):
        self.disk += self.buf
        self.buf = bytearray()


def _k(mem, a):
    return mem.ul(a) | mem.ul(a + 4) << 32


def _f(mem, a):
    """A float variable as the double the code loads (13F3:0648)."""
    return sf.ld32(mem.ul(a))


def _st(mem, a, x):
    mem.set_l(a, sf.st32(x)[0])


def _sb(mem, a):
    return mem.sb(a)


class Writer:
    """fprintf to one LogFile (1670:000C with the formatter 16F9:000C)."""

    def __init__(self, f):
        self.f = f

    def __call__(self, fmt, *args):
        self.f.write(sprintf(fmt, *args))


def _open(e, name):
    """12CA:0064 + fopen(.., "a"): None when it cannot be opened."""
    mem = e.mem
    mem.set_cstr(DRIVE + 2, name)
    full = mem.cstr(DRIVE)
    if len(full) >= 2 and full[1:2] == b':':
        if full[:1].lower() != CURRENT_DRIVE:
            return None
        full = full[2:]
    files = e.__dict__.setdefault('files', {})
    key = full.upper()
    disk = files.setdefault(key, bytearray())
    f = LogFile(disk)
    return f


def _disk_prompt(e):
    """12CA:0342: with the "special" option, a prompt to swap disks (waits for a key)."""
    if e.mem.sw(CFG_SPECIAL) != 0:
        raise NotPorted('the disk-swap prompt (CONFIG.NFL special option)')


def _name(mem, team):
    return mem.cstr(TEAM_NAME1 if team == 1 else TEAM_NAME2)


# ================================================================== team statistics

def _ratios(mem, st, k):
    """The averages of a team block (2091:04F8): 3rd-down %, per play, per rush, per
    pass, per punt (as floats), and the values they come from."""
    w = lambda o: mem.sw(st + o)                       # noqa: E731
    v = {}
    v['fd'] = to_int16(w(0) + w(2) + w(4))
    v['passes'] = to_int16(w(0xE) + w(0x16))
    v['pass_yards'] = to_int16(w(0x14) - w(0x18))
    v['plays'] = to_int16(w(0xA) + v['passes'])
    v['yards'] = to_int16(w(0xC) + v['pass_yards'])
    K = lambda i: _k(mem, K_TEAM[k * 6 + i])           # noqa: E731
    pct = sf.st32(K(0))[0]
    if w(8) > 0:
        pct = sf.st32(sf.mul(sf.div(sf.i2d(w(8)), sf.i2d(w(6))), K(1)))[0]
    per_play = sf.st32(K(2))[0]
    if v['plays'] > 0:
        per_play = sf.st32(sf.div(sf.i2d(v['yards']), sf.i2d(v['plays'])))[0]
    per_rush = sf.st32(K(3))[0]
    if w(0xA) > 0:
        per_rush = sf.st32(sf.div(sf.i2d(w(0xC)), sf.i2d(w(0xA))))[0]
    per_pass = sf.st32(K(4))[0]
    if v['passes'] > 0:
        per_pass = sf.st32(sf.div(sf.i2d(v['pass_yards']), sf.i2d(v['passes'])))[0]
    per_punt = sf.st32(K(5))[0]
    if w(0x1A) > 0:
        per_punt = sf.st32(sf.div(sf.i2d(w(0x1C)), sf.i2d(w(0x1A))))[0]
    t = w(0x28)
    q = abs(t) // 0x3C
    q = q if t >= 0 else -q
    v.update(pct=sf.ld32(pct), per_play=sf.ld32(per_play), per_rush=sf.ld32(per_rush),
             per_pass=sf.ld32(per_pass), per_punt=sf.ld32(per_punt),
             mins=to_int16(q), secs=to_int16(t - q * 0x3C))
    return v


def team_section(mem, out, a, b, score_a, score_b, game_blocks):
    """2091:04F8: a = team 1's block, b = team 2's; game_blocks: a is the game's own
    statistics (DS:57C0), which adds the line score and leaves out the points."""
    A = _ratios(mem, a, 0)
    B = _ratios(mem, b, 1)
    wa = lambda o: mem.sw(a + o)                       # noqa: E731
    wb = lambda o: mem.sw(b + o)                       # noqa: E731
    if game_blocks:
        q1 = [mem.sw(QSCORE1 + 2 * k) for k in range(5)]
        q2 = [mem.sw(QSCORE2 + 2 * k) for k in range(5)]
        if q1[4] > 0 or q2[4] > 0:
            out(b'                                  OVERTIME\n')
        out(b'----------------1----2----3----4----Total---\n')
        out(b' %-8s      %2d   %2d   %2d   %2d    %4d\n', _name(mem, 2), q2[0], q2[1], q2[2],
            q2[3], to_int16(sum(q2)))
        out(b' %-8s      %2d   %2d   %2d   %2d    %4d\n', _name(mem, 1), q1[0], q1[1], q1[2],
            q1[3], to_int16(sum(q1)))
        out(b'--------------------------------------------\n\n')
    out(b'Team              %-8s', _name(mem, 1))
    out(b'       %-8s\n', _name(mem, 2))
    if not game_blocks:
        out(b'Points            %-8d', score_a)
        out(b'       %1d\n', score_b)
    out(b'\n')
    out(b'First Downs       %-8d', A['fd'])
    out(b'       %1d\n', B['fd'])
    out(b'  Run-Pass-Pen    %1d - %1d - %1d', wa(0), wa(2), wa(4))
    out(b'      %1d - %1d - %1d\n', wb(0), wb(2), wb(4))
    out(b'3rd Down Conv     %1d - %1d - %1.1f%%', wa(8), wa(6), A['pct'])
    out(b'  %1d - %1d - %1.1f%%\n', wb(8), wb(6), B['pct'])
    out(b'Time of poss      %02d:%02d', A['mins'], A['secs'])
    out(b'          %02d:%02d\n', B['mins'], B['secs'])
    out(b'\n')
    out(b'Total Net Yards   %-8d', A['yards'])
    out(b'       %1d\n', B['yards'])
    out(b'  Plays - Avg     %1d - %1.1f', A['plays'], A['per_play'])
    out(b'       %1d - %1.1f\n', B['plays'], B['per_play'])
    out(b'Net Yards Rush    %-8d', wa(0xC))
    out(b'       %1d\n', wb(0xC))
    out(b'  R Plays - Avg   %1d - %1.1f', wa(0xA), A['per_rush'])
    out(b'       %1d - %1.1f\n', wb(0xA), B['per_rush'])
    out(b'Net Yards Pass    %-8d', A['pass_yards'])
    out(b'       %1d\n', B['pass_yards'])
    out(b'  Att-Comp-Int    %1d - %1d - %1d', wa(0xE), wa(0x10), wa(0x12))
    out(b'    %1d - %1d - %1d\n', wb(0xE), wb(0x10), wb(0x12))
    out(b'  Average Pass    %-8.1f', A['per_pass'])
    out(b'       %-8.1f\n', B['per_pass'])
    out(b'  Sacks - Yards   %1d - %1d', wa(0x16), wa(0x18))
    out(b'         %1d - %1d\n', wb(0x16), wb(0x18))
    out(b'\n')
    out(b'Punts - Avg       %1d - %1.1f', wa(0x1A), A['per_punt'])
    out(b'       %1d - %1.1f\n', wb(0x1A), B['per_punt'])
    out(b'Return Yards      %-8d', wa(0x1E))
    out(b'       %1d\n', wb(0x1E))
    out(b'Penalty - Yards   %1d - %1d', wa(0x20), wa(0x22))
    out(b'         %1d - %1d\n', wb(0x20), wb(0x22))
    out(b'Fumbles - Lost    %1d - %1d', wa(0x24), wa(0x26))
    out(b'          %1d - %1d\n', wb(0x24), wb(0x26))
    out(b'\n\n')


# ================================================================== season accumulators

def add_totals(mem, acc, st, score_acc, score):
    """2091:0F73."""
    mem.set_w(score_acc, mem.sw(score_acc) + score)
    for o in range(0, 0x28, 2):
        mem.set_w(acc + o, mem.sw(acc + o) + mem.sw(st + o))
    n = mem.sw(GAME_NO)
    t = sf.st32(sf.l2d(mem.sw(acc + 0x28)))[0]
    t = sf.st32(sf.div(sf.add(sf.l2d(mem.sw(st + 0x28)), sf.mul(sf.ld32(t), sf.l2d(to_int16(n - 1)))),
                       sf.i2d(n)))[0]
    mem.set_w(acc + 0x28, arith.round_d(mem, sf.ld32(t)))


def keep_minimum(mem, acc, st, score_acc, score):
    """2091:11AE."""
    if mem.sw(score_acc) > score:
        mem.set_w(score_acc, score)
    for o in range(0, 0x2A, 2):
        if mem.sw(st + o) < mem.sw(acc + o):
            mem.set_w(acc + o, mem.sw(st + o))


def keep_maximum(mem, acc, st, score_acc, score):
    """2091:147A."""
    if mem.sw(score_acc) < score:
        mem.set_w(score_acc, score)
    for o in range(0, 0x2A, 2):
        if mem.sw(st + o) > mem.sw(acc + o):
            mem.set_w(acc + o, mem.sw(st + o))


def average(mem, acc, score_acc, n):
    """2091:1746: each sum divided by the games (rounded); the punt yards from the
    rounded punts times the average."""
    rd = lambda v: arith.round_d(mem, sf.div(sf.i2d(v), sf.l2d(n)))   # noqa: E731
    mem.set_w(score_acc, rd(mem.sw(score_acc)))
    for o in range(0, 0x1A, 2):
        mem.set_w(acc + o, rd(mem.sw(acc + o)))
    avg = sf.st32(_k(mem, K_AVG_PUNT))[0]
    if mem.sw(acc + 0x1A) > 0:
        avg = sf.st32(sf.div(sf.i2d(mem.sw(acc + 0x1C)), sf.i2d(mem.sw(acc + 0x1A))))[0]
    punts = rd(mem.sw(acc + 0x1A))
    yards = arith.round_d(mem, sf.mul(sf.i2d(punts), sf.ld32(avg)))
    mem.set_w(acc + 0x1A, punts)
    mem.set_w(acc + 0x1C, yards)
    for o in range(0x1E, 0x28, 2):
        mem.set_w(acc + o, rd(mem.sw(acc + o)))


# ================================================================== individual statistics

def sort_players(n, keys1, keys2):
    """ov7 1E02:273B: the indexes 0..n-1 by key 1 and then key 2, highest first (an
    insertion sort that swaps on greater only, so ties keep their order)."""
    idx = list(range(n))
    for i in range(1, n):
        a, b = i, i - 1
        while True:
            x, y = idx[a], idx[b]
            if keys1[x] > keys1[y] or (keys1[x] == keys1[y] and keys2[x] > keys2[y]):
                idx[b], idx[a] = idx[a], idx[b]
                a -= 1
                b -= 1
                if b == -1:
                    break
            else:
                break
    return idx


def _roster_index(mem, team_off, number):
    """115C:053F: the roster entry with this number (DS:4512 = the roster size)."""
    mem.set_w(ROSTER_COUNT, mem.sw(ROSTER_SIZE1 if team_off == TEAM1 else ROSTER_SIZE2))
    p = team_off + 2
    for k in range(mem.sw(ROSTER_COUNT)):
        if mem.sb(p) == number:
            return k
        p += 0xF
    return -1


def _player_name(mem, out, team_off, number, fmt):
    mem.set_l(CUR_TEAM, (mem.dseg << 16) | team_off)
    k = _roster_index(mem, team_off, number)
    mem.set_w(CUR_INDEX, k)
    if k >= 0:
        rec = to_int16(team_off + 2 + k * 0xF)
        mem.set_l(CUR_REC, (mem.dseg << 16) | (rec & 0xFFFF))
        out(fmt, mem.far_cstr(mem.ul(rec + 0xB)))


def _pos(mem, code):
    return mem.far_cstr(mem.ul(to_int16(POS_NAMES + code * 4)))


class Slot:
    """The stack slot at bp-34h / bp-32h of the individual sections (2091:1C8A ... 31DA,
    all called from 2091:1B3E at the same depth): the far pointer the kicking section of
    a team without kickers passes as the format. Each section leaves in it the locals it
    has there (offset word, segment word), when it writes them:

        rushers        attempts of the 2nd / 3rd player (unsorted), with 2 / 3 or more
        passing        offset = the data segment's segment, segment = the number of passers
        receivers      attempts of the 18th / 19th player
        interceptions  the 2nd / 3rd index after sorting
        sacks          offset = the 12th index after sorting, segment = sacks of the first
        punt returns, kickoff returns   the 8th / 9th index after sorting
        kicking        the record of the last kicker listed (data segment)
    """

    def __init__(self):
        self.off = None
        self.seg = None

    def set(self, off=None, seg=None):
        if off is not None:
            self.off = off & 0xFFFF
        if seg is not None:
            self.seg = seg & 0xFFFF

    def outside(self, mem):
        """The pointer reaches outside the data segment (the interrupt vector table at
        the start of memory, in every checked game)."""
        if self.off is None or self.seg is None:
            raise NotPorted('kicking section: the stack slot was never written')
        return self.seg != mem.dseg

    def first_byte(self, mem):
        """The first byte of the "format". Outside the data segment the port takes the
        byte as non-zero, as on DOS (DOSBox-X: P0064, P0523): there the vector table
        holds the handlers' addresses. The oracle's emulator has its own vector table
        (vector i = 0000:i) and finds a zero byte in P0523 and P0592 (issue #36)."""
        if self.outside(mem):
            return 0xFF
        return mem.ub(self.off)


def _leave(slot, sec, n, order, keys1):
    """What section sec (n players, sorted order, first keys) leaves in the slot."""
    if sec is RUSHERS:
        slot.set(off=keys1[1] if n >= 2 else None, seg=keys1[2] if n >= 3 else None)
    elif sec is RECEIVERS:
        slot.set(off=keys1[17] if n >= 18 else None, seg=keys1[18] if n >= 19 else None)
    elif sec is INTERCEPTIONS:
        slot.set(off=order[1] if n >= 2 else None, seg=order[2] if n >= 3 else None)
    elif sec is SACKS:
        slot.set(off=order[11] if n >= 12 else None, seg=keys1[0] if n >= 1 else None)
    elif sec in (PUNT_RETURNS, KICK_RETURNS):
        slot.set(off=order[7] if n >= 8 else None, seg=order[8] if n >= 9 else None)


def section(mem, out, sec, team, slot):
    title, head, list1, list2, cnt1, cnt2, size = sec
    base = list1 if team == 1 else list2
    n = mem.sw(cnt1 if team == 1 else cnt2)
    team_off = TEAM1 if team == 1 else TEAM2
    mem.set_l(CUR_TEAM, (mem.dseg << 16) | team_off)
    rec = lambda i: to_int16(base + i * size)          # noqa: E731
    order = []
    if n > 0:
        if sec is PASSING:
            k1 = [mem.sb(rec(i) + 2) for i in range(n)]
            k2 = [mem.sb(rec(i) + 3) for i in range(n)]
        elif sec is SACKS:
            k1 = [mem.sb(rec(i) + 2) for i in range(n)]
            k2 = [0] * n
        elif sec is KICKING:
            k1 = [mem.sb(rec(i) + 4) for i in range(n)]
            k2 = [mem.sb(rec(i) + 5) for i in range(n)]
        else:
            k1 = [mem.sb(rec(i) + 2) for i in range(n)]
            k2 = [mem.sw(rec(i) + 3) for i in range(n)]
        order = sort_players(n, k1, k2)
        _leave(slot, sec, n, order, k1)
    if sec is PASSING:
        slot.set(off=mem.dseg, seg=n)
    out(mem.cstr(title), _name(mem, team))
    out(mem.cstr(head))
    if sec is KICKING and SLOT_PROBE is not None:
        SLOT_PROBE(team, slot.off, slot.seg)
    if n == 0:
        if sec is KICKING:
            _kicking_none(mem, out, team, slot)
        else:
            out(NONE)
        return
    td = 0
    yards = 0
    for i in order:
        r = rec(i)
        sb = lambda o: mem.sb(r + o)                   # noqa: E731
        if sec is PASSING:
            td += sb(6)
            out(b' %-2d  %-2s    %3d  %3d  %3d  %2d  %2d  %3d', sb(0), _pos(mem, sb(1)), sb(2),
                sb(3), mem.sw(r + 4), sb(6), sb(7), sb(8))
            _player_name(mem, out, team_off, sb(0), b'    %s')
        elif sec is SACKS:
            out(b' %-2d  %-2s    %3d', sb(0), _pos(mem, sb(1)), sb(2))
            _player_name(mem, out, team_off, sb(0), b'                           %s')
        elif sec is KICKING:
            out(b' %-2d  %-2s   %3d/%-3d %3d/%-3d  %3d', sb(0), _pos(mem, sb(1)), sb(3), sb(2),
                sb(5), sb(4), mem.sw(r + 6))
            _player_name(mem, out, team_off, sb(0), b'           %s')
            slot.set(off=r, seg=mem.dseg)
        else:
            td += sb(6)
            yards = to_int16(yards + mem.sw(r + 3))
            avg = sf.st32(_k(mem, K_ROW[sec]))[0]
            if sb(2) > 0:
                avg = sf.st32(sf.div(sf.i2d(mem.sw(r + 3)), sf.i2d(sb(2))))[0]
            out(ROW7, sb(0), _pos(mem, sb(1)), sb(2), mem.sw(r + 3), sf.ld32(avg), sb(5), sb(6))
            _player_name(mem, out, team_off, sb(0), b'       %s')
        out(b'\n')
    st = lambda o: mem.sw((STATS_TEAM1 if team == 1 else STATS_TEAM2) + o)     # noqa: E731
    other = lambda o: mem.sw((STATS_TEAM2 if team == 1 else STATS_TEAM1) + o)  # noqa: E731
    if sec is RUSHERS:
        out(b'           ---  ---  ----       --\n')
        out(b'           %3d  %3d  %4.1f       %2d\n', st(0xA), st(0xC),
            sf.div(sf.i2d(st(0xC)), sf.i2d(st(0xA))), td)
    elif sec is PASSING:
        out(b'           ---  ---  ---  --  --\n')
        out(b'           %3d  %3d  %3d  %2d  %2d\n', st(0xE), st(0x10), st(0x14), td, st(0x12))
    elif sec is RECEIVERS:
        out(b'           ---  ---  ----       --\n')
        out(b'           %3d  %3d  %4.1f       %2d\n', st(0x10), st(0x14),
            sf.div(sf.i2d(st(0x14)), sf.i2d(st(0x10))), td)
    elif sec is INTERCEPTIONS:
        out(b'           ---  ---  ----       --\n')
        out(b'           %3d  %3d  %4.1f       %2d\n', other(0x12), yards,
            sf.div(sf.i2d(yards), sf.i2d(other(0x12))), td)
    elif sec is SACKS:
        out(b'           ---\n')
        out(b'           %3d   for %1d yards\n', other(0x16), other(0x18))


def _kicking_none(mem, out, team, slot):
    """2091:3318: fprintf(" *** None ***\\n") without the file (issue #3)."""
    if slot.first_byte(mem) == 0:
        return                                          # an empty format: nothing written
    # the format is not empty: its first output goes to the file number at DS:34C2
    x = ProgramExit(0x8E, 'WRITE')
    x.slot = (slot.seg, slot.off)                       # for the oracle checker (issue #36)
    raise x


def individual(mem, out):
    """2091:1B3E."""
    out(b' Individual Statistical Results\n')
    slot = Slot()
    for sec in (RUSHERS, PASSING, RECEIVERS, INTERCEPTIONS, SACKS, PUNT_RETURNS,
                KICK_RETURNS, KICKING):
        for team in (1, 2):
            section(mem, out, sec, team, slot)
    out(b'\n\n')


# ================================================================== the writer

def write_logs(e, another_game=0x3C62):
    """ov9 2091:0000, called with DS:3C62 (another game) after each logged game."""
    _overlays.enter(e.mem, 9)                  # the thunk to ov9
    mem = e.mem
    _disk_prompt(e)
    if mem.sw(GAME_NO) < mem.sw(GAMES):
        f = _open(e, b'stats.log')
        if f is None:
            raise NotPorted('STATS.LOG cannot be opened (12CA:03D7)')
        mem.set_l(STATS_FILE, mem.malloc(0x14))        # the FILE (a DOS heap address)
        out = Writer(f)
        clear_message(e)
        message(e, b'Updating stats.log file...')
        mem.set_w(GAME_NO, mem.sw(GAME_NO) + 1)
        s1, s2 = get_score(mem, 1), get_score(mem, 2)
        if s1 > s2:
            _st(mem, WINS1, sf.add(_k(mem, K_WIN), _f(mem, WINS1)))
        elif s1 < s2:
            _st(mem, WINS2, sf.add(_k(mem, K_WIN2), _f(mem, WINS2)))
        else:
            _st(mem, WINS1, sf.add(_k(mem, K_TIE), _f(mem, WINS1)))
            _st(mem, WINS2, sf.add(_k(mem, K_TIE2), _f(mem, WINS2)))
        try:
            if mem.sw(GAME_NO) == 1:
                out(b'NFL Challenge Simulation Version %s\n\n', mem.far_cstr(mem.ul(VERSION)))
            out(b'Results from Game %d\n\n', mem.sw(GAME_NO))
            team_section(mem, out, STATS_TEAM1, STATS_TEAM2, s1, s2, True)
            add_totals(mem, SUM1, STATS_TEAM1, SUMSC1, s1)
            add_totals(mem, SUM2, STATS_TEAM2, SUMSC2, s2)
            keep_minimum(mem, MIN1, STATS_TEAM1, MINSC1, s1)
            keep_minimum(mem, MIN2, STATS_TEAM2, MINSC2, s2)
            keep_maximum(mem, MAX1, STATS_TEAM1, MAXSC1, s1)
            keep_maximum(mem, MAX2, STATS_TEAM2, MAXSC2, s2)
            individual(mem, out)
        except ProgramExit:
            raise                                       # the buffer is lost (no fclose)
        f.close()
        mem.free(mem.ul(STATS_FILE))
    if mem.sw(SEASON) != 0 and mem.sw(GAME_NO) >= mem.sw(GAMES):
        mem.set_w(another_game, 0)
        mem.set_w(GAMES, mem.sw(GAME_NO))
    if mem.sw(GAME_NO) < mem.sw(GAMES) and mem.sw(another_game) != 0:
        _disk_prompt(e)
        return
    if mem.sw(SEASON) != 0:
        _disk_prompt(e)
        return
    mem.set_w(another_game, 0)
    mem.set_w(GAMES, mem.sw(GAME_NO))
    if mem.sw(GAME_NO) > 1:
        _write_averages(e)
    _disk_prompt(e)


def _write_averages(e):
    mem = e.mem
    f = _open(e, b'avgstats.log')
    if f is None:
        raise NotPorted('AVGSTATS.LOG cannot be opened (12CA:03D7)')
    mem.set_l(AVG_FILE, mem.malloc(0x14))
    out = Writer(f)
    clear_message(e)
    message(e, b'Updating avgstats.log file...')
    n = mem.sw(GAME_NO)
    out(b'NFL Challenge Simulation Version %s\n\n', mem.far_cstr(mem.ul(VERSION)))
    out(b'%s won %1.1f of %d.0 games played \n', _name(mem, 1), _f(mem, WINS1), n)
    out(b'%s won %1.1f of %d.0 games played \n\n', _name(mem, 2), _f(mem, WINS2), n)
    average(mem, SUM1, SUMSC1, n)
    average(mem, SUM2, SUMSC2, n)
    out(b'Average Results from %d games played \n\n', n)
    team_section(mem, out, SUM1, SUM2, mem.sw(SUMSC1), mem.sw(SUMSC2), False)
    out(b'Minimum Results from %d games played \n\n', n)
    team_section(mem, out, MIN1, MIN2, mem.sw(MINSC1), mem.sw(MINSC2), False)
    out(b'Maximum Results from %d games played \n\n', n)
    team_section(mem, out, MAX1, MAX2, mem.sw(MAXSC1), mem.sw(MAXSC2), False)
    out(b'\n\n')
    f.close()
    mem.free(mem.ul(AVG_FILE))
