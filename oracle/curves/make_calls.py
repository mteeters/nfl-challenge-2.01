"""Combine the call records of check_trace.py --record into tests/data/curve_calls.txt.

    python3 make_calls.py OUT JOBS > ../../tests/data/curve_calls.txt

Keeps every curve call (C, in order) and each distinct get_player_ratings (P) and
yards_to_goal / yards_to_gain (Y) call, per game, under a "# <name> <home> <visitor>" line.
"""
import os
import sys


def main():
    out, jobs_file = sys.argv[1], sys.argv[2]
    print('# step 3.5: calls recorded from the original (oracle/curves/check_trace.py --record)')
    print('# C id rng-state offense dir1 dir2 ball_on result rng-state-after')
    print('# P team slot player-in-slot weight-150 years speed run receive block pass kick')
    print('# Y goal|gain offense dir1 dir2 ball_on line_to_gain result')
    for line in open(jobs_file):
        job = line.split('#')[0].split()
        if not job:
            continue
        print('# %s %s %s' % (job[0], job[2], job[3]))
        seen = set()
        for rec in open(os.path.join(out, job[0] + '.calls')).read().splitlines():
            if not rec:
                continue
            if rec[0] != 'C':
                if rec in seen:
                    continue
                seen.add(rec)
            print(rec)


if __name__ == '__main__':
    main()
