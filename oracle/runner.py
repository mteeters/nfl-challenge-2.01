"""Batch runner for the NFL Challenge oracle (emu2 deterministic mode + NFL_DET.EXE).

usage:
  python3 runner.py jobs.txt [--out runs] [--games 1] [--jobs 2] [--color N] [--args '/A']
--color N writes CONFIG.NFL in each run folder with Color = N (0 = no graphics, the port's
target); without it the game folder's CONFIG.NFL is used unchanged. --args adds
command-line switches after /l (e.g. '/A': both computer coaches Advanced); the oracle
checkers, which call run_one themselves, take them from $NFL_ARGS.
jobs.txt, one run per line (blank lines and # comments ignored):
  <name> <seed> <home team> <visiting team>
  e.g.   A  12345  Bills  Dolphins
Team = the short name from league.nfl (Bills, Colts, ..., 49ers), case-insensitive.

Each run plays <games> games (computer vs computer, /l logging) and leaves:
  <out>/<name>.rng       RNG trace (one line per call)
  <out>/<name>/STATS.LOG game statistics written by the game itself
  <out>/<name>.pbp       play-by-play (made from <name>.msglog by pbp.py)
  <out>/<name>.screens   text screens at each key wait / at the end
Compare two runs with cmp.py.
"""
import argparse, os, shutil, subprocess, sys
import pbp
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
EMU2 = os.environ.get('EMU2', os.path.join(HERE, 'build', 'emu2'))
if os.path.isdir(EMU2):                     # the cloned emu2 source folder: use the binary built inside it
    EMU2 = os.path.join(EMU2, 'emu2')
ROOT = os.path.dirname(HERE)
GAME = os.environ.get('NFL_GAME', os.path.join(ROOT, 'game'))      # original game files (not in the repo)
# The patched game (oracle/setup.sh). Its own variable: NFL_EXE means the ORIGINAL NFL.EXE to
# the analysis tools, and running the original here would silently ignore SEED.NFL.
EXE = os.environ.get('NFL_DET_EXE', os.path.join(HERE, 'build', 'NFL_DET.EXE'))
NFL_DET_MD5 = '3f73721fe7c9c9a7074d9ede3fb8c90d'


def check_exe(path=None):
    """Refuse to run anything but NFL_DET.EXE: another executable gives games that do not
    follow SEED.NFL."""
    import hashlib
    path = path or EXE
    if not os.path.isfile(path):
        raise SystemExit('%s not found: run oracle/setup.sh (or set NFL_DET_EXE)' % path)
    if hashlib.md5(open(path, 'rb').read()).hexdigest() != NFL_DET_MD5:
        raise SystemExit('%s is not NFL_DET.EXE (md5 %s): rebuild it with oracle/setup.sh' % (path, NFL_DET_MD5))


def league(gamedir):
    lines = open(os.path.join(gamedir, 'league.nfl'), 'rb').read().decode('latin-1').splitlines()
    n = int(lines[0])
    return [lines[2 + 2 * i].strip() for i in range(n)]       # short names, league order


def select_keys(index):
    # The selection cursor starts on the first AFC team for both picks.
    # RIGHT switches to the NFC column (same row); DOWN moves one team (wraps at 14).
    keys = []
    if index >= 14:
        keys.append('RIGHT')
    keys += ['DOWN'] * (index % 14)
    keys.append('ENTER')
    return keys


def set_color(path, color):
    # CONFIG.NFL: a header line, then "drive color delay special"
    lines = open(path, 'rb').read().decode('latin-1').splitlines()
    vals = lines[1].split()
    vals[1] = str(color)
    lines[1] = '%-8s%-8s%-8s%s' % tuple(vals[:4])
    open(path, 'wb').write(('\r\n'.join(lines[:2]) + '\r\n').encode('latin-1'))


