"""Check the game flow (step 3.10) against whole games of the original.

    python3 check_trace.py JOBS OUT [--games N] [--jobs J] [--keep] [--ref DIR] [--whole] [--record]
    python3 check_trace.py x OUT --trace R01.mt --msglog R01.msglog --full R01.full

Every game in JOBS is played in the debug emulator with a memory trace of the whole data
segment at the entry of play_game (0031:000F), at each call of play_quarter (0031:07FD),
at the instruction after each call (0031:0082, 00A2, 00C2, 00E2, 015C) and at the call
of the STATS.LOG writer (0031:0458); the message log gets a marker at each record.

Each piece between two records is run in Python from the data segment recorded at its
start (with the generator state and the virtual clock read from it) and must give the
original's data segment (every byte except report/check_trace.IGNORED), generator state
and text at its end:

    start    play_game entry -> first play_quarter call       game.game_start
    quarter  play_quarter call -> its return                  game.play_quarter
    between  play_quarter return -> next call, or the end     game.game_between

With --whole, each game is also run in one piece from play_game's entry, compared at
every record (game.play_game with a checkpoint), so nothing carried between the pieces
outside the data segment can hide.

--record writes OUT/<name>.snaps in the form of report/check_trace.Recorder, one record
per piece; its S line starts with the piece number (PIECE_CODE) instead of the play call
(make_snaps.py combines them).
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
from nflchallenge import game  # noqa: E402
from nflchallenge import pbp as port_pbp  # noqa: E402
from nflchallenge.engine import Engine  # noqa: E402
from nflchallenge.gametime import DSClock  # noqa: E402
from nflchallenge.report import NotPorted  # noqa: E402
from nflchallenge.rng import Rng  # noqa: E402
import pbp as oracle_pbp  # noqa: E402  (oracle/pbp.py: the event of a print, by its address)

RETURNS = ['0031:0082', '0031:00A2', '0031:00C2', '0031:00E2', '0031:015C']
SPEC = {'at': [('game', 'in', '0031:000F'), ('quarter', 'in', '0031:07FD')]
        + [('quarter_end', 'in', a) for a in RETURNS] + [('end', 'in', '0031:0458')],
        'ds': [(0x0000, rt.DS_END)], 'stack': 32}
KIND = [k for k, _i, _a in SPEC['at']]
DUMP_AT = '+0031:000F'
PIECE = {('game', 'quarter'): ('start', game.game_start),
         ('quarter', 'quarter_end'): ('quarter', game.play_quarter),
         ('quarter_end', 'quarter'): ('between', game.game_between),
         ('quarter_end', 'end'): ('between', game.game_between)}


PIECE_CODE = {'start': 0, 'quarter': 1, 'between': 2}
PIECE_RUN = {0: game.game_start, 1: game.play_quarter, 2: game.game_between}


class Recorder(rt.Recorder):
    """rt.Recorder for the pieces of the game flow."""

    def add_piece(self, name, a, c, first=False):
        code = PIECE_CODE[name]
        self.run = PIECE_RUN[code]
        n = len(self.lines)
        # the session's first start piece runs on the clock reset to 12:00:00.00
        # (see engine())
        saved = DSClock.from_memory
        if first:
            DSClock.from_memory = classmethod(lambda cls, mem: cls(mem))
        try:
            self.add(a, None, c)
        finally:
            DSClock.from_memory = saved
        f = self.lines[n].split()
        self.lines[n] = 'S %d %s %s' % (code, f[2], f[3])


def read_labels(path):
    """{record number: [event label of each text line]} (oracle/pbp.py event_of)."""
    out, cur = {}, None
    for line in open(path, encoding='ascii'):
        if line.startswith('M|'):
            cur = out.setdefault(int(line[2:]), [])
            continue
        if cur is None:
            continue
        _n, hook, caller, _text = line.rstrip('\n').split('|', 3)
        cur.append(oracle_pbp.event_of(caller) if hook == '1' else None)
    return out


def read_raw(path):
    """{record number: [raw message-log lines after its marker]}."""
    out, cur = {}, None
    for line in open(path, encoding='ascii'):
        if line.startswith('M|'):
            cur = out.setdefault(int(line[2:]), [])
        elif cur is not None:
            cur.append(line)
    return out


def kind(r):
    return KIND[r.k]


def engine(a, full, first=False):
    """The engine on record a. At the entry of the session's first play_game the virtual
    clock is the one the start-up seeding set back to 12:00:00.00 (step 3.3) without a
    read since, so the time of day in the data segment is older than the counter (first
    = True); everywhere else, the next game of a session included, the counter is the
    last read's."""
    mem = rt.TraceMemory(a.ds, a.r['load'], full)
    rng = Rng()
    rng.state = struct.unpack_from('<I', a.ds, rt.RNG_STATE)[0]
    clk = DSClock(mem) if first else DSClock.from_memory(mem)
    return Engine(mem, rng, clk)


