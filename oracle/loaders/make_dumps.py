"""Memory dumps of the original around each data-file loader (step 3.4).

    python3 make_dumps.py JOBS OUT [--color C] [--jobs J]

Needs the debug emulator (sh oracle/setup.sh --debug; or EMU2=path). Every run in JOBS
(runner.py format: name seed home visitor [variant]) is started as runner.py starts it
and stops once the loaders are done; with a variant (variants.py) the game files are a
changed copy, and the original may stop early with an error. OUT/<name>.<n>.<k> is a full-memory dump (EMU2_DUMP_FULL)
taken when execution reached address k of DUMP_AT below (n numbers the dumps of the run).
check_dumps.py compares them with the Python loaders.
"""
import argparse
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.dirname(HERE)

# (name, address): entry and exit of each loader. The 196D addresses are in overlay 10
# (start-up), the first overlay the game runs at that address.
DUMP_AT = [
    ('config_in', '196D:0006'), ('config_out', '196D:000B'),    # 196D:2FF3 CONFIG.NFL
    ('league_in', '196D:3B11'), ('league_out', '196D:3F08'),    # 196D:3B11 up to its fclose
    ('selected', '196D:50B2'),                                  # end of the team selection
    ('menus_in', '0000:015C'), ('menus_out', '0000:0161'),      # ov3 196D:0000 menu screens
    ('pbp_in', '0000:0196'), ('pbp_out', '0000:019B'),          # 203D:0009 PBP.NFL
    ('plyb_out', '0000:01A0'),                                  # 208E:000A PLYB.NFL
    ('pls_out', '0000:01A5'),                                   # 20C2:0004 PLS.NFL
    ('curves_in', '0000:01C6'), ('curves_out', '0000:01CB'),    # 20C2:0872 CURVES.NFL
    ('team1_in', '0000:023B'), ('team1_out', '0000:0240'),      # load_team(team1)
    ('team2_in', '0000:02AC'), ('team2_out', '0000:02B1'),      # load_team(team2)
    ('chart_out', '0000:02BE'),                                 # after 1A6D:08CE
]
INDEX = {name: k for k, (name, _a) in enumerate(DUMP_AT)}


def dump_path(out, run, name):
    """The dump of run taken at DUMP_AT entry name (the first one, if the address was
    reached more than once)."""
    k = INDEX[name]
    hits = sorted((int(f.split('.')[-2]), f) for f in os.listdir(out)
                  if f.startswith(run + '.') and f.endswith('.%d' % k))
    return os.path.join(out, hits[0][1]) if hits else None


def variant_game(out, variant, color):
    """The game folder for a variant job: a copy of the game with CONFIG.NFL set to the
    colour, then the variant applied (oracle/loaders/variants.py)."""
    sys.path.insert(0, ORACLE)
    import runner
    import variants
    d = os.path.join(out, 'games', variant)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(runner.GAME, d)
    runner.set_color(os.path.join(d, 'CONFIG.NFL'), color)
    variants.VARIANTS[variant][1](d)
    return d


def run_job(job, out, color):
    """Run one job; a fifth column names a variant (variants.py) of the game files."""
    name, seed, home, visitor = job[0], int(job[1]), job[2], job[3]
    env = dict(os.environ, EMU2_DUMP_FULL='1', EMU2_DUMP_AT_EXIT=str(len(DUMP_AT) - 1),
               EMU2_DUMP_AT=','.join('+' + addr for _n, addr in DUMP_AT),
               EMU2_DUMP_PREFIX=os.path.join(out, name), NFL_SAVE_ERR='1')
    run_color = color
    if len(job) > 4:
        env['NFL_GAME'] = variant_game(out, job[4], color)
        run_color = None                 # CONFIG.NFL is part of the variant
    code = ('import sys; sys.path.insert(0, %r); import runner; '
            'runner.run_one(%r, %d, %r, %r, %r, 1, runner.league(runner.GAME), %r)'
            % (ORACLE, name, seed, home, visitor, os.path.join(out, 'run'), run_color))
    try:
        subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        open(os.path.join(out, name + '.timeout'), 'w').close()
    got = {f.rsplit('.', 1)[1] for f in os.listdir(out) if f.startswith(name + '.') and f.rsplit('.', 1)[1].isdigit()}
    return name, len(got)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('out')
    ap.add_argument('--color', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(os.path.join(out, 'run'), exist_ok=True)
    jobs = [l.split('#')[0].split() for l in open(a.jobs_file)]
    os.makedirs(os.path.join(out, 'games'), exist_ok=True)
    jobs = [j for j in jobs if j]
    with ThreadPoolExecutor(a.jobs) as ex:
        for name, n in ex.map(lambda j: run_job(j, out, a.color), jobs):
            print('%-8s %2d of %d dump points' % (name, n, len(DUMP_AT)))


if __name__ == '__main__':
    main()
