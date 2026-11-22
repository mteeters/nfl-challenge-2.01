"""Run C-runtime test cases through the game's own runtime (CRTH.EXE in emu2) and through
nflchallenge.crt, and compare.

A case is one of
    ('sscanf', fmt, text)                           sscanf(text, fmt, a0..a19)
    ('file', content, mode, ops)                    fopen / ops / fclose on a file holding
                                                    content; ops: ('g',) getc, ('u', c)
                                                    ungetc, ('f', n) fgets, ('s', fmt) fscanf
    ('sprintf', fmt, args)                          sprintf(buf, fmt, ...); args is the bytes
                                                    the caller pushes (words, longs, doubles)
fmt and text are bytes without NUL. The result of a case is the list of byte strings the
harness writes for it (see crth.asm), so the original and the model compare exactly.

    available()                      CRTH.EXE and emu2 are built (oracle/setup.sh)
    run(cases) -> [result, ...]      the original
    model(case) -> result            nflchallenge.crt
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from nflchallenge import crt  # noqa: E402

BUILD = os.path.join(ROOT, 'oracle', 'build')
EMU2 = os.environ.get('EMU2', os.path.join(BUILD, 'emu2'))
EXE = os.path.join(BUILD, 'CRTH.EXE')
NARGS, ARGSZ = 20, 24
AREA = NARGS * ARGSZ
IN_MAX = 0x8000


def available():
    return os.path.isfile(EMU2) and os.path.isfile(EXE)


def encode(cases):
    """IN.BIN and the data files for a batch; the cases must fit in IN_MAX bytes."""
    rec = bytearray()
    files = {}
    for k, c in enumerate(cases):
        if c[0] == 'sscanf':
            rec += b'\x01' + c[1] + b'\0' + c[2] + b'\0'
        elif c[0] == 'sprintf':
            rec += b'\x03' + c[1] + b'\0' + struct.pack('<H', len(c[2])) + c[2]
        else:
            _kind, content, mode, ops = c
            name = 'F%04d.DAT' % k
            files[name] = content
            rec += b'\x02' + name.encode() + b'\0' + mode.encode() + b'\0'
            for op in ops:
                if op[0] == 'g':
                    rec += b'g'
                elif op[0] == 'u':
                    rec += b'u' + bytes([op[1]])
                elif op[0] == 'f':
                    rec += b'f' + bytes([op[1]])
                else:
                    rec += b's' + op[1] + b'\0'
            rec += b'\0'
    rec += b'\0'
    if len(rec) > IN_MAX:
        raise ValueError('batch too large: %d bytes' % len(rec))
    return bytes(rec), files


def decode(cases, out):
    results, pos = [], 0

    def take(n):
        nonlocal pos
        b = out[pos:pos + n]
        if len(b) != n:
            raise ValueError('OUT.BIN too short')
        pos += n
        return b

    for c in cases:
        if c[0] == 'sscanf':
            results.append([take(2 + AREA)])
            continue
        if c[0] == 'sprintf':
            results.append([take(258)])
            continue
        r = []
        for op in c[3]:
            if op[0] in ('g', 'u'):
                r.append(take(2))
            elif op[0] == 'f':
                r.append(take(258))
            else:
                r.append(take(2 + AREA))
        results.append(r)
    if pos != len(out):
        raise ValueError('OUT.BIN has %d extra bytes' % (len(out) - pos))
    return results


def run(cases):
    rec, files = encode(cases)
    d = tempfile.mkdtemp(prefix='crth')
    try:
        shutil.copy(EXE, os.path.join(d, 'NFL.EXE'))    # the overlay manager reopens NFL.EXE
        open(os.path.join(d, 'IN.BIN'), 'wb').write(rec)
        for name, content in files.items():
            open(os.path.join(d, name), 'wb').write(content)
        r = subprocess.run([EMU2, 'NFL.EXE'], cwd=d, env=dict(os.environ, EMU2_DET='1'),
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)
        if r.returncode != 0:
            raise RuntimeError('CRTH.EXE exit %d: %s' % (r.returncode, r.stderr[-300:]))
        outname = next(f for f in os.listdir(d) if f.lower() == 'out.bin')
        return decode(cases, open(os.path.join(d, outname), 'rb').read())
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _area(ret, stores):
    a = bytearray(b'\xaa' * AREA)
    for i, s in enumerate(stores):
        a[i * ARGSZ:i * ARGSZ + len(s)] = s[:AREA - i * ARGSZ]
    return struct.pack('<H', ret & 0xFFFF) + bytes(a)


def model(c):
    if c[0] == 'sprintf':
        text = crt.sprintf_raw(c[1], c[2])
        buf = bytearray(b'\xaa' * 256)
        buf[:len(text) + 1] = text + b'\0'
        return [b'\0\0' + bytes(buf)]          # the runtime's sprintf returns 0
    if c[0] == 'sscanf':
        stores = []
        n, _v = crt.sscanf(c[2], c[1], stores)
        return [_area(n, stores)]
    _kind, content, mode, ops = c
    s = crt.Stream(content, text='b' not in mode)
    r = []
    for op in ops:
        if op[0] == 'g':
            r.append(struct.pack('<H', s.getc() & 0xFFFF))
        elif op[0] == 'u':
            r.append(struct.pack('<H', s.ungetc(op[1]) & 0xFFFF))
        elif op[0] == 'f':
            got = s.fgets(op[1])
            buf = bytearray(b'\xaa' * 256)
            data = (got or b'') + b'\0'
            buf[:len(data)] = data
            r.append(struct.pack('<H', 1 if got else 0) + bytes(buf))
        else:
            stores = []
            n, _v = crt.fscanf(s, op[1], stores)
            r.append(_area(n, stores))
    return r


def batches(cases):
    """Split cases into batches that fit the harness input."""
    out, cur, size = [], [], 1
    for c in cases:
        n = len(encode([c])[0])
        if cur and size + n - 1 > IN_MAX - 64:
            out.append(cur)
            cur, size = [], 1
        cur.append(c)
        size += n - 1
    if cur:
        out.append(cur)
    return out
