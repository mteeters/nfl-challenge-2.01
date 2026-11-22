"""What each loader produces, and how to compare it between the original and the port.

A snapshot is the canonical form of a loader's output: the bytes of every data-segment
field it writes, with each far pointer replaced by the bytes it points to (heap addresses
differ between the original and the port; see nflchallenge.memory). It can be taken from
a Python Memory or from an oracle dump (DumpMemory), so the two can be compared, or
stored as a digest (tests/data/loaders.txt).
"""
import hashlib
import struct

from nflchallenge.memory import DSEG, Memory

DGROUP_END = 0xB470        # DGROUP is 0xB470 bytes; DS offsets above alias the far heap

# ---------------------------------------------------------------- oracle dumps


class Dump:
    """A full-memory dump (emu2 EMU2_DUMP_FULL): an 8-byte header (load segment, SS, SP,
    DS) and memory from the load image to 1 MB."""

    def __init__(self, path):
        b = open(path, 'rb').read()
        self.load_seg, self.ss, self.sp, self.dsreg = struct.unpack('<4H', b[:8])
        self.mem = b[8:]

    def ds(self):
        return self.mem[DSEG * 16:DSEG * 16 + 0x10000]


class DumpMemory(Memory):
    """A Memory whose data segment and far pointers come from a dump. Pointers stored by
    the original have the load segment added; blocks the port allocates later live in
    the port's own heap as usual."""

    def __init__(self, dump):
        super().__init__(dump.ds())
        self.dump = dump
        self.image = bytearray(dump.mem)

    def _block(self, ptr):
        seg, off = ptr >> 16, ptr & 0xFFFF
        if seg in (DSEG, DSEG + self.dump.load_seg):
            return self.ds, off
        if seg in self.heap:
            return self.heap[seg], off
        return self.image, ((seg - self.dump.load_seg) & 0xFFFF) * 16 + off


# ---------------------------------------------------------------- snapshots
# items:  ('b', off, n)          n bytes of DS
#         ('s', off)             NUL-terminated string at DS:off
#         ('ps', off)            far pointer at DS:off -> NUL-terminated string
#         ('pb', off, n)         far pointer at DS:off -> n bytes (n may be a function of mem)
#         ('p', off)             far pointer at DS:off; only whether it is null is compared
# A null pointer gives b'<null>'. Every pointer field is listed, so ptr_fields() knows
# which DS words may legitimately differ.


def _pbp_items():
    items = []
    for r in range(45):                              # 0x48-byte records, 87C0..9468
        base = 0x87C0 + r * 0x48
        for k in range(11):
            items += [('b', base + 6 * k, 2), ('pb', base + 6 * k + 2, lambda m, a=base + 6 * k: m.uw(a) + 3)]
        items += [('b', base + 66, 2), ('pb', base + 68, lambda m, a=base + 66: m.uw(a))]
    for r in range(52):                              # 0x42-byte records, 94D5..A23D
        base = 0x94D5 + r * 0x42
        for k in range(11):
            items += [('b', base + 6 * k, 2), ('pb', base + 6 * k + 2, lambda m, a=base + 6 * k: m.uw(a) + 4)]
    items += [('pb', 0xA23D + 4 * i, 22) for i in range(26)]
    items += [('pb', 0x9468 + 4 * i, 22) for i in range(16)]
    items += [('b', 0x94A8, 45), ('b', 0xA2A5, 52)]
    return items


def _plyb_items():
    items = [('b', 0x83C9, 2), ('b', 0x6B89, 97 * 52)]
    for i in range(97):
        d = 0x7F3D + 12 * i
        items += [('b', d, 8), ('ps', d + 8)]
    return items


def _menu_items():
    items = []
    for w in range(9):                               # 5 offense + 4 defense windows
        base = 0x6793 + 0x1C * w
        n = lambda m, a=base: max(m.sw(a + 0xA), 0)
        items += [('b', base, 0x10), ('p', base + 0x10), ('pb', base + 0x14, n), ('pb', base + 0x18, n)]
        # +0x10: the window's screen save area (display only: pointer, content not compared)
    return items


