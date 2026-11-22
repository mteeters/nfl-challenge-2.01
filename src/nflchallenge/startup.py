"""A whole session from nothing: the start-up (main, root 0000:0000, and the set-up
overlay ov10 196D:0000), the coin toss, the games, STATS.LOG and the way from one game
to the next.

    Session(game_dir, seed, home, visitor, args)
        .start()        196D:0000 and main() up to the loop of games (0000:02E4)
        .play()         one game: 12CA:0000, play_game, the STATS.LOG writer and the
                        rest of 0031:0458 (the next game's coin toss)
    run_session(...)    start() and play() for a number of games

What is ported is what the original leaves in memory and what it prints for the
play-by-play; as in the steps before, the screen's drawing is not kept. The original's
order (EXE-relative addresses):

    196D:2FF3  CONFIG.NFL                          loaders.load_config
    1553:00A3  the generator seeded from SEED.NFL, the virtual clock reset (NFL_DET)
    196D:0DDA  the title screen, then delay(50)    (screen and key waits: not ported)
    196D:011E  the command-line switches           parse_switches
    196D:0000  /l: DS:3C74 = 1, DS:4EFD = 0, DS:4EFF = DS:4F01; /i: DS:41C7 = 1
    196D:091E  the season sums of STATS.LOG cleared  clear_season
    196D:0AB7  the team selection (196D:3B11) and the coin toss (196D:58B2)
    0000:000F  DS:5168 = Delay / 100; Color 0: graphics off, no instant replay
    1553:00A3  seeded again (the same state), the clock reset again
    196D:0075  the field's images (images.py) and 37 draws: DS:8778
    0AAB:000C  the three screen files g, h, i      (DS:66D5 ... 66F7)
    1DCA:0000  timeout window, three timeouts each
    196D:0000  ov3: the menu screens               loaders.load_menus
    1A6D:4317 / 1A6D:0003  the injury window and the roster screen's state
    203D:0009 ... 2149:0002  PBP.NFL, PLYB.NFL, PLS.NFL, CURVES.NFL
    196D:0000  ov0: the two team files, each with its special-teams pick
    1A6D:08CE  the roster screens of both teams (buffers and their text)
    1A09:0ECA  the screen file of the penalty window
    0000:02E4  while DS:3C62 (another game): 12CA:0000, play_game
"""
from . import coach
from . import game
from . import gametime
from . import images
from . import loaders as L
from . import overlays
from . import roster
from . import specials
from . import statslog
from .engine import Engine
from .fieldview import set_offense
from .gametime import DSClock
from .memory import Memory
from .report import NotPorted
from .rng import Rng, to_int16

# switches and session (196D:011E)
ADVANCED1, ADVANCED2 = 0x44A2, 0x44A0
SW_REPLAY, SW_LOG, SW_TABLE = 0x4FBD, 0x4FBB, 0x4FB9
RESUME, SEASON, RESUME_SLOT = 0x4FB5, 0x4FB3, 0xB12C
STATS_ON, GAMES_DONE, GAMES_MAX, GAMES_DEFAULT = 0x3C74, 0x4EFD, 0x4EFF, 0x4F01
INSTANT_REPLAY = 0x41C7
GRAPHICS_ON = 0x41A7
DELAY_100 = 0x5168
OPT_FAST, OPT_NO_DELAY = gametime.OPT_FAST, gametime.OPT_NO_DELAY

# the coin toss (196D:58B2)
TOSS_CALLER, TOSS_OTHER = 0xB2C8, 0xB2CC       # far pointers to the two names
TOSS_LEN1, TOSS_LEN2 = 0xB2C4, 0xB2C6          # their lengths
SIDE_NAMES = 0x5013                             # far pointers to "HEADS", "TAILS"
COIN_FILES = (0x3B4A, 0x3B4C, 0x3B4E)           # "O", "P", "Q": the coin's pictures
KICKOFF_TEAM, KICKOFF_DIR = 0x842D, 0x842F
DIR1, DIR2 = L.DIR1, L.DIR2
COACH1, COACH2 = L.COACH1, L.COACH2

# main()
DICE = 0x8778                                   # 37 random_n(6) at start-up
FIELD_SCREENS = ((0x045E, 0x66D5, 0x66D7, 0x66D9), (0x0460, 0x66F1, 0x66F3, 0x66E5),
                 (0x0462, 0x66F5, 0x66F7, 0x66E9))
IMAGE_FLAG = 0x4116
PENALTY_SCREEN = 0x1AFD                         # 1A09:0ECA, the file name
NEW_TEAMS = 0x41DD                              # far pointer: "Do you wish to pick new teams (y/n)?"
ANOTHER_GAME = game.ANOTHER_GAME


