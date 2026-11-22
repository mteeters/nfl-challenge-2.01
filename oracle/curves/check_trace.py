"""Check the step 3.5 helpers call by call against whole games of the original.

    python3 check_trace.py JOBS OUT [--games N] [--jobs J] [--keep] [--ref DIR]

Every game in JOBS (runner.py format) is played twice in the debug emulator with a memory
trace (EMU2_MEMTRACE): pass A records the entry and return of curve, curve_interp and
get_player_ratings, pass B those of yards_to_goal, yards_to_gain and team_dir, each with
the registers, the top of the stack and the data-segment ranges the function reads. For
every call the Python function runs on the memory recorded at entry, and its result
(AX, the random-number state, get_player_ratings' output) must equal the original's at
the return. Prints counts per function; --keep keeps the trace files.
"""
import argparse
import os
import struct
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(ORACLE), 'src'))
sys.path.insert(0, ORACLE)
from nflchallenge import curves, field  # noqa: E402
from nflchallenge.memory import DSEG, Memory  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402

DGROUP = DSEG
PASSES = {
    'A': {'at': [('curve', 'in', '0A77:0147'), ('curve', 'out', '0A77:0224'),
                 ('curve_interp', 'in', '0A77:0225'), ('curve_interp', 'out', '0A77:034B'),
                 ('get_player_ratings', 'in', '0A77:0035'), ('get_player_ratings', 'out', '0A77:0146')],
          'ds': [(0x5E39, 0x66D4), (0xB2D0, 0xB2D3), (0x57EC, 0x57ED), (0x5BE0, 0x5BE3),
                 (0x672F, 0x6734), (0x516A, 0x5785)],
          'stack': 256},
    'B': {'at': [('yards_to_goal', 'in', '0BFF:00E1'), ('yards_to_goal', 'out', '0BFF:00FF'),
                 ('yards_to_goal', 'out', '0BFF:0107'), ('yards_to_goal', 'out', '0BFF:010B'),
                 ('yards_to_gain', 'in', '0BFF:010C'), ('yards_to_gain', 'out', '0BFF:0133'),
                 ('team_dir', 'in', '0031:0D16'), ('team_dir', 'out', '0031:0D27'),
                 ('team_dir', 'out', '0031:0D2F'), ('team_dir', 'out', '0031:0D33')],
          'ds': [(0x57EC, 0x57ED), (0x5BE0, 0x5BE3), (0x672F, 0x6734)],
          'stack': 16},
}
REGS = ('cs', 'ip', 'ax', 'bx', 'cx', 'dx', 'si', 'di', 'bp', 'sp', 'ss', 'ds', 'es', 'load')


class Rec:
    def __init__(self, k, regs, stack, ds):
        self.k = k
        self.r = dict(zip(REGS, regs))
        self.stack = stack
        self.ds = ds

    def sw(self, off):                       # signed word on the stack at SP + off
        v = struct.unpack_from('<H', self.stack, off)[0]
        return v - 0x10000 if v & 0x8000 else v

    def ptr(self, off):                      # far pointer on the stack: (EXE-relative seg, off)
        o, s = struct.unpack_from('<HH', self.stack, off)
        return (s - self.r['load']) & 0xFFFF, o


def records(path, spec):
    size = 2 + 28 + spec['stack'] + sum(b - a + 1 for a, b in spec['ds'])
    data = open(path, 'rb').read()
    assert len(data) % size == 0, 'trace size'
    for pos in range(0, len(data), size):
        assert data[pos] == 0x4D
        k = data[pos + 1]
        regs = struct.unpack_from('<14H', data, pos + 2)
        stack = data[pos + 30:pos + 30 + spec['stack']]
        ds, q = bytearray(0x10000), pos + 30 + spec['stack']
        for a, b in spec['ds']:
            ds[a:b + 1] = data[q:q + b - a + 1]
            q += b - a + 1
        yield Rec(k, regs, stack, ds)


def calls(path, spec):
    """(function, entry record, return record) for every completed call."""
    open_ = {}
    for rec in records(path, spec):
        fn, kind, _addr = spec['at'][rec.k]
        if kind == 'in':
            open_.setdefault((fn, rec.r['sp']), []).append(rec)
        else:
            stack = open_.get((fn, rec.r['sp']))
            if stack:
                yield fn, stack.pop(), rec


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def check_call(fn, a, b):
    """None if Python agrees with the original on this call, else a description."""
    mem = Memory(a.ds)
    if fn == 'curve':
        cid = a.sw(4)
        rng = Rng()
        rng.state = struct.unpack_from('<I', a.ds, 0xB2D0)[0]
        got = curves.curve(mem, rng, cid)
        want_state = struct.unpack_from('<I', b.ds, 0xB2D0)[0]
        if got != s16(b.r['ax']) or rng.state != want_state:
            return 'curve(%d): Python %d state %08X, original %d state %08X' % (
                cid, got, rng.state, s16(b.r['ax']), want_state)
    elif fn == 'curve_interp':
        args = (a.sw(4), a.sw(6), a.sw(8))
        got = curves.curve_interp(mem, *args)
        if got != s16(b.r['ax']):
            return 'curve_interp%r: Python %d, original %d' % (args, got, s16(b.r['ax']))
    elif fn == 'get_player_ratings':
        tseg, toff = a.ptr(4)
        slot = a.sw(8)
        oseg, ooff = a.ptr(10)
        if tseg != DGROUP:
            return 'team pointer not in the data segment'
        got = curves.get_player_ratings(mem, toff, slot)
        if oseg == b.r['ss'] and 0 <= (ooff - b.r['sp']) & 0xFFFF <= len(b.stack) - 16:
            i = (ooff - b.r['sp']) & 0xFFFF
            want = list(struct.unpack_from('<8h', b.stack, i))
        elif oseg == DGROUP:
            want = list(struct.unpack_from('<8h', b.ds, ooff))
        else:
            return 'output buffer outside the recorded memory'
        if got != want or got[7] != s16(b.r['ax']):
            return 'get_player_ratings(%04X, %d): Python %r, original %r' % (toff, slot, got, want)
    elif fn == 'yards_to_goal':
        got = field.yards_to_goal(mem)
        if got != s16(b.r['ax']):
            return 'yards_to_goal: Python %d, original %d' % (got, s16(b.r['ax']))
    elif fn == 'yards_to_gain':
        got = field.yards_to_gain(mem)
        if got != s16(b.r['ax']):
            return 'yards_to_gain: Python %d, original %d' % (got, s16(b.r['ax']))
    elif fn == 'team_dir':
        got = field.team_dir(mem, a.sw(4))
        if got != s16(b.r['ax']):
            return 'team_dir(%d): Python %d, original %d' % (a.sw(4), got, s16(b.r['ax']))
    return None


