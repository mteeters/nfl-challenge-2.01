"""Play sessions with random seeds in Python and check them against the original.

    python3 tools/random_check.py                       one session: random seed and teams
    python3 tools/random_check.py --count 20 --jobs 2   twenty of them
    python3 tools/random_check.py --seed 4242 --home Bills --visitor Jets --games 2 --advanced
    python3 tools/random_check.py --dosbox DIR          also prepare a folder to run in DOSBox

Each session is chosen first and written to OUT/seeds.log (seed, teams, games, switches)
before anything runs, so every one can be replayed later; OUT/jobs.txt has the same
sessions in the oracle's jobs format.

For each session:
  1. Python plays it from nothing (nflchallenge.startup, as the oracle's runner plays:
     NFL.EXE /l, Color 0, computer coaches) and writes OUT/python/<name>.rng (for every
     draw its site in the original, the port's line and the state before it),
     <name>.pbp and <name>/STATS.LOG;
  2. the oracle plays it (oracle/runner.py: the emulator and NFL_DET.EXE in oracle/build,
     made by `sh oracle/setup.sh`) into OUT/oracle/;
  3. the two are compared: the draws one by one (site and state), the play-by-play line
     by line and STATS.LOG byte for byte (oracle/session/check.py). The first difference
     of each is reported; for the draws, with both sites and the play-by-play line before
     it, which is where the two games parted.

Without the oracle build, --python-only skips steps 2 and 3.

--dosbox DIR prepares DIR/<name>/ per session for DOSBox(-X): the game files, NFL_DET.EXE
as NFL.EXE, SEED.NFL, CONFIG.NFL with Color 0, an empty STATS.LOG (the game appends to
it when it is played in DOSBox) and KEYS.TXT (the keys to press). Python's own STATS.LOG
is OUT/python/<name>/STATS.LOG. Run `NFL /l` (with `/a` for --advanced) there, press the keys, let the session
finish, then compare its STATS.LOG with
    python3 tools/random_check.py --compare-dosbox DIR OUT/python      (every session folder)
    python3 tools/random_check.py --compare-dosbox DIR/<name>/STATS.LOG OUT/python/<name>/STATS.LOG
(DOSBox gives no generator trace or play-by-play; STATS.LOG holds every game's result
and statistics, so an identical file means identical games. With /l the original goes on
to the next game by itself; stop DOSBox after the last game's "Updating stats.log": a
longer file that starts with Python's counts as identical for Python's games.)
"""
import argparse
import datetime
import os
import random
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORACLE = os.path.join(ROOT, 'oracle')
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, ORACLE)
sys.path.insert(0, os.path.join(ORACLE, 'session'))
import check as session_check  # noqa: E402  (oracle/session/check.py)
import runner  # noqa: E402

GAME = runner.GAME


