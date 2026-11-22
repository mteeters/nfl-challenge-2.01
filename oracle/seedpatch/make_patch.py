"""Build patched NFL Challenge 2.01 executables from the original NFL.EXE.
The .bin files are assembled from the .asm sources (nasm -f bin X.asm -o X.bin).
  python3 make_patch.py NFL.EXE NFL_SEED.EXE seed           (seed file only)
  python3 make_patch.py NFL.EXE NFL_DET.EXE  seed clock     (seed file + virtual clock)
Each patch replaces one routine in place; relocation entries that pointed into
the replaced bytes are redirected to the patch's own dummy word."""
import os, struct, sys, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
PATCHES = {
    # name: (EXE segment, start offset, end offset (exclusive), binary, expected first bytes)
    'seed':  (0x1553, 0x00A3, 0x0124, 'seed.bin',  b'\x55\x8b\xec\x83\xec\x20'),
    'clock': (0x0AAB, 0x0D38, 0x0D8A, 'clock.bin', b'\x55\x8b\xec\x83\xec\x20\xb8\x00\x2c'),
    'init':  (0x1553, 0x000B, 0x00A3, 'init.bin',  b'\x55\x8b\xec\xb8\x05\x00'),
}
# words inside a patch that must still be relocated (segment immediates)
RELOC_TARGETS = {'init': [0x0041]}
ORIG_MD5 = 'f5f17462baf4cfe1f5d5bf15be14ae7a'
src, out, names = sys.argv[1], sys.argv[2], sys.argv[3:]
d = bytearray(open(src, 'rb').read())
if hashlib.md5(d).hexdigest() != ORIG_MD5:
    sys.exit('input is not the original NFL.EXE 2.01')
H = struct.unpack_from('<H', d, 8)[0] * 16
nrel = struct.unpack_from('<H', d, 6)[0]; rtab = struct.unpack_from('<H', d, 0x18)[0]
for name in names:
    seg, start, end, binf, sig = PATCHES[name]
    code = open(os.path.join(HERE, binf), 'rb').read()
    assert len(code) <= end - start, (name, len(code))
    dummy = start + code.rfind(b'\x00\x00', len(code) - 2)   # last word = dummy
    foff = H + seg * 16 + start
    assert bytes(d[foff:foff + len(sig)]) == sig, name
    d[foff:foff + (end - start)] = code + b'\x00' * (end - start - len(code))
    moved = []
    targets = list(RELOC_TARGETS.get(name, []))
    for i in range(nrel):
        o, s = struct.unpack_from('<HH', d, rtab + 4 * i)
        if seg * 16 + start <= s * 16 + o < seg * 16 + end:
            t = targets.pop(0) if targets else dummy
            struct.pack_into('<HH', d, rtab + 4 * i, t, seg)
            moved.append('%x->%x' % (o, t))
    assert not targets, ('not enough relocation entries to reuse', name)
    print('%-5s %04X:%04X-%04X  %d bytes, relocs -> %04X:%04X %s' % (name, seg, start, end, len(code), seg, dummy, moved))
open(out, 'wb').write(d)
print(out, hashlib.md5(d).hexdigest())
