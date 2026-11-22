"""Check nflchallenge.softfloat against every soft-float call a game made.

Needs the debug emulator (sh oracle/setup.sh --debug) and a call log of segment 13F3:
    EMU2_CALLLOG=$PWD/fpcalls.txt EMU2_CALLLOG_SEG=+13F3:0000 EMU2_CALLLOG_MAX=100000000 \
    EMU2_CALLLOG_PTR=1  (set in a wrapper script given to runner.py as EMU2)
then  python3 check_calls.py RUN/fpcalls.txt
EMU2_CALLLOG_PTR adds the 4 bytes a float load reads / a float store writes.
"""
import collections
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'src'))
from nflchallenge import softfloat as sf  # noqa: E402

BIN = {0x02F1: sf.add, 0x02E8: sf.sub, 0x02DF: sf.rsub, 0x0426: sf.mul, 0x04EC: sf.div}
CMP = {0x05A7: sf.eq, 0x05AF: sf.ne, 0x05B7: sf.gt, 0x05BF: sf.ge, 0x05C7: sf.lt, 0x05CF: sf.le}
NAME = {0x02F1: 'add', 0x02E8: 'sub', 0x02DF: 'rsub', 0x0426: 'mul', 0x04EC: 'div', 0x05A7: 'eq', 0x05AF: 'ne',
        0x05B7: 'gt', 0x05BF: 'ge', 0x05C7: 'lt', 0x05CF: 'le', 0x0244: 'neg', 0x03E9: 'i2d', 0x03C4: 'u2d',
        0x03D8: 'l2d', 0x03B3: 'ul2d', 0x0254: 'd2i', 0x0294: 'd2l', 0x0648: 'ld32', 0x068E: 'st32',
        0x0143: 'ld64', 0x0621: 'st64'}


def words(tok):
    return [int(t[2:4] + t[0:2], 16) for t in tok]


def dbl(w, k=0):
    return w[k] | w[k + 1] << 16 | w[k + 2] << 32 | w[k + 3] << 48


def p32(tok):
    b = bytes.fromhex(tok[1:])
    return int.from_bytes(b, 'little')


def main(path):
    n, bad, ex = collections.Counter(), collections.Counter(), {}
    stack = []
    for line in open(path):
        p = line.split()
        if p[0] == 'E':
            ip = int(p[1], 16)
            ptr = p32(p[-1]) if p[-1].startswith('P') else None
            args = words([t for t in p[4:] if not t.startswith('P')])
            stack.append((ip, args, ptr))
        elif p[0] == 'X':
            ip = int(p[1], 16)
            while stack and stack[-1][0] != ip:
                stack.pop()
            if not stack:
                continue
            _, a, ptr_in = stack.pop()
            ptr_out = p32(p[-1]) if p[-1].startswith('P') else None
            r = words([t for t in p[7:] if not t.startswith('P')])
            name = NAME.get(ip)
            if name is None:
                continue
            if ip in BIN:
                exp, got = BIN[ip](dbl(a, 0), dbl(a, 4)), dbl(r)
            elif ip in CMP:
                exp, got = CMP[ip](dbl(a, 0), dbl(a, 4)), r[0]
            elif name == 'neg':
                exp, got = sf.neg(dbl(a)), dbl(r)
            elif name in ('i2d', 'u2d'):
                exp, got = getattr(sf, name)(a[0]), dbl(r)
            elif name in ('l2d', 'ul2d'):
                exp, got = getattr(sf, name)(a[0] | a[1] << 16), dbl(r)
            elif name == 'd2i':
                exp, got = sf.d2i(dbl(a)) & 0xFFFF, r[0]
            elif name == 'd2l':
                exp, got = sf.d2l(dbl(a)) & 0xFFFFFFFF, r[0] | r[1] << 16
            elif name == 'ld32':
                exp, got = sf.ld32(ptr_in), dbl(r)
            elif name == 'st32':
                f, d2 = sf.st32(dbl(a, 2))
                exp, got = (f, d2), (ptr_out, dbl(r))
            else:
                n[name] += 1
                continue
            n[name] += 1
            if exp != got:
                bad[name] += 1
                ex.setdefault(name, (line.strip()[:120], exp, got))
    return n, bad, ex


if __name__ == '__main__':
    n, bad, ex = main(sys.argv[1])
    print(sys.argv[1], 'calls', sum(n.values()), dict(sorted(n.items())), 'mismatches', dict(bad) or 'none')
    for k, v in ex.items():
        print(' ', k, v)
