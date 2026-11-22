"""Play one of the ten reference games in Python, from the original's state at the start
of the game, and print its play-by-play and score.

    python3 tools/play_recorded.py R01          (R01-R10; --all prints every text line)
    python3 tools/play_recorded.py R01 --stats [FILE]
                                                also write the game's STATS.LOG (to FILE,
                                                default R01-STATS.LOG) with the ported
                                                writer, and compare it with the reference

The play-by-play lines are nflchallenge.pbp's, the same as the reference run's .pbp file
(reference/color0/R/R01.pbp) apart from its first line, the opening coin toss, which the
set-up before play_game shows.

The game's starting state - teams, rosters, options, the generator's seed state, all
that the original's set-up screens and main() leave in memory before play_game - is
taken here from tests/data/game_snaps.txt.gz (recorded from the original, step 3.10);
tools/play.py plays a session from nothing instead (step 3.12): the data segment bytes the game reads before writing them, and the
far memory it reads (team and play names). From there the whole game is Python
(game.play_game): every snap, every coach decision, every random draw and clock read.
At the end the script compares the result with the original's game.
"""
import gzip
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from nflchallenge import game, pbp, statslog  # noqa: E402
from nflchallenge.engine import Engine  # noqa: E402
from nflchallenge.gametime import DSClock  # noqa: E402
from nflchallenge.memory import DSEG, Memory  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402

DATA = os.path.join(ROOT, 'tests', 'data', 'game_snaps.txt.gz')
STATS_DATA = os.path.join(ROOT, 'tests', 'data', 'statslog_snaps.txt.gz')
RNG_STATE = range(0xB2D0, 0xB2D4)


def _bytes(field):
    out = {}
    for part in field.split():
        off, hexs = part.split(':')
        for k, v in enumerate(bytes.fromhex(hexs)):
            out[int(off, 16) + k] = v
    return out


def _unescape(s):
    return re.sub(r'\\x([0-9A-F]{2})', lambda m: chr(int(m.group(1), 16)), s).encode('latin-1')


def read_game(name):
    """The recorded pieces of one game: load segment, pieces, ignored offsets."""
    text = gzip.decompress(open(DATA, 'rb').read()).decode('ascii')
    pieces, load, ignored, cur = [], None, set(), None
    for line in text.splitlines():
        tag, _, rest = line.partition(' ')
        if tag == 'X':
            for r in rest.split():
                a, b = (int(x, 16) for x in r.split('-'))
                ignored.update(range(a, b + 1))
        elif tag == '#' and rest[:1] == 'R':
            cur = rest.split()[0] == name
        elif not cur:
            continue
        elif tag == 'L':
            load = int(rest, 16)
        elif tag == 'S':
            _code, rin, rout = rest.split()
            pieces.append({'rng': int(rin, 16), 'rng_after': int(rout, 16), 'in': {},
                           'far': {}, 'out': {}, 'text': []})
        elif tag in ('I', 'F', 'O'):
            pieces[-1][{'I': 'in', 'F': 'far', 'O': 'out'}[tag]] = _bytes(rest)
        elif tag == 'T':
            hook, _, t = rest.partition(' ')
            pieces[-1]['text'].append((int(hook), _unescape(t)))
    if not pieces:
        raise SystemExit('no game %s in %s' % (name, DATA))
    return load, pieces, ignored


class GameMemory(Memory):
    """The data segment, and far memory by linear address as the traced game had it."""

    def __init__(self, load):
        super().__init__(Memory.initial().ds)
        self.dseg = (DSEG + load) & 0xFFFF
        self.far = bytearray(0x100000)

    def _block(self, ptr):
        seg, off = ptr >> 16, ptr & 0xFFFF
        if seg == self.dseg:
            return self.ds, off
        return self.far, seg * 16 + off


def starting_state(load, pieces):
    """The data segment at play_game's entry: every byte the game reads before it writes
    it, at its first read (later records of a byte the game wrote are its own values)."""
    mem = GameMemory(load)
    seen = set()
    for p in pieces:
        for off, v in p['in'].items():
            if off not in seen:
                mem.ds[off] = v
        seen |= set(p['in']) | set(p['out'])
        for off, v in p['far'].items():
            mem.far[off] = v
    return mem


