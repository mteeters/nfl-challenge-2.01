"""Game memory: the data segment DGROUP as the original lays it out, and the far heap.

The port keeps every global of the game in a 64 KB bytearray with the original's layout
(`DS:xxxx` in the docs is offset xxxx here). Code reads and writes it through typed
accessors, so 16-bit wrap-around, signed bytes, overlapping fields and writes past the
end of an array behave as they do in the original, and any function can be tested by
loading the data segment from an oracle dump taken at its entry and comparing the result
with a dump taken at its exit.

Far pointers. The game allocates some data on the far heap (malloc, 1622:000A): play
names, the play-by-play path tables, player names, ... A far pointer is a 32-bit value
(segment << 16 | offset) stored in memory like any other value. Pointers into the data
segment use segment DSEG (0x23D6, the EXE-relative number; the original's pointers have
the load segment added). Each heap block gets a segment of its own from HEAP_SEG upward,
offset 0. The original's heap addresses depend on what DOS and the C runtime allocated
before, so they are not reproduced: a comparison with the oracle checks the bytes a
pointer leads to, not the pointer's value.

The initial contents of the data segment (the game's own tables, texts and default
values) come from the package's data file nflchallenge/data/dgroup.txt, extracted once
from NFL.EXE 2.01 (analysis/tools/extract_dgroup.py); the rest of the segment is zero.
The port does not need NFL.EXE.
"""
import hashlib
import os

DSEG = 0x23D6                   # EXE-relative segment of DGROUP
HEAP_SEG = 0x8000               # first segment number given to a far heap block
EXE_MD5 = 'f5f17462baf4cfe1f5d5bf15be14ae7a'


DGROUP_FILE_OFF = 0x466C0      # the initialised data: overlay 11, the last bytes of the file
DGROUP_INIT_LEN = 0x5150
DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'dgroup.txt')


def read_dgroup_file(path=DATA_FILE, tables=None):
    """The initialised bytes of DGROUP: the package's hex listing, with the bytes it marks
    "--" taken from the named tables (nflchallenge.tables; all of them by default)."""
    from . import tables as tables_mod
    init = bytearray()
    moved = []
    for line in open(path, encoding='ascii'):
        if line.startswith('#') or not line.strip():
            continue
        head = line.split('|', 1)[0].split()
        off = int(head[0], 16)
        if off != len(init):
            raise ValueError('%s: row %04X out of order' % (path, off))
        for b in head[1:]:
            if b == '--':
                moved.append(len(init))
                init.append(0)
            else:
                init.append(int(b, 16))
    if len(init) != DGROUP_INIT_LEN:
        raise ValueError('%s: %d bytes, expected %d' % (path, len(init), DGROUP_INIT_LEN))
    from_tables = tables_mod.table_bytes(tables)
    if sorted(from_tables) != moved:
        missing = sorted(set(moved) - set(from_tables))
        extra = sorted(set(from_tables) - set(moved))
        raise ValueError('%s: bytes marked "--" and table bytes differ (no table: %s; '
                         'table over defined bytes: %s)' % (
                             path, ' '.join('%04X' % o for o in missing[:8]) or '-',
                             ' '.join('%04X' % o for o in extra[:8]) or '-'))
    for off, b in from_tables.items():
        init[off] = b
    return bytes(init)


def initial_dgroup():
    """The data segment as the game starts: the initialised data, then zeros."""
    ds = bytearray(0x10000)
    ds[:DGROUP_INIT_LEN] = read_dgroup_file()
    return ds


def dgroup_from_exe(path):
    """The same from NFL.EXE 2.01 itself (overlay 11, the last 0x5150 bytes of the file):
    used only to check the data file. Far pointers in it keep their EXE-relative segments
    (DSEG for the data segment); the original's loader adds the load segment to them,
    which the port does not need."""
    data = open(path, 'rb').read()
    if hashlib.md5(data).hexdigest() != EXE_MD5:
        raise ValueError('%s is not NFL.EXE 2.01 (md5 %s)' % (path, EXE_MD5))
    ds = bytearray(0x10000)
    ds[:DGROUP_INIT_LEN] = data[DGROUP_FILE_OFF:DGROUP_FILE_OFF + DGROUP_INIT_LEN]
    return ds


