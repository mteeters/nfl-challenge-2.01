"""Compare the Python loaders with oracle dumps made by make_dumps.py.

    python3 check_dumps.py DUMPS JOBS [--digests OUT]

For every run and loader:
  isolated  start from the original's memory at the loader's entry, run the Python
            loader, and compare with the original's memory at its exit: the loader's
            output (spec.SPEC, pointers followed) must be identical, and no other byte
            of DGROUP may differ except the C runtime's heap bookkeeping and the parts
            ported in a later step (spec.RUNTIME, spec.NOT_HERE);
  sequence  load everything in Python from the initial data (Memory.initial,
            nflchallenge/data/dgroup.txt; load_game_data) and
            compare each loader's output with the original's at the same point.
--digests writes the SHA-256 of every oracle snapshot (tests/data/loaders.txt), so the
sequence check can run in the test suite without the oracle.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))

from nflchallenge import loaders as L                          # noqa: E402
from nflchallenge.memory import Memory                         # noqa: E402
import make_dumps                                              # noqa: E402
import variants                                                # noqa: E402
import spec                                                    # noqa: E402

ISOLATED = {
    'config': lambda m, g, j: L.load_config(m, g),
    'league': lambda m, g, j: L.load_league(m, g),
    'menus': lambda m, g, j: L.load_menus(m, g),
    'pbp': lambda m, g, j: L.load_pbp(m, g),
    'plyb': lambda m, g, j: L.load_playbook(m, g),
    'pls': lambda m, g, j: L.load_play_lists(m, g),
    'curves': lambda m, g, j: L.load_curves(m, g),
    'team1': lambda m, g, j: L.load_team(m, g, L.TEAM1),
    'team2': lambda m, g, j: L.load_team(m, g, L.TEAM2),
}


def ranges(offs):
    out = []
    for o in offs:
        if out and o == out[-1][1] + 1:
            out[-1][1] = o
        else:
            out.append([o, o])
    return ' '.join('%04X-%04X' % (a, b) if a != b else '%04X' % a for a, b in out)


# load_game_data's steps in order: (step, dump at its entry, dump at its exit)
STEPS = [('config', 'config_in', 'config_out'), ('league', 'league_in', 'league_out'),
         ('selected', 'league_out', 'selected'), ('menus', 'menus_in', 'menus_out'),
         ('pbp', 'pbp_in', 'pbp_out'), ('plyb', 'pbp_out', 'plyb_out'), ('pls', 'plyb_out', 'pls_out'),
         ('curves', 'curves_in', 'curves_out'), ('team1', 'team1_in', 'team1_out'),
         ('team2', 'team2_in', 'team2_out')]


def original_text(dumps, name):
    """What the original printed with DOS during the run (runner.py <name>.out), with the
    runtime's CR LF turned back into LF."""
    p = os.path.join(dumps, 'run', name + '.out')
    return open(p, 'rb').read().replace(b'\r\n', b'\n') if os.path.exists(p) else b''