def parse_switches(mem, args):
    """196D:011E: '/' and the switch's letter, either case; the rest of the argument is
    ignored (but /r's digit)."""
    for a in args:
        if not a.startswith(b'/') or len(a) < 2:
            continue
        c = chr(a[1]).lower()
        if c == 'a':
            mem.set_w(ADVANCED1, 1)
            mem.set_w(ADVANCED2, 1)
        elif c == 'd':
            pass
        elif c == 'i':
            mem.set_w(SW_REPLAY, 1)
        elif c == 'l':
            mem.set_w(SW_LOG, 1)
        elif c == 'r':
            if mem.sw(SEASON) == 0:
                mem.set_w(RESUME, 1)
                slot = (a[2] if len(a) > 2 else 0) - 0x30
                mem.set_w(RESUME_SLOT, slot if 1 <= slot <= 9 else 0)
        elif c == 's':
            if mem.sw(RESUME) == 0:
                mem.set_w(SEASON, 1)
        elif c == 't':
            mem.set_w(SW_TABLE, 1)


def _fill(mem, at, value):
    """196D:09DF: 21 words."""
    for k in range(0x15):
        mem.set_w(at + k * 2, value)


def clear_season(mem):
    """196D:091E: the games and wins (floats), the sums, minima (9999) and maxima (-9999)
    STATS.LOG keeps over the session."""
    mem.set_l(statslog.WINS1, 0)               # 0.0 as a float
    mem.set_l(statslog.WINS2, 0)
    _fill(mem, 0xB030, 0)
    _fill(mem, 0xB006, 0)
    mem.set_w(0xB05C, 0)
    mem.set_w(0xB05A, 0)
    _fill(mem, 0xB088, 0x270F)
    _fill(mem, 0xB05E, 0x270F)
    mem.set_w(0xB0B4, 0x270F)
    mem.set_w(0xB0B2, 0x270F)
    _fill(mem, 0xB0E0, -0x270F)
    _fill(mem, 0xB0B6, -0x270F)
    mem.set_w(0xB10C, -0x270F)
    mem.set_w(0xB10A, -0x270F)


def _wait_length(mem):
    """The wait after the toss: 30 tenths, 20 with "fast", 10 with "fast" and "no delay"."""
    if mem.sw(OPT_FAST) == 0:
        return 0x1E
    return 0xA if mem.sw(OPT_NO_DELAY) else 0x14