def compare(e, b, texts, labels=None):
    msgs = []
    want = struct.unpack_from('<I', b.ds, rt.RNG_STATE)[0]
    if e.rng.state != want:
        msgs.append('generator %08X, original %08X' % (e.rng.state, want))
    d = rt._diff(e.mem.ds, b.ds)
    if d:
        msgs.append(d)
    if e.screen.log != texts:
        k = next((i for i, (x, y) in enumerate(zip(e.screen.log, texts)) if x != y),
                 min(len(e.screen.log), len(texts)))
        msgs.append('text differs at line %d of %d/%d: Python %r, original %r' % (
            k, len(e.screen.log), len(texts), e.screen.log[k:k + 2], texts[k:k + 2]))
    elif labels is not None and e.screen.labels != labels:
        k = next(i for i, (x, y) in enumerate(zip(e.screen.labels, labels)) if x != y)
        msgs.append('event label of line %d %r: Python %r, original %r' % (
            k, e.screen.log[k], e.screen.labels[k], labels[k]))
    return '; '.join(msgs) or None


def check_piece(a, b, full, texts, first=False, labels=None):
    """(None or a description, not ported?) for the piece from record a to record b."""
    name, run = PIECE[(kind(a), kind(b))]
    e = engine(a, full, first)
    try:
        more = run(e)
    except NotPorted as x:
        return 'not ported: %s' % x, True
    except Exception:                                    # noqa: BLE001
        return 'Python raised %s' % traceback.format_exc(limit=6).strip().splitlines()[-3:], False
    m = compare(e, b, texts, labels)
    if name == 'between' and more != (kind(b) == 'quarter'):
        m = (m + '; ' if m else '') + 'Python %s, the original %s' % (
            'plays another quarter' if more else 'ends the game', kind(b))
    return m, False


class Stop(Exception):
    pass


def check_whole(recs, start, full, texts, limit=5, labels=None, raw=None):
    """play_game in one run from recs[start] ('game'), compared at each later record up to
    'end'; with raw (read_raw), also the game's play-by-play (nflchallenge.pbp) against
    the one oracle/pbp.py makes of the same stretch of the message log. Returns (records
    compared, messages, not ported?)."""
    e = engine(recs[start], full, start == 0)
    state = {'i': start, 'n': 0, 'msgs': [], 'entries': []}

    def checkpoint(name):
        i = state['i'] + 1
        if i >= len(recs) or kind(recs[i]) != name:
            state['msgs'].append('record %d: Python reached %s, the original %s' % (
                i, name, kind(recs[i]) if i < len(recs) else 'nothing'))
            raise Stop
        m = compare(e, recs[i], texts.get(i - 1, []), (labels or {}).get(i - 1))
        state['n'] += 1
        if m and len(state['msgs']) < limit:
            state['msgs'].append('record %d (%s): %s' % (i, name, m))
        state['entries'] += [(h, lab, t) for (h, t), lab in zip(e.screen.log, e.screen.labels)]
        e.screen.clear()
        state['i'] = i
        if name == 'end':
            raise Stop
    e.checkpoint = checkpoint
    try:
        game.play_game(e)
    except Stop:
        pass
    except NotPorted as x:
        return state['n'], state['msgs'] + ['not ported: %s' % x], True
    except Exception:                                    # noqa: BLE001
        return state['n'], state['msgs'] + ['Python raised %s' % traceback.format_exc(
            limit=6).strip().splitlines()[-3:]], False
    if raw is not None and kind(recs[state['i']]) == 'end':
        lines = [ln for k in range(start, state['i']) for ln in raw.get(k, [])]
        want = oracle_pbp.convert(lines)
        got = port_pbp.convert(state['entries'])
        if got != want:
            k = next((j for j, (x, y) in enumerate(zip(got, want)) if x != y), min(len(got), len(want)))
            state['msgs'].append('play-by-play line %d of %d/%d: Python %r, original %r' % (
                k, len(got), len(want), got[k:k + 1], want[k:k + 1]))
        else:
            state['pbp'] = len(got)
    return state['n'], state['msgs'], False