SPEC = {
    'config': [('s', 0x514A), ('b', 0x515E, 6), ('b', 0x5164, 4)],
    'league': [('b', 0xB12E, 2)] + [(k, a + 4 * i) for i in range(28) for k, a in (('ps', 0xB138), ('ps', 0xB1B8))]
              + [('b', 0xB284, 0x24)],
    'selected': [('b', 0x83CB, 0x62), ('b', 0xB134, 4)],
    'pbp': _pbp_items(),
    'plyb': _plyb_items(),
    'pls': [('b', 0x689D, 24), ('b', 0x6781, 6), ('b', 0x678D, 2), ('b', 0x864B, 2),
            ('b', 0x457E, 4), ('b', 0x44A4, 2), ('b', 0x68FC, 45 * 7), ('b', 0x6A37, 26 * 7),
            ('b', 0x6AED, 4)] + _menu_items(),
    'menus': [('p', 0x6891), ('p', 0x8513), ('s', 0x15AF)]
             + [it for e in (0x4157, 0x4167, 0x4177, 0x4187, 0x4197)
                for it in (('b', e, 8), ('ps', e + 8), ('p', e + 0xC))],
    'curves': [('b', 0x5E39, 0x78), ('b', 0x5EB1, 0x209 * 2), ('b', 0x62C3, 0x209 * 2)],
}


def team_items(team):
    t = 0x516A if team == 1 else 0x5478
    items = [('b', t, 2)]
    for i in range(49):
        p = t + 2 + 15 * i
        items += [('b', p, 11), ('ps', p + 11)]
    items += [('b', t + 0x2E1, 0x22), ('b', 0x4512, 6),
              ('b', 0x8499 if team == 1 else 0x849B, 2), ('b', 0x849D if team == 1 else 0x849F, 2),
              ('ps', 0x4418), ('ps', 0x441C), ('s', 0x514A),
              ('b', 0x6B61 if team == 1 else 0x6B75, 20)]   # the special-teams pick (196D:097B)
    return items


SPEC['team1'] = team_items(1)
SPEC['team2'] = team_items(2)

# Which oracle dumps (make_dumps.DUMP_AT) bracket each loader.
BRACKET = {
    'config': ('config_in', 'config_out'), 'league': ('league_in', 'league_out'),
    'menus': ('menus_in', 'menus_out'), 'pbp': ('pbp_in', 'pbp_out'), 'plyb': ('pbp_out', 'plyb_out'), 'pls': ('plyb_out', 'pls_out'),
    'curves': ('curves_in', 'curves_out'), 'team1': ('team1_in', 'team1_out'),
    'team2': ('team2_in', 'team2_out'),
}

# DS bytes the original changes during a loader that the port does not reproduce, and why.
RUNTIME = [(0x3C32, 4, 'C runtime: heap break (far pointer)'),
           (0xB38F, 4, 'C runtime: malloc free-list head'),
           (0xB130, 4, 'FILE pointer of the start-up code (a C runtime handle)'),
           (0xB397, 1, 'C runtime: DOS error code of the last failed call (fopen)'),
           (0xB440, 0x30, 'C runtime: stream table (stdout, after a message is printed)'),
           (0x0000, 0x50, 'display: window-drawing scratch of 14F0:0006'),
           (0x5033, 0x21, 'display: screen geometry, cursor and colour (1575:0005 ...)')]
NOT_HERE = {}                   # (the special-teams pick, 196D:097B, is ported since step 3.12)


def _n(mem, n):
    return n(mem) if callable(n) else n


def snapshot(mem, items):
    out = bytearray()
    for it in items:
        kind, off = it[0], it[1]
        if kind == 'b':
            n = _n(mem, it[2])
            out += bytes(mem.ub(off + i) for i in range(n))
        elif kind == 's':
            out += mem.cstr(off) + b'\0'
        else:
            p = mem.ul(off)
            if p == 0:
                out += b'<null>'
            elif kind == 'p':
                out += b'<ptr>'
            elif kind == 'ps':
                out += mem.far_cstr(p) + b'\0'
            else:
                out += mem.far_bytes(p, _n(mem, it[2]))
    return bytes(out)


def digest(mem, loader):
    return hashlib.sha256(snapshot(mem, SPEC[loader])).hexdigest()


def ptr_fields(items):
    return {it[1] + i for it in items if it[0] in ('ps', 'pb', 'p') for i in range(4)}


def unexplained(py, orig, loader):
    """DS offsets below DGROUP_END where py and orig differ, other than pointer values,
    runtime bookkeeping and parts of the routine ported in a later step."""
    allowed = ptr_fields(SPEC[loader])
    for off, n, _why in RUNTIME + NOT_HERE.get(loader, []):
        allowed.update(range(off, off + n))
    return [i for i in range(DGROUP_END) if py.ds[i] != orig.ds[i] and i not in allowed]