class Session:
    def __init__(self, game_dir, seed, home, visitor, args=(b'/l',), color=None, rng=None):
        self.game_dir = game_dir
        self.seed = seed
        self.home, self.visitor = home, visitor
        self.args = [a.encode('latin-1') if isinstance(a, str) else a for a in args]
        self.color = color
        mem = Memory.initial()
        self.e = Engine(mem, rng if rng is not None else Rng(), DSClock(mem))
        self.e.files = {}
        self.games = 0

    # ---- small pieces
    def _seed(self):
        """1553:00A3 (NFL_DET): the state from SEED.NFL; init.asm resets the clock."""
        self.e.rng.seed(self.seed)
        self.e.clock.reset()

    def _delay(self, n):
        gametime.delay(self.e.mem, self.e.clock, n)

    def _toss_print(self, text, row, col):
        self.e.screen.print_event('toss', text, row, col)

    # ---- 196D:58B2
    def coin_toss(self, first):
        e, mem = self.e, self.e.mem
        if mem.sw(RESUME) != 0:
            raise NotPorted('coin toss of a resumed game (/r)')
        if first:
            mem.set_l(TOSS_CALLER, mem.ul(L.LEAGUE_SHORT + mem.sw(L.VISITOR_INDEX) * 4))
            mem.set_l(TOSS_OTHER, mem.ul(L.LEAGUE_SHORT + mem.sw(L.HOME_INDEX) * 4))
        else:
            mem.set_l(TOSS_CALLER, mem.ds_ptr(L.NAME2))      # 12CA:0042(2)
            mem.set_l(TOSS_OTHER, mem.ds_ptr(L.NAME1))
        mem.set_w(TOSS_LEN1, len(mem.far_cstr(mem.ul(TOSS_CALLER))))
        mem.set_w(TOSS_LEN2, len(mem.far_cstr(mem.ul(TOSS_OTHER))))
        call = self._call()
        n1 = mem.sw(TOSS_LEN1)
        self._toss_print(b'The ', 13, 0x1A)
        self._toss_print(mem.far_cstr(mem.ul(TOSS_CALLER)), 13, 0x1E)
        self._toss_print(b'call', 0xD, n1 + 0x1F)
        self._toss_print(mem.far_cstr(mem.ul(SIDE_NAMES + call * 4)), 0xD, n1 + 0x24)
        self._toss_print(b'...', 0xD, n1 + 0x29)
        # the coin's three pictures (130A:0AB0), read with the box style off
        mem.set_w(L.G_5166, 0)
        coin = [L.read_screen(mem, self.game_dir, mem.cstr(f))[0] for f in COIN_FILES]
        mem.set_w(L.G_5166, 1)
        flips = e.rng.random_n(0xE) + 0xA                   # RNG 196D:5AC6
        for _k in range(flips):                             # heads or tails, then the edge
            self._delay(1)
            self._delay(1)
        if flips % 2 == 0:
            side = 0
            self._toss_print(b'It is HEADS', 20, 53)
        else:
            side = 1
            self._toss_print(b'It is TAILS', 20, 53)
        if call == side:            # the visitors win
            winner, name_len, coach_ = 2, mem.sw(TOSS_LEN1), mem.sw(COACH2)
        else:
            winner, name_len, coach_ = 1, mem.sw(TOSS_LEN2), mem.sw(COACH1)
        receive = self._choice(winner, name_len, coach_)
        kicks = 1 if (receive == 1 and winner == 2) or (receive == 0 and winner == 1) else 2
        if (kicks == 1 and mem.sw(DIR1) == 1) or (kicks == 2 and mem.sw(DIR2) == 1):
            d = -1
        else:
            d = 1
        mem.set_w(KICKOFF_TEAM, kicks)
        mem.set_w(KICKOFF_DIR, d)
        for p in reversed(coin):
            mem.free(p)
        if first or mem.sw(SEASON) != 0:                     # the league's names
            for k in range(mem.sw(L.LEAGUE_COUNT) - 1, -1, -1):
                for table in (L.LEAGUE_SHORT, L.LEAGUE_LONG):
                    p = mem.ul(table + k * 4)
                    if p:
                        mem.free(p)

    def _call(self):
        """196D:5D87: the visitors call (0 heads, 1 tails)."""
        mem = self.e.mem
        if mem.sw(COACH2) != 2:
            raise NotPorted('coin toss: a human coach calls')
        return self.e.rng.random_n(2)                       # RNG 196D:5DA5

    def _choice(self, winner, name_len, coach_):
        """196D:5EC0: the winner's name, "win the toss !"; a computer receives (1)."""
        mem = self.e.mem
        n = 0x1E
        if mem.sw(OPT_FAST) != 0:
            n = 0xA if mem.sw(OPT_NO_DELAY) else 0x14
        fast = mem.sw(OPT_FAST)
        mem.set_w(OPT_FAST, 0)
        self._delay(n)
        mem.set_w(OPT_FAST, fast)
        name = mem.ul(TOSS_OTHER if winner == 1 else TOSS_CALLER)
        self._toss_print(mem.far_cstr(name), 12, 0x1D)
        self._toss_print(b'win the toss !', 0xC, name_len + 0x1E)
        if coach_ != 2:
            raise NotPorted('coin toss: a human coach chooses')
        self._toss_print(b'and Elect to Receive', 14, 0x1E)
        self._delay(0xA)
        return 1

    def _toss_with_wait(self, first):
        """196D:0AB7 / 0B24's ending: the toss with "fast" off, then a wait."""
        mem = self.e.mem
        n = _wait_length(mem)
        fast = mem.sw(OPT_FAST)
        mem.set_w(OPT_FAST, 0)
        self.coin_toss(first)
        self._delay(n)
        mem.set_w(OPT_FAST, fast)

    # ---- 196D:0000 and main()
    def start(self):
        e, mem, gd = self.e, self.e.mem, self.game_dir
        if not L.load_config(mem, gd):
            raise L.LoadError('CONFIG.NFL not found: the original asks for the display settings on screen')
        if self.color is not None:            # the oracle's runner rewrites CONFIG.NFL
            mem.set_w(L.CFG_COLOR, self.color)
        self._seed()
        if mem.sw(L.CFG_COLOR) != 0:
            raise NotPorted('Color %d: the graphics set-up (196D:1B59)' % mem.sw(L.CFG_COLOR))
        mem.set_w(L.G_5166, 0)
        mem.set_w(L.G_5166, 1)                # around the title screen (196D:0DDA)
        self._delay(50)
        parse_switches(mem, self.args)
        if mem.sw(RESUME) != 0 or mem.sw(SEASON) != 0:
            raise NotPorted('/r and /s (a saved game, a season)')
        if mem.sw(SW_LOG) == 1:
            mem.set_w(STATS_ON, 1)
            mem.set_w(GAMES_DONE, 0)
            mem.set_w(GAMES_MAX, mem.sw(GAMES_DEFAULT))
        if mem.sw(SW_REPLAY) == 1:
            mem.set_w(INSTANT_REPLAY, 1)
        clear_season(mem)
        # 196D:0AB7: the teams, the toss
        n = _wait_length(mem)
        fast = mem.sw(OPT_FAST)
        mem.set_w(OPT_FAST, 0)
        L.load_league(mem, gd)
        L.select_teams(mem, L.team_index(mem, self.home), L.team_index(mem, self.visitor))
        self.coin_toss(True)
        self._delay(n)
        mem.set_w(OPT_FAST, fast)
        # main()
        mem.set_w(DELAY_100, to_int16(int(mem.sw(L.CFG_DELAY) / 0x64)))
        mem.set_w(GRAPHICS_ON, 0)
        mem.set_w(INSTANT_REPLAY, 0)
        self._seed()
        images.load_images(mem, gd)                          # 196D:0075
        for k in range(0x25):
            mem.set_b(DICE + k, e.rng.random_n(6) & 0xFF)    # RNG 196D:009F
        mem.set_w(IMAGE_FLAG, 0)                             # 0AAB:000C
        for name, rows, cols, ptr in FIELD_SCREENS:
            p, r, c = L.read_screen(mem, gd, mem.cstr(name))
            mem.set_w(rows, r)
            mem.set_w(cols, c)
            mem.set_l(ptr, p)
        mem.set_w(0xAE1C, 0x14)                              # 1DCA:0000
        mem.set_w(0xAE1E, 40)
        mem.set_w(0xAE20, 22)
        mem.set_w(coach.TIMEOUTS1, 3)
        mem.set_w(coach.TIMEOUTS2, 3)
        L.load_menus(mem, gd)
        mem.set_w(roster.INJ_WIN_H, 4)                       # 1A6D:4317
        mem.set_w(roster.INJ_WIN_W, 40)
        roster_state(mem)                                    # 1A6D:0003
        self._disk_prompt()
        L.load_pbp(mem, gd)
        L.load_playbook(mem, gd)
        L.load_play_lists(mem, gd)
        L.load_curves(mem, gd)
        mem.set_w(L.TEAM1, 1)
        mem.set_w(L.TEAM2, 2)
        L.load_team(mem, gd, L.TEAM1)
        L.load_team(mem, gd, L.TEAM2)
        overlays.enter(mem, 0)                               # 1A6D:08CE (ov0)
        roster_screen(e, L.TEAM1)
        roster_screen(e, L.TEAM2)
        self._disk_prompt()
        overlays.enter(mem, 7)                               # 1A09:0ECA (ov7)
        p, rows, cols = L.read_screen(mem, gd, mem.cstr(PENALTY_SCREEN))
        mem.set_w(0xAE10, rows)
        mem.set_w(0xAE12, cols)
        mem.set_l(0xAE04, p)
        mem.set_l(0xAE08, p)
        mem.set_w(0xAE18, rows)
        mem.set_w(0xAE1A, cols)
        mem.set_w(0xAE0C, 0xD)
        mem.set_w(0xAE0E, 0)
        mem.set_w(0xAE14, 13)
        mem.set_w(0xAE16, to_int16(80 - cols))

    def _disk_prompt(self):
        """12CA:0342: with Special set, "Place ... Disk in drive" and a key."""
        if self.e.mem.sw(L.CFG_SPECIAL) != 0:
            raise NotPorted('Special: the disk prompt waits for a key')

    # ---- the games
    def more(self):
        return self.e.mem.sw(ANOTHER_GAME) != 0

    def play(self, last=False):
        """12CA:0000, play_game (0031:000F) to its end. last: stop when STATS.LOG has been
        written (where the oracle's runs stop), before the next game's coin toss."""
        e, mem = self.e, self.e.mem
        team = mem.sw(KICKOFF_TEAM)
        set_offense(mem, team)
        specials.set_dirs(mem, team, mem.sw(KICKOFF_DIR))
        game.play_game(e)
        self.games += 1
        if mem.sw(STATS_ON) == 1:
            statslog.write_logs(e)
        if last or mem.sw(ANOTHER_GAME) == 0:
            return
        if mem.sw(SEASON) != 0:
            raise NotPorted('the next game of a season')
        # "Do you wish to pick new teams (y/n)?": the computers wait, then answer no
        coach.message(e, mem.far_cstr(mem.ul(NEW_TEAMS)))
        if mem.sw(COACH1) != 2 or mem.sw(COACH2) != 2:
            raise NotPorted('"pick new teams": waiting for a key (human coach)')
        coach.clear_message(e)
        reset_depth_chart(e, L.TEAM1)
        reset_depth_chart(e, L.TEAM2)
        self.next_toss()

    def next_toss(self):
        """196D:0B24: the teams' screen and the toss of the next game."""
        overlays.enter(self.e.mem, 10)
        self._toss_with_wait(False)