def check_files(mt, msglog, fullpath, whole=False, limit=20, record=None):
    full = bytearray(open(fullpath, 'rb').read())
    rec = None
    texts = rt.read_msglog(msglog)
    labels = read_labels(msglog)
    recs = list(rt.curves_trace.records(mt, SPEC))
    counts, bad, unported, msgs = Counter(), Counter(), Counter(), []
    for i in range(len(recs) - 1):
        a, b = recs[i], recs[i + 1]
        key = (kind(a), kind(b))
        if key not in PIECE:
            continue
        name = PIECE[key][0]
        counts[name] += 1
        m, np = check_piece(a, b, bytearray(full), texts.get(i, []), i == 0, labels.get(i, []))
        if m:
            (unported if np else bad)[name] += 1
            if len(msgs) < limit:
                msgs.append('record %d (%s, quarter %d): %s' % (
                    i, name, struct.unpack_from('<h', a.ds, game.QUARTER)[0], m))
        elif record:
            if rec is None:
                rec = Recorder(a.r['load'], open(fullpath, 'rb').read())
            rec.add_piece(name, a, b, i == 0)
    if record and (bad or unported):
        msgs.append('not recorded: not every piece matches')
    elif record and rec:
        with open(record, 'w') as f:
            f.write('\n'.join(rec.lines) + '\n')
    if whole:
        for i, r in enumerate(recs):
            if kind(r) != 'game':
                continue
            counts['whole'] += 1
            n, m, np = check_whole(recs, i, bytearray(full), texts, labels=labels,
                                   raw=read_raw(msglog))
            if m:
                (unported if np else bad)['whole'] += 1
                msgs.extend('whole game from record %d: %s' % (i, x) for x in m)
    return counts, bad, unported, msgs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs_file')
    ap.add_argument('out')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--ref', help='folder of reference runs (.rng) the traced games must equal')
    ap.add_argument('--whole', action='store_true', help='also run each game in one piece')
    ap.add_argument('--record', action='store_true', help='write OUT/<name>.snaps (make_snaps.py input)')
    ap.add_argument('--trace')
    ap.add_argument('--msglog')
    ap.add_argument('--full')
    a = ap.parse_args()
    if a.trace:
        results = [('trace',) + check_files(a.trace, a.msglog, a.full, a.whole, record=os.path.join(
            a.out, 'trace.snaps') if a.record else None)]
    else:
        out = os.path.abspath(a.out)
        os.makedirs(out, exist_ok=True)
        jobs = [j for j in (l.split('#')[0].split() for l in open(a.jobs_file)) if j]

        def one(j):
            mt, ml, fu = rt.trace_job(j, out, a.games, SPEC, DUMP_AT)
            counts, bad, unported, msgs = check_files(
                mt, ml, fu, a.whole, record=os.path.join(out, j[0] + '.snaps') if a.record else None)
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