def run_one(name, seed, home, visitor, out, games, shorts, color=None, args=None):
    check_exe()
    if args is None:                # the checkers' runs: switches from NFL_ARGS (e.g. '/A')
        args = os.environ.get('NFL_ARGS', '').split()
    idx = {s.lower(): i for i, s in enumerate(shorts)}
    for t in (home, visitor):
        if t.lower() not in idx:
            raise SystemExit('unknown team %r; use one of: %s' % (t, ', '.join(shorts)))
    d = os.path.join(out, name)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(GAME, d)
    shutil.copy(EXE, os.path.join(d, 'NFL.EXE'))
    if color is not None:
        set_color(os.path.join(d, 'CONFIG.NFL'), color)
    with open(os.path.join(d, 'SEED.NFL'), 'w') as f:
        f.write('%d\r\n' % seed)
    open(os.path.join(d, 'STATS.LOG'), 'wb').close()
    keys = select_keys(idx[home.lower()]) + select_keys(idx[visitor.lower()]) + ['c', 'r', 'c']
    kf = os.path.join(out, name + '.keys')
    open(kf, 'w').write(' '.join(keys) + '\n')
    env = dict(os.environ, TZ='UTC', EMU2_DET='1', EMU2_SEED='1', EMU2_INS_PER_MS='300',
               EMU2_CLOCK_AT='+0AAB:0D38',                 # NFL_DET's virtual clock routine
               EMU2_KEYS=os.path.abspath(kf),
               # between games the game asks "Another Game (y/n)?" (and may ask to pick new
               # teams): answer every such prompt with this key until <games> games are logged
               EMU2_KEYS_END=os.environ.get('NFL_NEXT_KEY', 'l'), EMU2_KEYS_END_MAX=str(4 * games),
               EMU2_STOP_FILE='STATS.LOG', EMU2_STOP_AFTER=str(games),
               EMU2_SCREENLOG=os.path.abspath(os.path.join(out, name + '.screens')),
               EMU2_TRACE=os.path.abspath(os.path.join(out, name + '.rng')),
               EMU2_MSG_AT='+0BFF:04C5,+150F:0048',        # play-by-play routine, low-level screen print
               EMU2_MSGLOG=os.path.abspath(os.path.join(out, name + '.msglog')),
               EMU2_TRACE_AT='+1553:0124', EMU2_TRACE_MEM='+23D6:B2D0')
    r = subprocess.run([EMU2, 'NFL.EXE', '/l'] + list(args), cwd=d, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=3600)
    if os.environ.get('NFL_SAVE_ERR'):
        # the emulator's error output, and the game's own text output (DOS messages such
        # as the loaders' error exits) as <name>.out
        open(os.path.join(out, name + '.err'), 'wb').write(r.stderr)
        open(os.path.join(out, name + '.out'), 'wb').write(r.stdout)
    msglog = os.path.join(out, name + '.msglog')
    if os.path.isfile(msglog):
        lines = pbp.convert(open(msglog, encoding='ascii'))
        with open(os.path.join(out, name + '.pbp'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines) + '\n')
    stats = open(os.path.join(d, 'STATS.LOG'), 'rb').read()
    played = stats.count(b'Results from Game')
    ok = r.returncode == 0 and played == games
    return name, ok, played, r.returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('--out', default='runs')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--color', type=int, default=None, help='write CONFIG.NFL with this Color value')
    ap.add_argument('--args', default='', help="more command-line switches after /l, e.g. '/A'")
    a = ap.parse_args()
    if not (os.path.isfile(EMU2) and os.access(EMU2, os.X_OK)):
        sys.exit('emu2 binary not found or not executable: %s\n'
                 'Build it (git apply the patch, then make) or set EMU2=/path/to/emu2' % EMU2)
    os.makedirs(a.out, exist_ok=True)
    shorts = league(GAME)
    work = []
    for line in open(a.jobs_file):
        line = line.split('#')[0].strip()
        if line:
            name, seed, home, vis = line.split()
            work.append((name, int(seed), home, vis))
    with ThreadPoolExecutor(a.jobs) as ex:
        futs = [ex.submit(run_one, n, s, h, v, a.out, a.games, shorts, a.color, a.args.split() or None)
                for n, s, h, v in work]
        bad = 0
        for f in futs:
            name, ok, played, rc = f.result()
            print('%-12s %s  games=%d exit=%d' % (name, 'ok ' if ok else 'FAIL', played, rc), flush=True)
            bad += not ok
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