def roster_state(mem):
    """1A6D:0003."""
    mem.set_b(0x4540, 1)
    mem.set_b(0x4541, 1)
    for off, v in ((0x8549, 0), (0x854B, 1), (roster.INJ_COUNT, 0), (0x8603, 0),
                   (0x8551, 0), (0x8553, 0), (0x8555, 0), (0x8557, 0), (0x8543, 0),
                   (0x8545, 0), (0x863F, -1), (0x8641, -1), (0x4542, 0), (0x4544, 0),
                   (0x854D, 0x31), (0x854F, 0x31)):
        mem.set_w(off, v)


ROSTER_BUFFERS = 0x4518         # per side: 5 far pointers (0x24C, 3 x 0x6E4, 0x2AE bytes)


def roster_screen(e, team):
    """1A6D:08EE: the team's roster screen drawn into its off-screen buffers (allocated
    the first time): a row per player, the injured players' status, the depth-chart
    labels."""
    mem = e.mem
    side = 0 if roster.side_of(mem, team) == 0 else 1          # 120E:0541
    index = 0 if mem.sw(team) == 1 else 1
    n = mem.sw(L.ROSTER1 if index == 0 else L.ROSTER2)
    mem.set_w(L.ROSTER_MAX, n)
    buf = ROSTER_BUFFERS + side * 0x14
    if mem.ul(buf) == 0:
        for k, size in enumerate((0x24C, 0x6E4, 0x6E4, 0x6E4, 0x2AE)):
            mem.set_l(buf + k * 4, mem.malloc(size))
    for player in range(n):
        hurt = roster.is_injured(mem, index, player)
        if not hurt:
            e.screen.set_color(6 if player % 2 == 0 else 2)  # 1A6D:3CCB
        else:
            e.screen.set_color(0xF)
        roster.draw_row(e, team, player, side)
        if hurt:
            roster.draw_status(e, player, side, index)
    e.screen.set_color(0xC)
    col = 0
    for k in range(0x22):
        if k == 0xE:
            e.screen.set_color(3)
        elif k == 0x1E:
            e.screen.set_color(5)
            col = 5
        row = mem.sb(team + 0x2E1 + k)
        if k in (0x1C, 0x1D) or (k == 0x21 and roster.depth_name2(mem, team, k) != 0):
            label = roster.depth_name2(mem, team, k)
        else:
            label = roster.depth_name(mem, k)
        e.screen.print_at(roster._text(mem, label), row, col)


