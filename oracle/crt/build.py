"""Build CRTH.EXE: NFL.EXE 2.01 with main() replaced by the C-runtime harness (crth.asm).

    python3 build.py NFL.EXE CRTH.EXE

The harness is written over main (0000:0000, 799 bytes) and play_game after it (0031:000F,
1355 bytes), which the harness never calls. Relocation entries that pointed into these
bytes are redirected to the harness's last word, so the loader leaves the code alone.
crth.bin is assembled from crth.asm (nasm -f bin crth.asm -o crth.bin).
"""
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ORIG_MD5 = 'f5f17462baf4cfe1f5d5bf15be14ae7a'
START, END = 0x0000, 0x031F + 1355          # linear offsets in the load image
SIG = bytes.fromhex('558becff760aff7608ff7606')


def build(src, out):
    d = bytearray(open(src, 'rb').read())
    if hashlib.md5(d).hexdigest() != ORIG_MD5:
        raise SystemExit('input is not the original NFL.EXE 2.01')
    code = open(os.path.join(HERE, 'crth.bin'), 'rb').read()
    assert len(code) <= END - START and code[-2:] == b'\0\0'
    hdr = struct.unpack_from('<H', d, 8)[0] * 16
    assert bytes(d[hdr + START:hdr + START + len(SIG)]) == SIG
    d[hdr + START:hdr + END] = code + b'\x90' * (END - START - len(code))
    nrel, rtab = struct.unpack_from('<H', d, 6)[0], struct.unpack_from('<H', d, 0x18)[0]
    dummy = START + len(code) - 2
    moved = 0
    for i in range(nrel):
        o, s = struct.unpack_from('<HH', d, rtab + 4 * i)
        if START <= s * 16 + o < END:
            struct.pack_into('<HH', d, rtab + 4 * i, dummy, 0)
            moved += 1
    open(out, 'wb').write(d)
    return len(code), moved


if __name__ == '__main__':
    n, moved = build(sys.argv[1], sys.argv[2])
    print('%s: harness %d bytes, %d relocation entries redirected' % (sys.argv[2], n, moved))
