"""Check the STATS.LOG writer (step 3.11) against whole games of the original.

    python3 check_trace.py JOBS OUT [--games N] [--jobs J] [--keep] [--ref DIR] [--record]
    python3 check_trace.py x OUT --trace R01.mt --msglog R01.msglog --full R01.full --log STATS.LOG

Every game in JOBS is played in the debug emulator with a memory trace of the whole data
segment at the call of the writer in play_game (0031:0466, ov9 2091:0000) and at the
instruction after it (0031:046B), and the stack in each kicking section after its
heading (2091:3311, where the stack pointer is at the local bp-34h). For every call the Python statslog.write_logs runs on
the data segment recorded at the call (the files it writes start empty and carry over
from one game of a session to the next) and must give the original's data segment and
text at the return. The emulator ends the run when the session's last game has closed STATS.LOG, so
the last call has no return record: there Python must stop (issue #3: "WRITE", exit code
142) exactly when the original printed "WRITE". At the end of the session the files
Python wrote must equal the STATS.LOG (and AVGSTATS.LOG, when there is one) the original
left, byte for byte. (Issue #36: where the port stops as DOS does but the emulator,
reading its own vector table, goes on, the port's file must be the emulator's cut at a
2 KB boundary; counted as "oracle artifact".) In every kicking section the stack slot Python's statslog.Slot
holds must be the original's (the far pointer issue #3's fprintf takes as its format).

--record (one-game jobs) writes OUT/<name>.snaps for tests/data/statslog_snaps.txt.gz:
L load segment, I the data segment bytes the writer reads before writing them (from the
original's data segment at the call), F the far bytes it reads, and
H <SHA-256 of STATS.LOG> <length> <exit code or 0>.
"""
import hashlib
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
from nflchallenge import statslog  # noqa: E402
from nflchallenge.engine import Engine  # noqa: E402
from nflchallenge.gametime import DSClock  # noqa: E402
from nflchallenge.report import NotPorted  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402

SPEC = {'at': [('log', 'in', '0031:0466'), ('back', 'in', '0031:046B'),
               ('slot', 'in', '2091:3311')],
        'ds': [(0x0000, rt.DS_END)], 'stack': 32}
DUMP_AT = '+0031:0466'
# the far pointers to the two FILEs: DOS heap addresses like the window pointers
IGNORE = set(range(0xB116, 0xB11E))
LOGS = ('STATS.LOG', 'AVGSTATS.LOG')


def emu2_vector_byte(seg, off):
    """The byte the oracle's emulator has at seg:off in its interrupt vector table
    (emu2 dos.c: vector i = 0000:i; INT 21h stored at 00C0), or None outside it."""
    lin = (seg * 16 + off) & 0xFFFFF
    if lin >= 0x400:
        return None
    if lin in (0xC0, 0xC1):
        return (0xCD, 0x21)[lin - 0xC0]
    return lin // 4 if lin % 4 == 0 else 0


def run_dir_files(rundir):
    out = {}
    for f in os.listdir(rundir):
        if f.upper() in LOGS:
            out[f.upper()] = open(os.path.join(rundir, f), 'rb').read()
    return out


def record_call(a, full, files_out):
    """The lines --record writes for the call at record a (run once more, noting reads)."""
    reads, writes = set(), set()
    mem = rt.RecordMemory(a.ds, a.r['load'], bytearray(full), reads, writes)
    rng = Rng()
    rng.state = struct.unpack_from('<I', a.ds, rt.RNG_STATE)[0]
    e = Engine(mem, rng, DSClock.from_memory(mem))
    e.files = {}
    code = 0
    try:
        statslog.write_logs(e)
    except statslog.ProgramExit as x:
        code = x.code
    base = 8 - a.r['load'] * 16
    ds = {o: a.ds[o] for k, o in reads if k == 'ds' and not rt.RNG_STATE <= o < rt.RNG_STATE + 4}
    far = {o - base: full[o] for k, o in reads if k == 'full'}
    log = bytes(e.files.get(b'STATS.LOG', b''))
    lines = ['L %04X' % a.r['load'], 'I ' + rt._runs(ds)]
    if far:
        lines.append('F ' + rt._runs(far, 5))
    lines.append('H %s %d %d' % (hashlib.sha256(log).hexdigest(), len(log), code))
    files_out.extend(lines)