def reset_depth_chart(e, team):
    """1A6D:4E13: no one injured; the starting places and the special teams as kept at
    the start of the game (game.save_lineups), and the roster screen redrawn."""
    mem = e.mem
    overlays.enter(mem, 0)
    index = 0 if mem.sw(team) == 1 else 1
    for k in range(mem.sw(roster.INJ_COUNT + index * 2)):
        mem.set_w(roster.INJ_PLAYER + index * 0x14 + k * 2, 0)
        mem.set_w(roster.INJ_RETURN + index * 0x14 + k * 2, 0)
        mem.set_w(roster.INJ_POSITION + index * 0x14 + k * 2, 0)
    mem.set_w(roster.INJ_COUNT + index * 2, 0)
    p = game.LINEUP_SAVE1 + index * 0x2C
    for k in range(0x22):
        mem.set_b(team + 0x2E1 + k, mem.ub(p))
        p += 1
    for k in range(0xA):
        mem.set_w(L.SPECIAL_TEAMS + index * 0x14 + k * 2, mem.ub(p))
        p += 1
    roster_screen(e, team)


def run_session(game_dir, seed, home, visitor, games=1, args=(b'/l',), color=None,
                rng=None, after_game=None):
    """start() and play() until games games have been played (or the original's session
    ends); after_game(session) after each."""
    s = Session(game_dir, seed, home, visitor, args, color, rng)
    s.start()
    while s.more() and s.games < games:
        s.play(last=s.games + 1 == games)
        if after_game:
            after_game(s)
    return s
