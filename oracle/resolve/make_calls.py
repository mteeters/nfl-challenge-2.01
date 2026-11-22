"""Combine the call records of check_trace.py --record into tests/data/resolve_calls.txt.

    python3 make_calls.py OUT JOBS > ../../tests/data/resolve_calls.txt

Each game's calls follow a "# <name> <home> <visitor>" line. Per call:
    C kind outputs rng-state result rng-state-after
    I the bytes resolve_play reads that changed since the previous call (OFF:hex ...)
    O the bytes it changes (OFF:hex ...)
The test starts each game from Memory.initial() (see check_trace.Recorder).
"""
import os
import sys


def main():
    out, jobs_file = sys.argv[1], sys.argv[2]
    print('# step 3.6: resolve_play calls recorded from the original (oracle/resolve/check_trace.py --record)')
    print('# C kind out-addresses rng-state result rng-state-after / I inputs / O changes; see make_calls.py')
    for line in open(jobs_file):
        job = line.split('#')[0].split()
        if not job:
            continue
        print('# %s %s %s' % (job[0], job[2], job[3]))
        sys.stdout.write(open(os.path.join(out, job[0] + '.calls')).read())


if __name__ == '__main__':
    main()