def write_python(out, name, seed, home, visitor, games, args):
    """Play the session in Python; its three files in the oracle's layout."""
    r = session_check.run(seed, home, visitor, games, GAME, args[1:])
    states, lines, log, end = r
    os.makedirs(os.path.join(out, name), exist_ok=True)
    with open(os.path.join(out, name + '.rng'), 'w') as f:
        f.write('# Python (nflchallenge), seed %d: index, site (as the oracle\'s caller column;\n'
                '# A/B for a line that stands for several), the port\'s line, the state before the draw\n' % seed)
        for i, (s, where, sites, _n) in enumerate(r.draws):
            f.write('%d %s %s %d\n' % (i, '/'.join(sorted(sites)) or '-', where, s))
    with open(os.path.join(out, name + '.pbp'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    open(os.path.join(out, name, 'STATS.LOG'), 'wb').write(log)
    return end, len(states)


def one(job):
    name, seed, home, visitor, games, args, out, python_only = job
    end, draws = write_python(os.path.join(out, 'python'), name, seed, home, visitor, games, args)
    if python_only:
        return '%s Python only: %d draws (%s)' % (name, draws, end)
    odir = os.path.join(out, 'oracle')
    os.makedirs(odir, exist_ok=True)
    _n, ok, played, rc = runner.run_one(name, seed, home, visitor, odir, games,
                                        runner.league(GAME), 0, [a.decode() for a in args[1:]])
    _same, text = session_check.check(name, seed, home, visitor, odir, games, args[1:])
    return '%s [oracle: %d game(s) logged, exit code %d]' % (text, played, rc)


def prepare_dosbox(d, name, seed, home, visitor, args, games):
    shorts = runner.league(GAME)
    idx = {s.lower(): i for i, s in enumerate(shorts)}
    target = os.path.join(d, name)
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(GAME, target)
    shutil.copy(runner.EXE, os.path.join(target, 'NFL.EXE'))
    runner.set_color(os.path.join(target, 'CONFIG.NFL'), 0)
    with open(os.path.join(target, 'SEED.NFL'), 'w') as f:
        f.write('%d\r\n' % seed)
    open(os.path.join(target, 'STATS.LOG'), 'wb').close()
    keys = runner.select_keys(idx[home.lower()]) + runner.select_keys(idx[visitor.lower()]) + ['c', 'r', 'c']
    with open(os.path.join(target, 'KEYS.TXT'), 'w') as f:
        f.write('Run:  NFL %s\n' % ' '.join(a.decode().lower() for a in args))
        f.write('Then press, one at a time: %s\n' % ' '.join(keys))
        f.write('(home team %s, visitors %s; c = computer coach, r = home defends right)\n'
                % (home, visitor))
        f.write('Press nothing else: between games the game waits a moment and answers its\n'
                'questions itself. It goes on to further games; close DOSBox after game %d\n'
                'has written STATS.LOG ("Updating stats.log file...").\n' % games)


def compare_stats(x, y):
    """(same?, text) for a DOSBox STATS.LOG x and Python's y (bytes)."""
    if x == y:
        return True, 'identical (%d bytes)' % len(x)
    if len(x) > len(y) and x.startswith(y):
        # the game goes on to the next game of the session until it is stopped
        return True, 'identical for the %d game(s) Python played (%d bytes; DOSBox went on: %d bytes)' % (
            y.count(b'Results from Game'), len(y), len(x))
    if not x:
        return False, 'DOSBox STATS.LOG is empty: not played in DOSBox yet?'
    i = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
    line = x[:i].count(b'\n') + 1
    return False, 'DIFFERENT from byte %d (line %d); DOSBox %d bytes, Python %d bytes' % (i, line, len(x), len(y))


def compare_dosbox(dosbox, python=None):
    """Two files, or every session folder of dosbox against the folder of the same name
    in python. True if everything compared is identical."""
    python = python or os.path.join(ROOT, 'runs', 'random', 'python')
    if os.path.isfile(dosbox):
        same, text = compare_stats(open(dosbox, 'rb').read(), open(python, 'rb').read())
        print(text)
        return same
    names = sorted(n for n in os.listdir(dosbox) if os.path.isfile(os.path.join(dosbox, n, 'STATS.LOG')))
    if not names:
        print('no session folders with a STATS.LOG in %s' % dosbox)
        return False
    ok = 0
    for n in names:
        mine = os.path.join(python, n, 'STATS.LOG')
        if not os.path.isfile(mine):
            print('%s: no Python STATS.LOG in %s' % (n, os.path.join(python, n)))
            continue
        same, text = compare_stats(open(os.path.join(dosbox, n, 'STATS.LOG'), 'rb').read(),
                                   open(mine, 'rb').read())
        ok += same
        print('%s: %s' % (n, text))
    print('%d of %d sessions identical' % (ok, len(names)))
    return ok == len(names)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', type=int, help='default: a random 32-bit seed')
    ap.add_argument('--home')
    ap.add_argument('--visitor')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--advanced', action='store_true', help='both coaches Advanced (/A)')
    ap.add_argument('--count', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=1)
    ap.add_argument('--out', default=os.path.join(ROOT, 'runs', 'random'))
    ap.add_argument('--python-only', action='store_true')
    ap.add_argument('--dosbox', metavar='DIR')
    ap.add_argument('--compare-dosbox', nargs='+', metavar='PATH',
                    help='DOSBOX [PYTHON]: two STATS.LOG files, or two folders of session folders '
                         '(PYTHON defaults to runs/random/python)')
    a = ap.parse_args()

    if a.compare_dosbox:
        sys.exit(0 if compare_dosbox(*a.compare_dosbox[:2]) else 1)

    shorts = runner.league(GAME)
    rnd = random.SystemRandom()
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    args = (b'/l', b'/A') if a.advanced else (b'/l',)
    os.makedirs(a.out, exist_ok=True)
    jobs = []
    with open(os.path.join(a.out, 'seeds.log'), 'a') as log, open(os.path.join(a.out, 'jobs.txt'), 'a') as jf:
        for k in range(a.count):
            seed = a.seed if a.seed is not None and a.count == 1 else rnd.randrange(1 << 32)
            home = a.home or rnd.choice(shorts)
            visitor = a.visitor or rnd.choice([s for s in shorts if s != home])
            name = 'X%s-%02d' % (stamp, k + 1)
            log.write('%s seed %d home %s visitor %s games %d switches %s\n' % (
                name, seed, home, visitor, a.games, ' '.join(x.decode() for x in args)))
            jf.write('%s %d %s %s\n' % (name, seed, home, visitor))
            jobs.append((name, seed, home, visitor, a.games, args, a.out, a.python_only))
            print('%s: seed %d, %s at %s, %d game(s)%s' % (name, seed, visitor, home, a.games,
                                                         ', Advanced' if a.advanced else ''))
    if a.dosbox:
        for name, seed, home, visitor, *_r in jobs:
            prepare_dosbox(a.dosbox, name, seed, home, visitor, args, a.games)
        print('DOSBox folders in %s (see KEYS.TXT in each)' % a.dosbox)
    with ProcessPoolExecutor(a.jobs) as pool:
        for text in pool.map(one, jobs):
            print(text, flush=True)
    if a.dosbox:
        print()
        for name, *_r in jobs:
            mine = os.path.join(a.out, 'python', name, 'STATS.LOG')
            theirs = os.path.join(a.dosbox, name, 'STATS.LOG')
            print('%s: %s is empty until the game has been played in DOSBox there;' % (name, theirs))
            print('    Python\'s is %s (%d bytes). Afterwards:' % (mine, os.path.getsize(mine)))
            print('    python3 tools/random_check.py --compare-dosbox %s %s'
                  % (a.dosbox, os.path.join(a.out, 'python')))
    print('Logged in %s' % os.path.join(a.out, 'seeds.log'))


if __name__ == '__main__':
    main()
