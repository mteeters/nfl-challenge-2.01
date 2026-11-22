"""Compare NFL Challenge runs: RNG trace, the game's STATS.LOG, and the play-by-play.

usage: python3 cmp.py ref1 ref2              compare every run in two output folders
       python3 cmp.py runs/A.rng runs/B.rng  compare two single runs

For each run X.rng the stats file is X/STATS.LOG and the play-by-play X.pbp.
All three must match 100% (STATS.LOG byte for byte, play-by-play line for line). In folder mode every run name
found in either folder is compared; a run present on only one side is a
mismatch. Exit status: 0 = everything matches, 1 = any mismatch or missing file.
"""
import os
import sys


def load_rng(fn):
    out = []
    for line in open(fn):
        p = line.split()
        if line.startswith('#') or len(p) < 4:
            continue
        out.append((p[1], p[2], int(p[3])))
    return out


def compare_rng(fa, fb):
    a, b = load_rng(fa), load_rng(fb)
    n = min(len(a), len(b))
    mm = next((i for i, (x, y) in enumerate(zip(a[:n], b[:n])) if x != y), None)
    if mm is None and len(a) != len(b):
        mm = n                      # one trace is a prefix of the other
    print('RNG   %s %d calls, %s %d calls, compared %d, first mismatch %s'
          % (fa, len(a), fb, len(b), n, mm))
    if mm is not None:
        for i in range(max(0, mm - 3), mm + 3):
            print('  %d %s %s' % (i, a[i] if i < len(a) else None, b[i] if i < len(b) else None))
    return mm is None


def stats_path(rng_file):
    base = rng_file[:-4] if rng_file.endswith('.rng') else rng_file
    return os.path.join(base, 'STATS.LOG')


def compare_stats(fa, fb):
    pa, pb = stats_path(fa), stats_path(fb)
    missing = [p for p in (pa, pb) if not os.path.isfile(p)]
    if missing:
        print('STATS missing: %s' % ', '.join(missing))
        return False
    da, db = open(pa, 'rb').read(), open(pb, 'rb').read()
    if da == db:
        note = '  (both empty: was stats logging turned on?)' if not da else ''
        print('STATS %s and %s identical, %d bytes%s' % (pa, pb, len(da), note))
        return True
    la, lb = da.split(b'\n'), db.split(b'\n')
    line = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
    byte = next((i for i, (x, y) in enumerate(zip(da, db)) if x != y), min(len(da), len(db)))
    print('STATS %s %d bytes, %s %d bytes, first difference at byte %d, line %d'
          % (pa, len(da), pb, len(db), byte, line + 1))
    for i in range(max(0, line - 2), line + 3):
        x = la[i].rstrip(b'\r').decode('latin-1') if i < len(la) else '<end of file>'
        y = lb[i].rstrip(b'\r').decode('latin-1') if i < len(lb) else '<end of file>'
        mark = '>' if x != y else ' '
        print('%s %4d A| %s' % (mark, i + 1, x))
        if x != y:
            print('%s %4d B| %s' % (mark, i + 1, y))
    return False


def compare_pbp(fa, fb):
    pa, pb = fa[:-4] + '.pbp', fb[:-4] + '.pbp'
    missing = [p for p in (pa, pb) if not os.path.isfile(p)]
    if missing:
        print('PBP   missing: %s' % ', '.join(missing))
        return False
    la = open(pa, encoding='utf-8').read().splitlines()
    lb = open(pb, encoding='utf-8').read().splitlines()
    if la == lb:
        print('PBP   %s and %s identical, %d lines' % (pa, pb, len(la)))
        return True
    i = next((k for k, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
    print('PBP   %s %d lines, %s %d lines, first difference at line %d' % (pa, len(la), pb, len(lb), i + 1))
    for k in range(max(0, i - 2), i + 3):
        x = la[k] if k < len(la) else '<end of file>'
        y = lb[k] if k < len(lb) else '<end of file>'
        mark = '>' if x != y else ' '
        print('%s %4d A| %s' % (mark, k + 1, x))
        if x != y:
            print('%s %4d B| %s' % (mark, k + 1, y))
    return False


def compare_pair(fa, fb):
    ok_rng = compare_rng(fa, fb)
    ok_stats = compare_stats(fa, fb)
    ok_pbp = compare_pbp(fa, fb)
    return ok_rng and ok_stats and ok_pbp


def compare_folders(da, db):
    names = sorted({f[:-4] for d in (da, db) for f in os.listdir(d) if f.endswith('.rng')})
    if not names:
        print('no .rng files in %s or %s' % (da, db))
        return False
    bad = []
    for n in names:
        fa, fb = os.path.join(da, n + '.rng'), os.path.join(db, n + '.rng')
        missing = [f for f in (fa, fb) if not os.path.isfile(f)]
        print('=== %s' % n)
        if missing:
            print('RUN   missing: %s' % ', '.join(missing))
            ok = False
        else:
            ok = compare_pair(fa, fb)
        print('%s %s' % (n, 'MATCH' if ok else 'MISMATCH'))
        if not ok:
            bad.append(n)
    print()
    print('SUMMARY %d runs, %d match, %d mismatch%s' % (len(names), len(names) - len(bad), len(bad),
          (': ' + ' '.join(bad)) if bad else ''))
    return not bad


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    a, b = sys.argv[1], sys.argv[2]
    if os.path.isdir(a) and os.path.isdir(b):
        ok = compare_folders(a, b)
    else:
        ok = compare_pair(a, b)
    print('RESULT %s' % ('MATCH' if ok else 'MISMATCH'))
    sys.exit(0 if ok else 1)
