"""Check play resolution (step 3.6) call by call against whole games of the original.

    python3 check_trace.py JOBS OUT [--games N] [--jobs J] [--keep] [--ref DIR] [--record]

Every game in JOBS (runner.py format) is played in the debug emulator with a memory trace
(EMU2_MEMTRACE) at the entry and the return of resolve_play (046C:0008 / 046C:04F3), each
record holding the registers, the top of the stack and the whole data segment. For every
call the Python resolve_play runs on the data segment recorded at entry, with the
generator state of DS:B2D0, and must leave the data segment exactly as the original's at
the return - every byte, except the bytes only the screen code writes (IGNORED) - with
the same result (AX) and generator state.

Prints the calls per kind of play and the differences; --keep keeps the trace files;
--record writes OUT/<name>.calls (the calls in compact form, make_calls.py input).
"""
import argparse
import os
import struct
import subprocess
import sys
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(ORACLE), 'src'))
sys.path.insert(0, ORACLE)
from nflchallenge import play  # noqa: E402
from nflchallenge.memory import DSEG, Memory  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


curves_trace = _load('curves_check_trace', os.path.join(ORACLE, 'curves', 'check_trace.py'))   # trace reading

DS_END = 0xB46F                      # the data segment up to the far heap
SPEC = {'at': [('resolve_play', 'in', '046C:0008'), ('resolve_play', 'out', '046C:04F3')],
        'ds': [(0x0000, DS_END)], 'stack': 32}
RNG_STATE = 0xB2D0
# bytes written during resolve_play by the hurry-up indicator (0C5F:04F2: window cursor
# and colour) - screen output, not part of the port
IGNORED = [(0x5033, 0x5053)]
KIND_NAMES = {1: 'run', 2: 'pass', 3: 'punt', 4: 'punt_ret', 5: 'fg', 6: 'kickoff', 7: 'ko_ret',
              8: 'coffin', 9: 'coffin_ret', 10: 'onside', 11: 'onside_rec', 12: 'squib',
              13: 'squib_ret', 14: 'int_ret', 15: 'fum_ret', 20: 'free_kick'}


def ignored(off):
    return any(a <= off <= b for a, b in IGNORED)


def run_call(a):
    """Python resolve_play on the entry record: (memory, result, generator state)."""
    mem = Memory(a.ds)
    rng = Rng()
    rng.state = struct.unpack_from('<I', a.ds, RNG_STATE)[0]
    kind = a.sw(4)
    outs = []
    for k in range(5):
        seg, off = a.ptr(6 + 4 * k)
        if seg != DSEG:
            raise ValueError('output pointer %d not in the data segment' % k)
        outs.append(off)
    y = play.resolve_play(mem, rng, kind, tuple(outs))
    return mem, y, rng.state


def diff_ds(got, want):
    out = []
    for off in range(0, DS_END + 1):
        if off == RNG_STATE:
            continue
        if RNG_STATE <= off < RNG_STATE + 4 or ignored(off):
            continue
        if got[off] != want[off]:
            out.append(off)
    return out


def check_call(a, b):
    """None if Python agrees with the original on this call, else a description."""
    kind = a.sw(4)
    try:
        mem, y, state = run_call(a)
    except Exception as e:                      # noqa: BLE001 - reported as a difference
        return 'kind %d: Python raised %s: %s' % (kind, type(e).__name__, traceback.format_exc(limit=3).strip().splitlines()[-1])
    msgs = []
    if y != curves_trace.s16(b.r['ax']):
        msgs.append('result %d, original %d' % (y, curves_trace.s16(b.r['ax'])))
    want_state = struct.unpack_from('<I', b.ds, RNG_STATE)[0]
    if state != want_state:
        msgs.append('generator %08X, original %08X' % (state, want_state))
    bad = diff_ds(mem.ds, b.ds)
    if bad:
        shown = ', '.join('%04X: %02X/%02X' % (o, mem.ds[o], b.ds[o]) for o in bad[:12])
        msgs.append('%d bytes differ (Python/original) %s%s' % (len(bad), shown, ' ...' if len(bad) > 12 else ''))
    if msgs:
        return 'kind %d: %s' % (kind, '; '.join(msgs))
    return None


def trace_job(job, out, games):
    name = job[0]
    path = os.path.join(out, '%s.mt' % name)
    if os.path.exists(path):
        os.remove(path)
    env = dict(os.environ, EMU2_MEMTRACE=path,
               EMU2_MEMTRACE_AT=','.join('+' + addr for _f, _k, addr in SPEC['at']),
               EMU2_MEMTRACE_DS=','.join('%04X-%04X' % r for r in SPEC['ds']),
               EMU2_MEMTRACE_STACK=str(SPEC['stack']),
               EMU2_MEMTRACE_MAX=str(1 << 40))
    code = ('import sys; sys.path.insert(0, %r); import runner; '
            'runner.run_one(%r, %d, %r, %r, %r, %d, runner.league(runner.GAME), 0)'
            % (ORACLE, name, int(job[1]), job[2], job[3], os.path.join(out, 'run'), games))
    subprocess.run([sys.executable, '-c', code], env=env, capture_output=True)
    return path


def same_game(job, out, ref):
    import cmp
    if not ref:
        return True
    return cmp.load_rng(os.path.join(ref, job[0] + '.rng')) == cmp.load_rng(os.path.join(out, 'run', job[0] + '.rng'))


