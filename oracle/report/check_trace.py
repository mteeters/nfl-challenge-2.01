"""Check a snap and its report (step 3.7) against whole games of the original.

    python3 check_trace.py JOBS OUT [--games N] [--jobs J] [--keep] [--ref DIR]
    python3 check_trace.py x x --trace R01.mt --msglog R01.msglog --full R01.full

Every game in JOBS is played in the debug emulator with a memory trace of the whole data
segment at three points of run_play: its start (010E:0000), the call of stats_update
(010E:03CD) and the call of after_play (010E:03D2). The message log gets a marker at each
record. For every snap the Python run_play runs on the data segment recorded at the start
and must give, at the stats_update call, the original's data segment (every byte except
the screen-only ones in IGNORED), generator state and virtual clock (its time of day is in
the data segment), and the same text (message log lines, hook and text) in the same order. Then stats_update runs
on the data segment recorded at its call and must give the one recorded at after_play.

Far pointers to the far heap (play and player names) are followed into a full memory dump
taken at the first snap (EMU2_DUMP_FULL).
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
from nflchallenge import report, stats  # noqa: E402
from nflchallenge.engine import Engine  # noqa: E402
from nflchallenge.gametime import DSClock  # noqa: E402
from nflchallenge.memory import DSEG, Memory  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


curves_trace = _load('curves_check_trace', os.path.join(ORACLE, 'curves', 'check_trace.py'))

DS_END = 0xB46F
SPEC = {'at': [('run_play', 'in', '010E:0000'), ('stats', 'in', '010E:03CD'),
               ('after', 'in', '010E:03D2')],
        'ds': [(0x0000, DS_END)], 'stack': 32}
RNG_STATE = 0xB2D0
# bytes only the screen runtime writes: window scratch, cursor and colour, the runtime's
# own words (int86 / printf state)
IGNORED = [(0x0000, 0x004F), (0x5033, 0x5053), (0xB2F0, 0xB2FF)]
# far pointers to screen-save buffers on the far heap: the window table's (DS:84A1, 10 x
# 11 bytes, pointer at +7) and the animation pages' (DS:4C52, 4 x 4 bytes). Their values
# are DOS heap addresses; what they point to is screen contents, which the port does not
# keep (porting rule 0: far pointers are compared by what they point to)
IGNORED += [(0x84A1 + k * 0xB + 7, 0x84A1 + k * 0xB + 10) for k in range(10)]
IGNORED += [(0x4C52, 0x4C61)]
# the C runtime's far-heap rover (a far pointer into the DOS heap, read and written only by
# the allocator, 1628 free and 178A): the port keeps its own heap, so its value is a DOS
# address like the pointers above (seen in step 3.8, when the injury window stays open)
IGNORED += [(0x3C32, 0x3C35)]
# the far pointer to the last screen file read (130A:0AB0, DS:8513): a DOS heap address of a
# block that holds screen contents only (seen in step 3.10: the statistics screen, file J)
IGNORED += [(0x8513, 0x8516)]
CALL_NAMES = {1: 'run', 2: 'pass', 3: 'punt', 5: 'fg', 6: 'kickoff', 10: 'onside', 12: 'squib',
              17: 'kneel', 18: 'spike', 19: 'safety', 20: 'free_kick', 21: 'xp'}


def ignored(off):
    return any(a <= off <= b for a, b in IGNORED)


class TraceMemory(Memory):
    """The recorded data segment; other segments are read from the full dump."""

    def __init__(self, ds, load, full):
        super().__init__(ds)
        self.dseg = (DSEG + load) & 0xFFFF
        self.load = load
        self.full = full

    def _block(self, ptr):
        seg, off = ptr >> 16, ptr & 0xFFFF
        if seg == self.dseg:
            return self.ds, off
        return self.full, 8 + seg * 16 + off - self.load * 16


def read_msglog(path):
    """{record number: [(hook, text bytes)]} of the lines after each marker."""
    import re
    out, cur = {}, None
    for line in open(path, encoding='ascii'):
        line = line.rstrip('\n')
        if line.startswith('M|'):
            cur = out.setdefault(int(line[2:]), [])
            continue
        if cur is None:
            continue
        _n, hook, _caller, text = line.split('|', 3)
        raw = re.sub(r'\\x([0-9A-F]{2})', lambda m: chr(int(m.group(1), 16)), text).encode('latin-1')
        cur.append((int(hook), raw))
    return out


def _diff(got, want):
    bad = [o for o in range(DS_END + 1)
           if got[o] != want[o] and not ignored(o) and not RNG_STATE <= o < RNG_STATE + 4]
    if not bad:
        return None
    shown = ', '.join('%04X: %02X/%02X' % (o, got[o], want[o]) for o in bad[:12])
    return '%d bytes differ (Python/original) %s%s' % (len(bad), shown, ' ...' if len(bad) > 12 else '')


def check_stats(b, c, full):
    """None if stats_update agrees with the original, else a description."""
    mem = TraceMemory(bytearray(b.ds), b.r['load'], full)
    e = Engine(mem, Rng(), DSClock.from_memory(mem))
    try:
        stats.stats_update(e)
    except Exception:                                    # noqa: BLE001
        return 'stats: Python raised %s' % traceback.format_exc(limit=4).strip().splitlines()[-3:]
    d = _diff(mem.ds, c.ds)
    return 'stats: ' + d if d else None


def check_snap(a, b, full, texts):
    """None if Python agrees with the original on this snap, else a description."""
    call = struct.unpack_from('<h', a.ds, 0x5BE4)[0]
    mem = TraceMemory(a.ds, a.r['load'], full)
    rng = Rng()
    rng.state = struct.unpack_from('<I', a.ds, RNG_STATE)[0]
    e = Engine(mem, rng, DSClock.from_memory(mem))
    try:
        report.run_play(e)
    except report.NotPorted as x:
        return 'call %d: not ported: %s' % (call, x), True
    except Exception:                                    # noqa: BLE001
        return 'call %d: Python raised %s' % (call, traceback.format_exc(limit=4).strip().splitlines()[-3:]), False
    msgs = []
    want_state = struct.unpack_from('<I', b.ds, RNG_STATE)[0]
    if rng.state != want_state:
        msgs.append('generator %08X, original %08X' % (rng.state, want_state))
    d = _diff(mem.ds, b.ds)
    if d:
        msgs.append(d)
    if e.screen.log != texts:
        k = next((i for i, (x, y) in enumerate(zip(e.screen.log, texts)) if x != y),
                 min(len(e.screen.log), len(texts)))
        msgs.append('text differs at line %d: Python %r, original %r' % (
            k, e.screen.log[k:k + 3], texts[k:k + 3]))
    if msgs:
        return 'call %d: %s' % (call, '; '.join(msgs)), False
    return None, False


def snaps(path):
    """(entry record, stats record, after_play record or None, its record number) per
    snap."""
    recs = list(curves_trace.records(path, SPEC))
    out = []
    for i, r in enumerate(recs):
        if r.k == 0 and i + 1 < len(recs) and recs[i + 1].k == 1:
            c = recs[i + 2] if i + 2 < len(recs) and recs[i + 2].k == 2 else None
            out.append((r, recs[i + 1], c, i))
    return out


def check_files(mt, msglog, fullpath, limit=20, record=None):
    full = bytearray(open(fullpath, 'rb').read())
    texts = read_msglog(msglog)
    rec = None
    counts, bad, unported, msgs = Counter(), Counter(), Counter(), []
    for a, b, c, i in snaps(mt):
        if record and rec is None:
            rec = Recorder(a.r['load'], open(fullpath, 'rb').read())
        call = CALL_NAMES.get(struct.unpack_from('<h', a.ds, 0x5BE4)[0], '?')
        counts[call] += 1
        m, np = check_snap(a, b, full, texts.get(i, []))
        if not np:
            sm = check_stats(b, c, full) if c is not None else 'stats: no after_play record'
            if sm:
                m = (m + '; ' if m else 'call %d: ' % struct.unpack_from('<h', a.ds, 0x5BE4)[0]) + sm
        if rec and not m:
            rec.add(a, b, c)
        if m:
            (unported if np else bad)[call] += 1
            if len(msgs) < limit:
                msgs.append(m)
    if rec and (bad or unported):
        msgs.append('not recorded: not every snap matches')
    elif rec:
        with open(record, 'w') as f:
            f.write('\n'.join(rec.lines) + '\n')
    return counts, bad, unported, msgs


def trace_job(job, out, games, spec=None, dump_at='+010E:0000'):
    """Play one job with the memory trace of spec (default SPEC) and a full memory dump
    at the first time execution reaches dump_at."""
    spec = spec or SPEC
    name = job[0]
    for ext in ('.mt', '.full'):
        if os.path.exists(os.path.join(out, name + ext)):
            os.remove(os.path.join(out, name + ext))
    env = dict(os.environ, EMU2_MEMTRACE=os.path.join(out, name + '.mt'),
               EMU2_MEMTRACE_AT=','.join('+' + addr for _f, _k, addr in spec['at']),
               EMU2_MEMTRACE_DS=','.join('%04X-%04X' % r for r in spec['ds']),
               EMU2_MEMTRACE_STACK=str(spec['stack']),
               EMU2_DUMP_AT=dump_at, EMU2_DUMP_FULL='1', EMU2_DUMP_AT_MAX='1',
               EMU2_DUMP_PREFIX=os.path.join(out, name + '.dump'))
    code = ('import sys; sys.path.insert(0, %r); import runner; '
            'runner.run_one(%r, %d, %r, %r, %r, %d, runner.league(runner.GAME), 0)'
            % (ORACLE, name, int(job[1]), job[2], job[3], os.path.join(out, 'run'), games))
    subprocess.run([sys.executable, '-c', code], env=env, capture_output=True)
    os.replace(os.path.join(out, name + '.dump.00001.0'), os.path.join(out, name + '.full'))
    return (os.path.join(out, name + '.mt'), os.path.join(out, 'run', name + '.msglog'),
            os.path.join(out, name + '.full'))


def escape(text):
    """Text bytes as printable ASCII: other bytes and the backslash as \\xHH."""
    return ''.join(chr(c) if 0x20 <= c < 0x7F and c != 0x5C else '\\x%02X' % c for c in text)


class TrackedBuf:
    """A bytearray that notes the offsets read before being written, and those written."""

    def __init__(self, buf, key, reads, writes):
        self.buf, self.key, self.reads, self.writes = buf, key, reads, writes

    def __len__(self):
        return len(self.buf)

    def _read(self, o):
        if (self.key, o) not in self.writes:
            self.reads.add((self.key, o))

    def __getitem__(self, i):
        if isinstance(i, slice):
            r = range(*i.indices(len(self.buf)))
            for o in r:
                self._read(o)
            return self.buf[i]
        self._read(i)
        return self.buf[i]

    def __setitem__(self, i, v):
        if isinstance(i, slice):
            for o in range(*i.indices(len(self.buf))):
                self.writes.add((self.key, o))
        else:
            self.writes.add((self.key, i))
        self.buf[i] = v


class RecordMemory(TraceMemory):
    """TraceMemory whose data segment and far segments note reads and writes."""

    def __init__(self, ds, load, full, reads, writes):
        super().__init__(ds, load, full)
        self.ds = TrackedBuf(self.ds, 'ds', reads, writes)
        self.far = TrackedBuf(full, 'full', reads, writes)

    def _block(self, ptr):
        seg, off = ptr >> 16, ptr & 0xFFFF
        if seg == self.dseg:
            return self.ds, off
        return self.far, 8 + seg * 16 + off - self.load * 16


class Recorder:
    """The snaps of one game in the compact form of tests/data/report_snaps.txt.gz.

    Like the resolve recorder: one data segment per game from Memory.initial(), and per
    snap I = the data segment bytes read (before written) that differ from that running
    copy, O = the bytes run_play and stats_update write whose value changes (against the
    original at after_play). The far memory (heap names, fonts) starts empty: F = far
    bytes read that the game has not read or written before, as LINEAR:hex (linear
    address seg * 16 + off of the traced game's far pointers; L gives the game's load
    segment, which its data segment pointers carry). T = the text lines (hook, then the
    text with escape())."""

    def __init__(self, load, full, run=None):
        self.run = run or (lambda e: (report.run_play(e), stats.stats_update(e)))
        self.cur = bytearray(Memory.initial().ds)
        self.load = load
        self.full = bytearray(full)
        self.far_known = set()
        self.lines = ['L %04X' % load]

    def add(self, a, b, c):
        reads, writes = set(), set()
        before = bytes(self.full)
        mem = RecordMemory(a.ds, self.load, self.full, reads, writes)
        rng = Rng()
        rng.state = struct.unpack_from('<I', a.ds, RNG_STATE)[0]
        e = Engine(mem, rng, DSClock.from_memory(mem))
        self.run(e)
        skip = range(RNG_STATE, RNG_STATE + 4)
        patch = {o: a.ds[o] for k, o in reads if k == 'ds' and o not in skip and a.ds[o] != self.cur[o]}
        for o, v in patch.items():
            self.cur[o] = v
        base = 8 - self.load * 16              # full dump offset of linear address 0
        far = {o - base: before[o] for k, o in reads if k == 'full' and o not in self.far_known}
        self.far_known |= {o for k, o in reads | writes if k == 'full'}
        changes = {o: c.ds[o] for k, o in writes
                   if k == 'ds' and c.ds[o] != self.cur[o] and not ignored(o) and o not in skip}
        self.lines.append('S %d %08X %08X' % (struct.unpack_from('<h', a.ds, 0x5BE4)[0],
                                              struct.unpack_from('<I', a.ds, RNG_STATE)[0],
                                              struct.unpack_from('<I', c.ds, RNG_STATE)[0]))
        self.lines.append('I ' + _runs(patch))
        if far:
            self.lines.append('F ' + _runs(far, 5))
        self.lines.append('O ' + _runs(changes))
        for hook, text in e.screen.log:
            self.lines.append('T %d %s' % (hook, escape(text)))
        for o, v in changes.items():
            self.cur[o] = v


def _runs(pairs, width=4):
    """{offset: byte} -> 'OFF:hexbytes' groups of consecutive offsets."""
    out, run_off, run = [], None, bytearray()
    for o in sorted(pairs):
        if run_off is not None and o == run_off + len(run):
            run.append(pairs[o])
            continue
        if run_off is not None:
            out.append('%0*X:%s' % (width, run_off, run.hex().upper()))
        run_off, run = o, bytearray([pairs[o]])
    if run_off is not None:
        out.append('%0*X:%s' % (width, run_off, run.hex().upper()))
    return ' '.join(out)


def same_game(job, out, ref):
    """The traced game is the reference game (no reference: nothing to compare)."""
    import cmp
    if not ref:
        return True
    return cmp.load_rng(os.path.join(ref, job[0] + '.rng')) == cmp.load_rng(os.path.join(out, 'run', job[0] + '.rng'))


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
            mt, ml, fu = trace_job(j, out, a.games)
            counts, bad, unported, msgs = check_files(
                mt, ml, fu, record=os.path.join(out, j[0] + '.snaps') if a.record else None)
            if not a.keep:
                for p in (mt, fu):
                    os.remove(p)
            if not same_game(j, out, a.ref):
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