def check_files(mt, msglog, fullpath, logs, wrote=None, limit=20, record=None):
    """wrote: whether the original printed "WRITE" (None: unknown)."""
    full = bytearray(open(fullpath, 'rb').read())
    texts = rt.read_msglog(msglog)
    recs = list(rt.curves_trace.records(mt, SPEC))
    files = {}
    counts, bad, unported, msgs = Counter(), Counter(), Counter(), []
    stopped = False
    artifact = False
    for i, a in enumerate(recs):
        if a.k != 0:
            continue
        b, slots = None, []
        for r in recs[i + 1:]:
            if r.k == 2:
                w = struct.unpack_from('<2H', r.stack)
                slots.append((w[0], w[1]))
                continue
            if r.k == 1:
                b = r
            break
        probed = []
        statslog.SLOT_PROBE = lambda team, off, seg: probed.append((off, seg))
        counts['calls'] += 1
        mem = rt.TraceMemory(a.ds, a.r['load'], bytearray(full))
        rng = Rng()
        rng.state = struct.unpack_from('<I', a.ds, rt.RNG_STATE)[0]
        e = Engine(mem, rng, DSClock.from_memory(mem))
        e.files = files
        try:
            statslog.write_logs(e)
            exited = None
        except statslog.ProgramExit as x:
            exited = x
        except NotPorted as x:
            unported['calls'] += 1
            msgs.append('call %d: not ported: %s' % (counts['calls'], x))
            break
        except Exception:                                # noqa: BLE001
            bad['calls'] += 1
            msgs.append('call %d: Python raised %s' % (counts['calls'], traceback.format_exc(
                limit=6).strip().splitlines()[-3:]))
            break
        statslog.SLOT_PROBE = None
        if exited is not None and len(probed) < len(slots):
            slots = slots[:len(probed)]                 # Python stopped earlier (#36)
        counts['kicking slots'] += len(slots)
        if probed != slots:
            bad['kicking slots'] += 1
            msgs.append('call %d: kicking-section stack slots: Python %s, original %s' % (
                counts['calls'], ['%04X:%04X' % (s_, o) for o, s_ in probed],
                ['%04X:%04X' % (s_, o) for o, s_ in slots]))
        if b is None:                                   # the last call of the run
            if (wrote is False and exited is not None and getattr(exited, 'slot', None)
                    and emu2_vector_byte(*exited.slot) == 0):
                # issue #36: DOS stops here (the port), the emulator reads a zero byte
                counts['oracle artifact (#36)'] += 1
                artifact = True
            elif wrote is not None and wrote != (exited is not None):
                bad['calls'] += 1
                msgs.append('call %d: %s' % (counts['calls'], 'the original stopped ("WRITE"), Python did not'
                                             if wrote else 'Python stopped (%s), the original did not' % exited))
            elif exited is not None:
                counts['stopped (issue #3)'] += 1
                stopped = True
            break
        if exited is not None:
            bad['calls'] += 1
            msgs.append('call %d: Python stopped (%s), the original did not' % (counts['calls'], exited))
            break
        m = []
        if rng.state != struct.unpack_from('<I', b.ds, rt.RNG_STATE)[0]:
            m.append('generator differs')
        saved = {o: (mem.ds[o], b.ds[o]) for o in IGNORE}
        for o in IGNORE:
            mem.ds[o] = b.ds[o]
        d = rt._diff(mem.ds, b.ds)
        if d:
            m.append(d)
        if e.screen.log != texts.get(i, []):
            m.append('text differs: Python %r, original %r' % (e.screen.log[:3], texts.get(i, [])[:3]))
        if m:
            bad['calls'] += 1
            if len(msgs) < limit:
                msgs.append('call %d: %s' % (counts['calls'], '; '.join(m)))
        del saved
    if record is not None and counts['calls'] == 1 and not bad and not unported:
        lines = []
        record_call(recs[0], full, lines)
        with open(record, 'w') as fh:
            fh.write('\n'.join(lines) + '\n')
    got = {k.decode('latin-1').upper() if isinstance(k, bytes) else k.upper(): bytes(v)
           for k, v in files.items()}
    for name in sorted(set(got) | set(logs)):
        counts['files'] += 1
        if artifact and name == 'STATS.LOG':
            g, w = got.get(name, b''), logs.get(name, b'')
            if len(g) % 2048 == 0 and len(g) <= len(w) and w[:len(g)] == g:
                continue                                # the emulator's file, cut as on DOS
        if got.get(name) != logs.get(name):
            bad['files'] += 1
            g, w = got.get(name, b''), logs.get(name, b'')
            k = next((j for j, (x, y) in enumerate(zip(g, w)) if x != y), min(len(g), len(w)))
            msgs.append('%s differs at byte %d (Python %d bytes, original %d): Python %r, original %r' % (
                name, k, len(g), len(w), g[k:k + 40], w[k:k + 40]))
    return counts, bad, unported, msgs, stopped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('out')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--ref', help='folder of reference runs (.rng) the traced games must equal')
    ap.add_argument('--record', action='store_true', help='write OUT/<name>.snaps (one-game jobs)')
    ap.add_argument('--trace')
    ap.add_argument('--msglog')
    ap.add_argument('--full')
    ap.add_argument('--log', help='the STATS.LOG of the traced run (with --trace)')
    a = ap.parse_args()
    if a.trace:
        logs = {'STATS.LOG': open(a.log, 'rb').read()} if a.log else {}
        results = [('trace',) + check_files(a.trace, a.msglog, a.full, logs)[:4]]
    else:
        out = os.path.abspath(a.out)
        os.makedirs(out, exist_ok=True)
        jobs = [j for j in (l.split('#')[0].split() for l in open(a.jobs_file)) if j]

        os.environ['NFL_SAVE_ERR'] = '1'                # the runner keeps the game's stderr

        def one(j):
            mt, ml, fu = rt.trace_job(j, out, a.games, SPEC, DUMP_AT)
            logs = run_dir_files(os.path.join(out, 'run', j[0]))
            err = open(os.path.join(out, 'run', j[0] + '.err'), 'rb').read()
            counts, bad, unported, msgs, _s = check_files(
                mt, ml, fu, logs, b'WRITE' in err,
                record=os.path.join(out, j[0] + '.snaps') if a.record else None)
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