def record_call(fn, a, b):
    """One line for tests/data/curve_calls.txt, or None (calls not recorded)."""
    w = lambda d, off: struct.unpack_from('<h', d, off)[0]
    if fn == 'curve':
        return 'C %d %08X %d %d %d %d %d %08X' % (
            a.sw(4), struct.unpack_from('<I', a.ds, 0xB2D0)[0], w(a.ds, field.OFFENSE),
            w(a.ds, field.DIR_TEAM1), w(a.ds, field.DIR_TEAM2), w(a.ds, field.BALL_ON),
            s16(b.r['ax']), struct.unpack_from('<I', b.ds, 0xB2D0)[0])
    if fn == 'get_player_ratings':
        _seg, toff = a.ptr(4)
        slot = a.sw(8)
        s = slot if 0 <= slot <= 0x15 else 0
        s = s - 0xB if s > 0xA else s
        player = struct.unpack_from('<b', a.ds, toff + 0x303 + s)[0]
        oseg, ooff = a.ptr(10)
        i = (ooff - b.r['sp']) & 0xFFFF
        out = struct.unpack_from('<8h', b.stack, i) if oseg == b.r['ss'] else struct.unpack_from('<8h', b.ds, ooff)
        return 'P %d %d %d %s' % (1 if toff == 0x516A else 2, slot, player, ' '.join(map(str, out)))
    if fn in ('yards_to_goal', 'yards_to_gain'):
        return 'Y %s %d %d %d %d %d %d' % (fn[-4:], w(a.ds, field.OFFENSE), w(a.ds, field.DIR_TEAM1),
                                            w(a.ds, field.DIR_TEAM2), w(a.ds, field.BALL_ON),
                                            w(a.ds, field.LINE_TO_GAIN), s16(b.r['ax']))
    return None


def trace_job(job, out, games, pass_name):
    spec = PASSES[pass_name]
    name = job[0]
    path = os.path.join(out, '%s.%s.mt' % (name, pass_name))
    env = dict(os.environ, EMU2_MEMTRACE=path,
               EMU2_MEMTRACE_AT=','.join('+' + addr for _f, _k, addr in spec['at']),
               EMU2_MEMTRACE_DS=','.join('%04X-%04X' % r for r in spec['ds']),
               EMU2_MEMTRACE_STACK=str(spec['stack']))
    code = ('import sys; sys.path.insert(0, %r); import runner; '
            'runner.run_one(%r, %d, %r, %r, %r, %d, runner.league(runner.GAME), 0)'
            % (ORACLE, name, int(job[1]), job[2], job[3], os.path.join(out, 'run' + pass_name), games))
    subprocess.run([sys.executable, '-c', code], env=env, capture_output=True)
    return path


def same_game(job, out, games, ref):
    """The traced games are the reference games (or, without one, both passes agree)."""
    import cmp
    runs = [os.path.join(out, 'run' + p, job[0] + '.rng') for p in PASSES]
    want = os.path.join(ref, job[0] + '.rng') if ref else runs[0]
    return all(cmp.load_rng(want) == cmp.load_rng(r) for r in runs)


def check_job(job, out, games, keep, ref, record=False):
    counts, bad, msgs = Counter(), Counter(), []
    lines = []
    for p in PASSES:
        path = trace_job(job, out, games, p)
        for fn, a, b in calls(path, PASSES[p]):
            counts[fn] += 1
            if record:
                line = record_call(fn, a, b)
                if line:
                    lines.append(line)
            m = check_call(fn, a, b)
            if m:
                bad[fn] += 1
                if len(msgs) < 5:
                    msgs.append(m)
        if not keep:
            os.remove(path)
    if not same_game(job, out, games, ref):
        bad['(not the reference game)'] += 1
        msgs.append('the traced game differs from %s' % (ref or 'the other pass'))
    if record:
        with open(os.path.join(out, job[0] + '.calls'), 'w') as f:
            f.write('\n'.join(lines) + '\n')
    return job[0], counts, bad, msgs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('out')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--ref', help='folder of reference runs (.rng) the traced games must equal')
    ap.add_argument('--record', action='store_true', help='write OUT/<name>.calls (make_calls.py input)')
    a = ap.parse_args()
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
    print('TOTAL ' + ' '.join('%s %d/%d' % (fn, n - total_bad[fn], n) for fn, n in sorted(total.items())))
    print('RESULT %s' % ('MATCH' if not total_bad else 'DIFFER'))
    sys.exit(1 if total_bad else 0)


if __name__ == '__main__':
    main()
