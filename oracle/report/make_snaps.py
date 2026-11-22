"""Combine the snap records of check_trace.py --record into tests/data/report_snaps.txt.gz.

    python3 make_snaps.py OUT JOBS ../../tests/data/report_snaps.txt.gz [TITLE]

Each game's snaps follow a "# <name> <home> <visitor>" line and an "L <load segment>"
line. Per snap:
    S play-call rng-state rng-state-after
    I the data segment bytes run_play and stats_update read that changed (OFF:hex ...)
    F far bytes read for the first time in the game (LINEAR:hex ...), when there are any
    O the data segment bytes they change (OFF:hex ...)
    T hook text, one per line of text (escaped as check_trace.escape)
The test starts each game from Memory.initial() (see check_trace.Recorder). The bytes
check_trace.IGNORED are never in O; an X line gives them.
"""
import gzip
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_trace  # noqa: E402


def main():
    out, jobs_file, dest = sys.argv[1:4]
    title = sys.argv[4] if len(sys.argv) > 4 else (
        'step 3.7: run_play and stats_update snaps recorded from the original '
        '(oracle/report/check_trace.py --record)')
    lines = ['# %s; see oracle/report/make_snaps.py' % title,
             'X ' + ' '.join('%04X-%04X' % r for r in check_trace.IGNORED)]
    for line in open(jobs_file):
        job = line.split('#')[0].split()
        if not job:
            continue
        lines.append('# %s %s %s' % (job[0], job[2], job[3]))
        lines.append(open(os.path.join(out, job[0] + '.snaps')).read().rstrip('\n'))
    with gzip.GzipFile(dest, 'wb', mtime=0) as f:
        f.write(('\n'.join(lines) + '\n').encode('ascii'))


if __name__ == '__main__':
    main()
