"""Find, check or write the `# RNG SEG:OFF` comments that name each draw's site.

    python3 tools/annotate_rng_sites.py            check the comments against the reference sets
    python3 tools/annotate_rng_sites.py --write    also write the missing or wrong ones
    python3 tools/annotate_rng_sites.py --sets R advR --jobs 8

Every session of the reference sets (reference/color0: R, sweepA, advR, advA) is played
in Python from nothing (as oracle/session/check.py plays it) with a recorder on the
generator. Those sessions are identical to the oracle's draw for draw, so draw i of the
port was made where the oracle's trace says draw i was made: the port's line that drew it
(nflchallenge.rngsites.python_site) gets the oracle's site of that draw. A session whose
generator sequence differs is reported and not used.

Each line that drew must have one site, or a comment naming all of its sites
(`# RNG A/B`). With --write, a line that draws itself at several sites (a helper drawing
for several callers) gets `# RNG caller`, and a run again puts the sites on the callers;
a line that drew at several sites through a helper (one that draws twice) gets them all. Lines that draw but were never reached by the sets are listed.
"""
import argparse
import collections
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'nflchallenge')
sys.path.insert(0, os.path.join(ROOT, 'src'))
from nflchallenge import rngsites, startup, statslog  # noqa: E402
from nflchallenge.report import NotPorted  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402

GAME = os.environ.get('NFL_GAME', os.path.join(ROOT, 'game'))
SETS = {'R': ('reference.txt', 1, ()), 'sweepA': ('sweepA.txt', 2, ()),
        'advR': ('reference.txt', 1, (b'/A',)), 'advA': ('sweepA.txt', 2, (b'/A',))}
DRAW = re.compile(r'\.(?:rand10000|random_n|rand)\(')
COLUMN = 57


def jobs(name):
    for line in open(os.path.join(ROOT, 'oracle', 'jobs', name)):
        line = line.split('#')[0].strip()
        if line:
            n, seed, home, visitor = line.split()
            yield n, int(seed), home, visitor


def play(job):
    """(set, name, problem or None, {file:line: Counter(site)}) for one session."""
    sub, (name, seed, home, visitor) = job
    _jobs, games, args = SETS[sub]
    rec = rngsites.Recorder()
    try:
        s = startup.Session(GAME, seed, home, visitor, args=(b'/l',) + args, color=0,
                            rng=Rng(on_draw=rec))
        s.start()
        while s.more() and s.games < games:
            s.play(last=s.games + 1 == games)
    except (statslog.ProgramExit, NotPorted):
        pass
    ref = [line.split() for line in open(os.path.join(ROOT, 'reference', 'color0', sub, name + '.rng'))
           if not line.startswith('#')]
    if rec.states != [int(r[3]) for r in ref]:
        return sub, name, 'generator sequence differs from the reference', {}
    found = collections.defaultdict(collections.Counter)
    for (_state, where, _sites, _n), r in zip(rec.draws, ref):
        found[where][rngsites.oracle_site(r[1], r[2])] += 1
    return sub, name, None, found


def comment(text, sites):
    """The line with its # RNG comment set to sites ('caller' or 'A/B')."""
    text = text.rstrip('\n')
    if re.search(r'#\s*RNG\b', text):
        return re.sub(r'#\s*RNG\s+\S+', '# RNG ' + sites, text, count=1)
    m = re.search(r'#\s*([0-9A-F]{4}:[0-9A-F]{4})\s*$', text)     # a bare address comment
    if m and m.group(1) in sites.split('/'):
        return text[:m.start()] + '# RNG ' + sites
    if '#' in text:
        return text + '  # RNG ' + sites
    return text.ljust(COLUMN - 1) + ' # RNG ' + sites if len(text) < COLUMN - 1 else text + '  # RNG ' + sites


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sets', nargs='*', default=list(SETS), choices=list(SETS))
    ap.add_argument('--jobs', type=int, default=os.cpu_count())
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()

    work = [(sub, j) for sub in a.sets for j in jobs(SETS[sub][0])]
    found = collections.defaultdict(collections.Counter)
    used = 0
    with ProcessPoolExecutor(a.jobs) as pool:
        for sub, name, problem, f in pool.map(play, work):
            if problem:
                print('%s/%s: %s, not used' % (sub, name, problem))
                continue
            used += 1
            for where, c in f.items():
                found[where].update(c)
    print('%d sessions used, %d lines of the port drew' % (used, len(found)))

    changes = collections.defaultdict(dict)       # file -> {line number: new text}
    bad = 0
    for where in sorted(found):
        path, n = where.rsplit(':', 1)
        n = int(n)
        text = open(os.path.join(SRC, path)).read().splitlines()[n - 1]
        sites = sorted(found[where])
        have = rngsites._SITE.search(text)
        have = set(have.group(1).split('/')) if have else set()
        if have == set(sites):
            continue
        bad += 1
        direct = DRAW.search(text.split('#')[0])      # draws itself, not through a helper
        want = 'caller' if len(sites) > 1 and not have and direct else '/'.join(sites)
        print('%s: %s (drew at %s)' % (where, 'no comment' if not have else
                                       'comment says %s' % '/'.join(sorted(have)),
                                       ', '.join('%s x%d' % (s, found[where][s]) for s in sites)))
        changes[path][n] = comment(text, want)

    reached = set(found)
    for path in sorted(os.listdir(SRC)):
        if not path.endswith('.py') or path in ('rng.py', 'rngsites.py'):
            continue
        for n, text in enumerate(open(os.path.join(SRC, path)).read().splitlines(), 1):
            code = text.split('#')[0]
            if DRAW.search(code) and '%s:%d' % (path, n) not in reached \
                    and not rngsites._SITE.search(text) and not rngsites._CALLER.search(text):
                print('%s:%d: draws, not reached by the sets: %s' % (path, n, text.strip()))

    if a.write:
        for path, lines in changes.items():
            full = os.path.join(SRC, path)
            src = open(full).read().split('\n')
            for n, text in lines.items():
                src[n - 1] = text
            open(full, 'w').write('\n'.join(src))
        print('%d lines written%s' % (bad, '; lines marked caller: run again' if any(
            '# RNG caller' in t for ls in changes.values() for t in ls.values()) else ''))
    else:
        print('%d lines without the right comment' % bad)
    sys.exit(1 if bad and not a.write else 0)


if __name__ == '__main__':
    main()
