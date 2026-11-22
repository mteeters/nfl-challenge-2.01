"""Step 3.12: whole sessions from nothing, in Python, against the reference runs.

    python3 session/check.py jobs/reference.txt ../reference/color0/R [--games 1]
    python3 session/check.py jobs/sweepA.txt ../reference/color0/sweepA --games 2

For each job (name, seed, home, visitor) the session runs in Python as the oracle's
runner plays it (NFL.EXE /l, Color 0, computer coaches, the home team defending to the
right, <games> games) and is compared with the reference run's files:

  <name>.rng        the draws: for each, in order, its site (where the original drew:
                    the trace's caller column for a draw through rand10000 or random_n,
                    else its call column) and the state before it
  <name>.pbp        the play-by-play, line for line (the coin tosses included)
  <name>/STATS.LOG  byte for byte

--args gives the runs' switches after /l ('/A' for reference/color0/advR and advA).
The game folder is $NFL_GAME (default ../game). --jobs N runs N sessions at a time.

The port's line that made each draw names its site in a `# RNG SEG:OFF` comment
(nflchallenge/rngsites.py, written by tools/annotate_rng_sites.py). The first draw whose
site or state differs is reported with both sites and the play-by-play line it came
after: the two games took different paths there. The states alone show little: every
draw advances the same sequence, so one game's states are always the start of the
other's and only the number of draws can differ.

Oracle artifact (issue #36): in P0523 and P0592 of the parity set the emulator writes the
whole STATS.LOG where DOS (and the port) stop with "WRITE"; there the port's file must be
the emulator's cut at its last full 2 KB block, as DOSBox-X left it.
"""
import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from nflchallenge import pbp, rngsites, startup, statslog  # noqa: E402
from nflchallenge.report import NotPorted  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402

GAME = os.environ.get('NFL_GAME', os.path.join(ROOT, 'game'))
ORACLE_ARTIFACT = {'P0523', 'P0592'}           # issue #36


def read_trace(path):
    """[(site, state)] of an oracle .rng trace."""
    out = []
    for line in open(path):
        if line.startswith('#'):
            continue
        _i, wrapper, caller, state = line.split()
        out.append((rngsites.oracle_site(wrapper, caller), int(state)))
    return out


def read_rng(path):
    return [state for _site, state in read_trace(path)]


class Run:
    """A session played in Python: draws [(state, file:line, sites, screen entries before
    it)], pbp lines, STATS.LOG bytes, how it ended, and its screen."""

    def __init__(self, draws, lines, log, end, screen):
        self.draws, self.lines, self.log, self.end, self.screen = draws, lines, log, end, screen

    @property
    def states(self):
        return [d[0] for d in self.draws]

    def __iter__(self):                     # states, lines, log, end, as before
        return iter((self.states, self.lines, self.log, self.end))


def run(seed, home, visitor, games, game_dir=GAME, args=()):
    """The session in Python (a Run; unpacks as states, pbp lines, STATS.LOG bytes, end)."""
    s = None
    rec = rngsites.Recorder(screen_of=lambda: s.e.screen if s else None)
    rng = Rng(on_draw=rec)
    end = 'ok'
    try:
        s = startup.Session(game_dir, seed, home, visitor, args=(b'/l',) + tuple(args), color=0, rng=rng)
        s.start()
        while s.more() and s.games < games:
            s.play(last=s.games + 1 == games)
    except statslog.ProgramExit as x:
        end = 'stopped: %s' % x
    except NotPorted as x:
        end = 'not ported: %s' % x
    lines = pbp.lines(s.e.screen) if s else []
    log = bytes(s.e.files.get(b'STATS.LOG', b'')) if s else b''
    return Run(rec.draws, lines, log, end, s.e.screen if s else None)


def pbp_before(screen, n):
    """(number, text) of the last play-by-play line printed before screen entry n."""
    got = pbp.convert((h, lab, t) for (h, t), lab in list(zip(screen.log, screen.labels))[:n])
    return len(got), (got[-1] if got else '')


def compare_draws(r, want):
    """None if Python's draws are the oracle's (same sites, same states), else a text
    naming the first draw that differs, both sites and the pbp line before it."""
    for i, ((state, where, sites, n), (site, ostate)) in enumerate(zip(r.draws, want)):
        if state != ostate or (sites and site not in sites):
            k, text = pbp_before(r.screen, n) if r.screen else (0, '')
            return 'draw %d differs: Python %s at %s%s / oracle %s%s; after pbp line %d %r' % (
                i, '/'.join(sorted(sites)) or '(no # RNG comment)', where,
                '' if state == ostate else ' state %d' % state, site,
                '' if state == ostate else ' state %d' % ostate, k, text)
    if len(r.draws) != len(want):
        i = min(len(r.draws), len(want))
        more, who = (r.draws, 'Python') if len(r.draws) > len(want) else (None, 'the oracle')
        tail = ''
        if more is not None:
            tail = ': Python %s at %s' % ('/'.join(sorted(more[i][2])) or '?', more[i][1])
        else:
            tail = ': oracle %s' % want[i][0]
        k, text = pbp_before(r.screen, r.draws[-1][3] if r.draws else 0) if r.screen else (0, '')
        return '%d draws agree, then only %s draws (%d / %d)%s; Python after pbp line %d %r' % (
            i, who, len(r.draws), len(want), tail, k, text)
    return None


def first_difference(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return None if len(a) == len(b) else min(len(a), len(b))


def check(name, seed, home, visitor, ref, games, args=()):
    r = run(seed, home, visitor, games, args=args)
    states, lines, log, end = r
    want_rng = read_trace(os.path.join(ref, name + '.rng'))
    want_pbp = open(os.path.join(ref, name + '.pbp'), encoding='utf-8').read().splitlines()
    want_log = open(os.path.join(ref, name, 'STATS.LOG'), 'rb').read()
    bad = []
    if name in ORACLE_ARTIFACT:
        want_log = want_log[:len(want_log) // 2048 * 2048]
        if not end.startswith('stopped'):
            bad.append('did not stop as DOS does (#36)')
    d = compare_draws(r, want_rng)
    if d:
        bad.append(d)
    i = first_difference(lines, want_pbp)
    if i is not None:
        bad.append('pbp from line %d: %r / %r' % (i + 1, lines[i] if i < len(lines) else None,
                                                  want_pbp[i] if i < len(want_pbp) else None))
    if log != want_log:
        bad.append('STATS.LOG (%d / %d bytes)' % (len(log), len(want_log)))
    status = 'identical' if not bad else 'DIFFERENT: ' + '; '.join(bad)
    return not bad, '%s %s (%d draws, %d pbp lines, %d bytes; %s)' % (
        name, status, len(states), len(lines), len(log), end)


def _check(job):
    return check(*job)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('jobs')
    ap.add_argument('ref')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--jobs', dest='workers', type=int, default=1)
    ap.add_argument('--args', default='', help="switches after /l, as the runs had them (e.g. '/A')")
    a = ap.parse_args()
    work = []
    for line in open(a.jobs):
        line = line.split('#')[0].strip()
        if not line:
            continue
        name, seed, home, visitor = line.split()
        if a.only and name not in a.only:
            continue
        work.append((name, int(seed), home, visitor, a.ref, a.games, tuple(x.encode() for x in a.args.split())))
    ok = 0
    with ProcessPoolExecutor(a.workers) as pool:
        for same, text in pool.map(_check, work):
            ok += same
            print(text, flush=True)
    n = len(work)
    print('%d of %d sessions identical' % (ok, n))
    sys.exit(0 if ok == n else 1)


if __name__ == '__main__':
    main()