def expected_end(load, pieces):
    """The original's data segment at the end, the recorded pieces applied in order."""
    ds = bytearray(Memory.initial().ds)
    for p in pieces:
        for off, v in p['in'].items():
            ds[off] = v
        for off, v in p['out'].items():
            ds[off] = v
    return ds


def writer_reads(name):
    """The data segment bytes and far bytes (player names) the STATS.LOG writer reads,
    as the original had them at the call (tests/data/statslog_snaps.txt.gz): the session's
    counters and season sums the game itself never touches, and names it never printed."""
    text = gzip.decompress(open(STATS_DATA, 'rb').read()).decode('ascii')
    cur, ds, far = False, {}, {}
    for line in text.splitlines():
        tag, _, rest = line.partition(' ')
        if tag == '#' and rest[:1] in 'RP':
            cur = rest.split()[0] == name
        elif cur and tag == 'I':
            ds = _bytes(rest)
        elif cur and tag == 'F':
            far = _bytes(rest)
    return ds, far


def write_stats(e, name, path):
    mem = e.mem
    # where the game wrote a byte the recorded value is the same as Python's (the game
    # matched); the others are the session's state the game never touched
    ds, far = writer_reads(name)
    for off, v in ds.items():
        mem.ds[off] = v
    for off, v in far.items():
        mem.far[off] = v
    e.files = {}
    try:
        statslog.write_logs(e)
        stopped = ''
    except statslog.ProgramExit as x:
        stopped = ' (the game stops here: %s)' % x
    log = bytes(e.files.get(b'STATS.LOG', b''))
    open(path, 'wb').write(log)
    ref = os.path.join(ROOT, 'reference', 'color0', 'R', name, 'STATS.LOG')
    same = os.path.isfile(ref) and open(ref, 'rb').read() == log
    print('STATS.LOG written to %s: %d bytes%s, %s' % (
        path, len(log), stopped, 'identical to the reference run\'s' if same else 'DIFFERENT from the reference'))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    show_all = '--all' in sys.argv
    name = (args or ['R01'])[0].upper()
    stats_path = None
    if '--stats' in sys.argv:
        stats_path = args[1] if len(args) > 1 else '%s-STATS.LOG' % name
    load, pieces, ignored = read_game(name)
    mem = starting_state(load, pieces)
    rng = Rng()
    rng.state = pieces[0]['rng']
    e = Engine(mem, rng, DSClock(mem))     # the clock the start-up seeding reset (step 3.3)
    home = mem.cstr(0x83CF).decode('latin-1')
    visitor = mem.cstr(0x8400).decode('latin-1')
    score = lambda: '%s %d, %s %d' % (visitor, mem.sw(game.SCORE2), home, mem.sw(game.SCORE1))  # noqa: E731
    done = [0]
    text = []

    def checkpoint(where):
        new = list(zip(e.screen.log[done[0]:], e.screen.labels[done[0]:]))
        done[0] = len(e.screen.log)
        if show_all:
            for (h, t), lab in new:
                print('  [%d%s] %s' % (h, ' ' + lab if lab else '', t.decode('cp437')))
        else:
            for line in pbp.convert((h, lab, t) for (h, t), lab in new):
                print('  ' + line)
        q = mem.sw(game.QUARTER)
        if where == 'quarter':
            print()
            print('== %s ==' % ('Overtime' if q == 5 else 'Quarter %d' % q))
        elif where == 'quarter_end':
            print('-- end of %s: %s' % ('overtime' if q == 5 else 'quarter %d' % q, score()))
    e.checkpoint = checkpoint

    print('%s: %s at %s, played in Python from the original\'s state at kickoff' % (name, visitor, home))
    game.play_game(e)
    print()
    print('Final: %s' % score())

    want = expected_end(load, pieces)
    text = [t for p in pieces for t in p['text']]
    diff = [o for o in range(0x10000) if mem.ds[o] != want[o] and o not in ignored and o not in RNG_STATE]
    same = not diff and rng.state == pieces[-1]['rng_after'] and e.screen.log == text
    print('Compared with the original: %s (%d text lines, %d clock reads, generator %08X)' % (
        'identical' if same else 'DIFFERENT (%d bytes)' % len(diff), len(e.screen.log),
        e.clock.reads, rng.state))
    if stats_path:
        write_stats(e, name, stats_path)
    sys.exit(0 if same else 1)


if __name__ == '__main__':
    main()