def check_job(job, out, games, keep, ref, record=False):
    counts, bad, msgs = Counter(), Counter(), []
    rec = Recorder() if record else None
    path = trace_job(job, out, games)
    for _fn, a, b in curves_trace.calls(path, SPEC):
        kind = KIND_NAMES.get(a.sw(4), str(a.sw(4)))
        counts[kind] += 1
        m = check_call(a, b)
        if m:
            bad[kind] += 1
            if len(msgs) < 8:
                msgs.append(m)
        if rec:
            rec.add(a, b)
    if not keep and os.path.exists(path):
        os.remove(path)
    if not same_game(job, out, ref):
        bad['(not the reference game)'] += 1
        msgs.append('the traced game differs from %s' % ref)
    if rec:
        with open(os.path.join(out, job[0] + '.calls'), 'w') as f:
            f.write('\n'.join(rec.lines) + '\n')
    return job[0], counts, bad, msgs


class TrackingMemory(Memory):
    """Memory that notes which bytes a call reads before writing them, and which it writes."""

    def __init__(self, ds):
        super().__init__(ds)
        self.reads, self.writes = set(), set()

    def ub(self, off):
        off &= 0xFFFF
        if off not in self.writes:
            self.reads.add(off)
        return super().ub(off)

    def sb(self, off):
        v = self.ub(off)
        return v - 0x100 if v & 0x80 else v

    def uw(self, off):
        return self.ub(off) | self.ub(off + 1) << 8

    def set_b(self, off, v):
        self.writes.add(off & 0xFFFF)
        super().set_b(off, v)

    def set_w(self, off, v):
        self.set_b(off, v)
        self.set_b(off + 1, v >> 8)


def _runs(pairs):
    """{offset: byte} -> 'OFF:hexbytes' groups of consecutive offsets."""
    out, run_off, run = [], None, bytearray()
    for o in sorted(pairs):
        if run_off is not None and o == run_off + len(run):
            run.append(pairs[o])
            continue
        if run_off is not None:
            out.append('%04X:%s' % (run_off, run.hex().upper()))
        run_off, run = o, bytearray([pairs[o]])
    if run_off is not None:
        out.append('%04X:%s' % (run_off, run.hex().upper()))
    return ' '.join(out)


class Recorder:
    """The calls of one game in the compact form of tests/data/resolve_calls.txt.

    The test keeps one data segment per game, starting from the game's initial one
    (Memory.initial()). Per call: I = the bytes resolve_play reads (before writing them)
    whose value differs from that running copy, O = the bytes it writes whose value
    changes. The test applies I, runs the call and expects exactly O to change."""

    def __init__(self):
        self.cur = bytearray(Memory.initial().ds)
        self.lines = []

    def add(self, a, b):
        tm = TrackingMemory(a.ds)
        rng = Rng()
        rng.state = struct.unpack_from('<I', a.ds, RNG_STATE)[0]
        outs = tuple(a.ptr(6 + 4 * k)[1] for k in range(5))
        play.resolve_play(tm, rng, a.sw(4), outs)
        patch = {o: a.ds[o] for o in tm.reads if a.ds[o] != self.cur[o]}
        for o, v in patch.items():
            self.cur[o] = v
        changes = {o: b.ds[o] for o in tm.writes if b.ds[o] != self.cur[o] and not ignored(o)}
        self.lines.append('C %d %s %08X %d %08X' % (
            a.sw(4), ','.join('%04X' % o for o in outs), struct.unpack_from('<I', a.ds, RNG_STATE)[0],
            curves_trace.s16(b.r['ax']), struct.unpack_from('<I', b.ds, RNG_STATE)[0]))
        self.lines.append('I ' + _runs(patch))
        self.lines.append('O ' + _runs(changes))
        for o, v in changes.items():
            self.cur[o] = v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('out')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--ref', help='folder of reference runs (.rng) the traced games must equal')
    ap.add_argument('--record', action='store_true', help='write OUT/<name>.calls (make_calls.py input)')
    ap.add_argument('--trace', help='check this existing trace file instead of playing games')
    a = ap.parse_args()
    if a.trace:
        counts, bad, msgs = Counter(), Counter(), []
        rec = Recorder() if a.record else None
        for _fn, x, y in curves_trace.calls(a.trace, SPEC):
            if rec:
                rec.add(x, y)
            kind = KIND_NAMES.get(x.sw(4), str(x.sw(4)))
            counts[kind] += 1
            m = check_call(x, y)
            if m:
                bad[kind] += 1
                if len(msgs) < 20:
                    msgs.append(m)
        print(' '.join('%s %d/%d' % (k, n - bad[k], n) for k, n in sorted(counts.items())))
        for m in msgs:
            print('  ' + m)
        if rec:
            with open(a.out, 'w') as f:
                f.write('\n'.join(rec.lines) + '\n')
        sys.exit(1 if bad else 0)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    jobs = [j for j in (l.split('#')[0].split() for l in open(a.jobs_file)) if j]
    total, total_bad = Counter(), Counter()
    with ThreadPoolExecutor(a.jobs) as ex:
        for name, counts, bad, msgs in ex.map(lambda j: check_job(j, out, a.games, a.keep, a.ref, a.record), jobs):
            total.update(counts)
            total_bad.update(bad)
            print('%-6s %s%s' % (name, ' '.join('%s %d' % kv for kv in sorted(counts.items())),
                                 '' if not bad else '  DIFFER: ' + ' '.join('%s %d' % kv for kv in sorted(bad.items()))))
            for m in msgs:
                print('       ' + m)
            sys.stdout.flush()
    print('TOTAL ' + ' '.join('%s %d/%d' % (k, n - total_bad[k], n) for k, n in sorted(total.items())))
    print('RESULT %s' % ('MATCH' if not total_bad else 'DIFFER'))
    sys.exit(1 if total_bad else 0)


if __name__ == '__main__':
    main()