class Memory:
    def __init__(self, ds=None):
        self.ds = bytearray(0x10000) if ds is None else bytearray(ds)
        self.heap = {}                          # segment -> bytearray
        self.console = bytearray()              # text the game printed with DOS (printf)
        self._next_seg = HEAP_SEG
        self.dseg = DSEG                        # the segment far pointers to DS carry

    @classmethod
    def initial(cls):
        """Memory as the game starts (DGROUP from the package's data file)."""
        return cls(initial_dgroup())

    @classmethod
    def from_exe(cls, path):
        """The same, read from NFL.EXE (for checks against the original)."""
        return cls(dgroup_from_exe(path))

    # ---- data segment
    def ub(self, off):
        return self.ds[off & 0xFFFF]

    def sb(self, off):
        v = self.ds[off & 0xFFFF]
        return v - 0x100 if v & 0x80 else v

    def uw(self, off):
        off &= 0xFFFF
        return self.ds[off] | self.ds[(off + 1) & 0xFFFF] << 8

    def sw(self, off):
        v = self.uw(off)
        return v - 0x10000 if v & 0x8000 else v

    def ul(self, off):
        return self.uw(off) | self.uw(off + 2) << 16

    def set_b(self, off, v):
        self.ds[off & 0xFFFF] = v & 0xFF

    def set_w(self, off, v):
        off &= 0xFFFF
        self.ds[off] = v & 0xFF
        self.ds[(off + 1) & 0xFFFF] = (v >> 8) & 0xFF

    def set_l(self, off, v):
        self.set_w(off, v)
        self.set_w(off + 2, v >> 16)

    def cstr(self, off, maxlen=0x10000):
        """The NUL-terminated string at DS:off (without the NUL)."""
        out = bytearray()
        while len(out) < maxlen and self.ds[(off + len(out)) & 0xFFFF]:
            out.append(self.ds[(off + len(out)) & 0xFFFF])
        return bytes(out)

    def set_cstr(self, off, s):
        for i, c in enumerate(bytes(s) + b'\0'):
            self.ds[(off + i) & 0xFFFF] = c

    # ---- far pointers and the far heap
    def malloc(self, n):
        """1622:000A: a new far heap block for n bytes (content undefined in the original;
        zero here). Returns the far pointer. Like the runtime's allocator the block holds
        at least 4 bytes and an even number (n is an unsigned word: -1 asks for 65535)."""
        n &= 0xFFFF
        size = 4 if n < 4 else (n + 1) & 0x1FFFE
        seg = self._next_seg
        self._next_seg += 1
        self.heap[seg] = bytearray(size)
        return seg << 16

    def free(self, ptr):
        """1628:0003. The block's bytes are kept (the original's are reused later)."""
        self.heap.pop(ptr >> 16, None)

    def _block(self, ptr):
        seg, off = ptr >> 16, ptr & 0xFFFF
        if seg == self.dseg:
            return self.ds, off
        if seg in self.heap:
            return self.heap[seg], off
        # A pointer the port never handed out: only a damaged data file (the original
        # overwriting its own pointer tables) gets here. It reads zeros and writes go
        # nowhere; the original would use whatever memory the stray pointer reaches.
        return bytearray(0x20000), off

    def far_ub(self, ptr, i=0):
        buf, off = self._block(ptr)
        return buf[off + i]

    def far_sb(self, ptr, i=0):
        v = self.far_ub(ptr, i)
        return v - 0x100 if v & 0x80 else v

    def far_set_b(self, ptr, i, v):
        buf, off = self._block(ptr)
        buf[off + i] = v & 0xFF

    def far_bytes(self, ptr, n):
        buf, off = self._block(ptr)
        return bytes(buf[off:off + n])

    def far_cstr(self, ptr, maxlen=0x10000):
        buf, off = self._block(ptr)
        end = off
        while end < len(buf) and end - off < maxlen and buf[end]:
            end += 1
        return bytes(buf[off:end])

    def far_set_cstr(self, ptr, s):
        buf, off = self._block(ptr)
        s = bytes(s) + b'\0'
        buf[off:off + len(s)] = s

    def ds_ptr(self, off):
        """A far pointer to DS:off."""
        return self.dseg << 16 | (off & 0xFFFF)