def check_run(dumps, job):
    """Returns (name, problems, notes, digests of the original's loader outputs)."""
    name, home, visitor = job[0], job[2], job[3]
    game = os.path.join(dumps, 'run', name)          # the run's own copy (CONFIG.NFL as run)
    have = {p for p in make_dumps.INDEX if make_dumps.dump_path(dumps, name, p)}
    dump = lambda point: spec.Dump(make_dumps.dump_path(dumps, name, point))
    problems, notes = [], []
    done = [st for st, _a, b in STEPS if b in have]
    stopped = next((st for st, _a, b in STEPS if b not in have), None)
    text = original_text(dumps, name)
    if stopped:
        notes.append('the original stops in %s%s' % (stopped, ': %r' % text.strip().decode('latin-1') if text.strip()
                                                      else ' without a message (waiting for keys the script does not give)'))
    oracle_digest = {st: spec.digest(spec.DumpMemory(dump(b)), st) for st, _a, b in STEPS if b in have}
    # each loader on its own, from the original's memory at its entry
    for loader in done:
        if loader == 'selected':
            py = spec.DumpMemory(dump('league_out'))
            L.select_teams(py, L.team_index(py, home), L.team_index(py, visitor))
            if spec.digest(py, 'selected') != oracle_digest['selected']:
                problems.append('selected: output differs')
            continue
        a, b = spec.BRACKET[loader]
        py = spec.DumpMemory(dump(a))
        ISOLATED[loader](py, game, job)
        orig = spec.DumpMemory(dump(b))
        if spec.snapshot(py, spec.SPEC[loader]) != spec.snapshot(orig, spec.SPEC[loader]):
            problems.append('%s isolated: output differs' % loader)
        extra = spec.unexplained(py, orig, loader)
        if extra:
            problems.append('%s isolated: other DGROUP bytes differ: %s' % (loader, ranges(extra)))
    # the whole sequence from the game's initial data
    mem = Memory.initial()
    seq = {}
    py_stop = None
    try:
        L.load_game_data(mem, game, home, visitor,
                         after=lambda step: seq.__setitem__(step, spec.digest(mem, step)))
    except L.LoadError:
        py_stop = next(st for st, _a, _b in STEPS if st not in seq)
    for loader in done:
        if seq.get(loader) != oracle_digest[loader]:
            problems.append('%s sequence: output differs' % loader)
    if text.strip():                                   # the original stopped with an error
        if py_stop != stopped:
            problems.append('the original stops in %s, Python %s' % (stopped, 'in ' + py_stop if py_stop else 'does not'))
        if bytes(mem.console) != text:
            problems.append('messages differ: original %r, Python %r' % (text, bytes(mem.console)))
    elif mem.console:
        problems.append('Python printed %r, the original nothing' % bytes(mem.console))
    elif py_stop and (not stopped or [st for st, _a, _b in STEPS].index(py_stop) < [st for st, _a, _b in STEPS].index(stopped)):
        # (where the original waits for keys the script does not give, what follows can
        # not be compared; Python may stop there or later, not earlier)
        problems.append('Python stops in %s, the original %s' % (py_stop, 'in ' + stopped if stopped else 'does not'))
    return name, problems, notes, oracle_digest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dumps')
    ap.add_argument('jobs_file')
    ap.add_argument('--digests')
    a = ap.parse_args()
    jobs = [j for j in (l.split('#')[0].split() for l in open(a.jobs_file)) if j]
    bad = 0
    lines = []
    for job in jobs:
        name, problems, notes, dg = check_run(a.dumps, job)
        why = variants.EXPECTED_DIFFERENCE.get(job[4]) if len(job) > 4 else None
        if why:
            notes.append('expected difference: ' + why)
            notes += ['  ' + p for p in problems]
            problems = []
        print('%-6s %s%s' % (name, 'ok' if not problems else 'FAIL', ('  ' + job[4]) if len(job) > 4 else ''))
        for p in notes:
            print('       (%s)' % p)
        for p in problems:
            print('       ' + p)
        bad += bool(problems)
        if len(job) > 4:                       # variant: also where the original stops, and its text
            stop = next((st for st, _a, b in STEPS if st not in dg), '-')
            text = original_text(a.dumps, name)
            lines.append('%s %s %s %s stop %s %s' % (name, job[2], job[3], job[4], stop, text.hex() or '-'))
            for loader, d in dg.items():
                lines.append('%s %s %s %s %s %s' % (name, job[2], job[3], job[4], loader, d))
        else:
            for loader, d in dg.items():
                lines.append('%s %s %s %s %s' % (name, job[2], job[3], loader, d))
    print('SUMMARY %d runs, %d with differences' % (len(jobs), bad))
    if a.digests:
        with open(a.digests, 'w') as f:
            f.write('# step 3.4: SHA-256 of each loader\'s output in the original (oracle/loaders/spec.py)\n'
                    '# run home visitor [variant] loader sha256; for a variant also\n'
                    '# run home visitor variant stop <step where the original stops, or -> <its printed text, hex>\n')
            f.write('\n'.join(lines) + '\n')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
