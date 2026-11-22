"""Check what happens after a snap (step 3.8) against whole games of the original.

    python3 check_trace.py JOBS OUT [--games N] [--jobs J] [--keep] [--ref DIR] [--record]
    python3 check_trace.py x OUT --trace R01.mt --msglog R01.msglog --full R01.full

Every game in JOBS is played in the debug emulator with a memory trace of the whole data
segment at the call of after_play in run_play (010E:03D2) and at the instruction after it
(010E:03D7); the message log gets a marker at each record. For every snap the Python
after_play runs on the data segment recorded at the call, with the generator state and
the virtual clock read from it, and must give, at the return, the original's data segment
(every byte except the screen-only ones of report/check_trace.IGNORED), generator state,
and the same text (message log lines, hook and text) in the same order.

Far pointers to the far heap (player names) are followed into a full memory dump taken at
the first after_play call (EMU2_DUMP_FULL). --record writes OUT/<name>.snaps in the form of
report/check_trace.Recorder (make_snaps.py combines them).
"""
import argparse
import os
import struct
import sys
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(ORACLE), 'src'))
sys.path.insert(0, ORACLE)
sys.path.insert(0, os.path.join(ORACLE, 'report'))
import check_trace as rt  # noqa: E402  (oracle/report/check_trace.py)
from nflchallenge import after  # noqa: E402
from nflchallenge.engine import Engine  # noqa: E402
from nflchallenge.gametime import DSClock  # noqa: E402
from nflchallenge.report import NotPorted  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402

SPEC = {'at': [('after_play', 'in', '010E:03D2'), ('back', 'in', '010E:03D7')],
        'ds': [(0x0000, rt.DS_END)], 'stack': 32}
DUMP_AT = '+010E:03D2'
INJURY = 0x5C6E


def kind(a):
    """What after_play has to do on this snap."""
    if struct.unpack_from('<h', a.ds, INJURY)[0] != 0:
        return 'injury'
    return 'returns'


def check_one(a, b, full, texts):
    """(None or a description, not ported?) for one after_play call."""
    mem = rt.TraceMemory(a.ds, a.r['load'], full)
    rng = Rng()
    rng.state = struct.unpack_from('<I', a.ds, rt.RNG_STATE)[0]
    e = Engine(mem, rng, DSClock.from_memory(mem))
    try:
        after.after_play(e)
    except NotPorted as x:
        return 'not ported: %s' % x, True
    except Exception:                                    # noqa: BLE001
        return 'Python raised %s' % traceback.format_exc(limit=4).strip().splitlines()[-3:], False
    msgs = []
    want = struct.unpack_from('<I', b.ds, rt.RNG_STATE)[0]
    if rng.state != want:
        msgs.append('generator %08X, original %08X' % (rng.state, want))
    d = rt._diff(mem.ds, b.ds)
    if d:
        msgs.append(d)
    if e.screen.log != texts:
        k = next((i for i, (x, y) in enumerate(zip(e.screen.log, texts)) if x != y),
                 min(len(e.screen.log), len(texts)))
        msgs.append('text differs at line %d: Python %r, original %r' % (
            k, e.screen.log[k:k + 3], texts[k:k + 3]))
    return ('; '.join(msgs) or None), False


def calls(path):
    """(call record, return record, its record number) per after_play call."""
    recs = list(rt.curves_trace.records(path, SPEC))
    return [(r, recs[i + 1], i) for i, r in enumerate(recs)
            if r.k == 0 and i + 1 < len(recs) and recs[i + 1].k == 1]


def check_files(mt, msglog, fullpath, limit=20, record=None):
    full = bytearray(open(fullpath, 'rb').read())
    texts = rt.read_msglog(msglog)
    counts, bad, unported, msgs = Counter(), Counter(), Counter(), []
    rec = None
    for n, (a, b, i) in enumerate(calls(mt)):
        if record and rec is None:
            rec = rt.Recorder(a.r['load'], open(fullpath, 'rb').read(), run=after.after_play)
        k = kind(a)
        counts[k] += 1
        m, np = check_one(a, b, full, texts.get(i, []))
        if m:
            (unported if np else bad)[k] += 1
            if len(msgs) < limit:
                msgs.append('snap %d (%s): %s' % (n + 1, k, m))
        elif rec:
            rec.add(a, None, b)
    if rec and (bad or unported):
        msgs.append('not recorded: not every call matches')
    elif rec:
        with open(record, 'w') as f:
            f.write('\n'.join(rec.lines) + '\n')
    return counts, bad, unported, msgs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('out')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--ref', help='folder of reference runs (.rng) the traced games must equal')
    ap.add_argument('--record', action='store_true', help='write OUT/<name>.snaps (make_snaps.py input)')
    ap.add_argument('--trace')
    ap.add_argument('--msglog')
    ap.add_argument('--full')
    a = ap.parse_args()
    if a.trace:
        results = [('trace',) + check_files(a.trace, a.msglog, a.full,
                                            record=os.path.join(a.out, 'trace.snaps') if a.record else None)]
    else:
        out = os.path.abspath(a.out)
        os.makedirs(out, exist_ok=True)
        jobs = [j for j in (l.split('#')[0].split() for l in open(a.jobs_file)) if j]

        def one(j):
            mt, ml, fu = rt.trace_job(j, out, a.games, SPEC, DUMP_AT)
            counts, bad, unported, msgs = check_files(
                mt, ml, fu, record=os.path.join(out, j[0] + '.snaps') if a.record else None)
            if not a.keep:
                for p in (mt, fu):
                    os.remove(p)
            if not rt.same_game(j, out, a.ref):
                bad['(not the reference game)'] += 1
                counts['(not the reference game)'] += 1
                msgs.append('the traced game differs from %s' % a.ref)
            return j[0], counts, bad, unported, msgs
        with ThreadPoolExecutor(a.jobs) as ex:
            results = list(ex.map(one, jobs))
    total, tbad, tunp = Counter(), Counter(), Counter()
    for name, counts, bad, unported, msgs in results:
        total.update(counts)
        tbad.update(bad)
        tunp.update(unported)
        print('%-6s %s' % (name, ' '.join('%s %d' % kv for kv in sorted(counts.items()))))
        for m in msgs:
            print('       ' + m)
    print('TOTAL ' + ' '.join('%s %d ok / %d differ / %d not ported' % (
        k, n - tbad[k] - tunp[k], tbad[k], tunp[k]) for k, n in sorted(total.items())))
    print('RESULT %s' % ('MATCH' if not tbad and not tunp else 'DIFFER' if tbad else 'INCOMPLETE'))


if __name__ == '__main__':
    main()
