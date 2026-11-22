"""Fingerprints of oracle runs, for the large parity sets.

Storing the full output of 1,000 games (traces, play-by-play, statistics) would add
hundreds of megabytes to the repository. Exact parity only needs to know whether two
outputs are identical, so each run is reduced to SHA-256 digests of the three things the
Python version must reproduce:

    rng    the random-number trace: one line per draw, "return caller state" (comment
           lines and the index column left out, as oracle/cmp.py compares it)
    stats  STATS.LOG, byte for byte
    pbp    the play-by-play, byte for byte

plus a readable summary (number of draws, final score lines) to make a manifest easy to
browse. If a Python run's digest differs, rerun that one job with oracle/runner.py and
compare the full files with oracle/cmp.py.

    python3 parity.py manifest RUN_DIR JOBS > MANIFEST       write a manifest
    python3 parity.py check MANIFEST RUN_DIR                 compare runs with a manifest
"""
import hashlib
import os
import re
import sys


def rng_digest(path):
    h = hashlib.sha256()
    n = 0
    with open(path) as f:
        for line in f:
            p = line.split()
            if line.startswith('#') or len(p) < 4:
                continue
            h.update(('%s %s %s\n' % (p[1], p[2], p[3])).encode())
            n += 1
    return h.hexdigest(), n


def file_digest(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def scores(stats_path):
    """Final score lines of every game in a STATS.LOG ('Bills 14 Dolphins 38; ...')."""
    text = open(stats_path, 'rb').read().decode('latin-1').splitlines()
    out = []
    for i, line in enumerate(text):
        if line.startswith('----------------1----2'):
            rows = []
            for row in text[i + 1:i + 3]:
                m = re.match(r'\s*(.*?)\s+(?:\d+\s+){4,5}(\d+)\s*$', row)
                if m:
                    rows.append('%s %s' % (m.group(1), m.group(2)))
            out.append(' '.join(rows))
    return '; '.join(out)


def stats_complete(stats_path):
    """True if the last game's block in STATS.LOG is whole: both teams' kicking tables,
    then a blank line. Some games stop with the C runtime's "WRITE" error while the file
    is being written (GitHub issue #3), which leaves it cut off at a 2 KB boundary."""
    data = open(stats_path, 'rb').read()
    last = data.rsplit(b'Results from Game', 1)[-1]
    return last.count(b' - Kicking') == 2 and data.endswith(b'\r\n\r\n')


def run_record(run_dir, name):
    rng, draws = rng_digest(os.path.join(run_dir, name + '.rng'))
    stats_path = os.path.join(run_dir, name, 'STATS.LOG')
    return {'name': name, 'rng': rng, 'draws': draws, 'stats': file_digest(stats_path),
            'pbp': file_digest(os.path.join(run_dir, name + '.pbp')),
            'score': scores(stats_path) + ('' if stats_complete(stats_path) else ' [STATS.LOG incomplete]')}


def job_names(jobs_path):
    out = []
    for line in open(jobs_path):
        line = line.split('#')[0].strip()
        if line:
            out.append(line.split()[0])
    return out


def write_manifest(run_dir, jobs_path, out=sys.stdout):
    out.write('# name draws rng-sha256 stats-sha256 pbp-sha256 | score\n')
    for name in job_names(jobs_path):
        r = run_record(run_dir, name)
        out.write('%s %d %s %s %s | %s\n' % (r['name'], r['draws'], r['rng'], r['stats'], r['pbp'], r['score']))


def read_manifest(path):
    recs = {}
    for line in open(path):
        if line.startswith('#') or not line.strip():
            continue
        head, _bar, score = line.partition(' | ')
        name, draws, rng, stats, pbp = head.split()
        recs[name] = {'draws': int(draws), 'rng': rng, 'stats': stats, 'pbp': pbp, 'score': score.strip()}
    return recs


def check(manifest_path, run_dir):
    """Compare runs in run_dir with a manifest; returns {name: [differing parts]}."""
    bad = {}
    for name, want in read_manifest(manifest_path).items():
        if not os.path.exists(os.path.join(run_dir, name + '.rng')):
            bad[name] = ['missing']
            continue
        got = run_record(run_dir, name)
        diff = [k for k in ('rng', 'stats', 'pbp') if got[k] != want[k]]
        if diff:
            bad[name] = diff
    return bad


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'manifest':
        write_manifest(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        bad = check(sys.argv[2], sys.argv[3])
        n = len(read_manifest(sys.argv[2]))
        for name, parts in sorted(bad.items()):
            print('%s MISMATCH %s' % (name, ' '.join(parts)))
        print('SUMMARY %d runs, %d match, %d mismatch' % (n, n - len(bad), len(bad)))
        print('RESULT %s' % ('MATCH' if not bad else 'MISMATCH'))
        sys.exit(1 if bad else 0)
    else:
        sys.exit(__doc__)
