"""Named tables of the game's built-in data, kept as readable TOML in nflchallenge/data.

The game's initialised data is in data/dgroup.txt as a hex listing. A table the port has
taken over is defined in a table file instead, and its bytes in dgroup.txt are written
"--". Memory.initial() assembles both; every "--" byte must come from exactly one table
and no table may cover a byte dgroup.txt defines, so the start-up memory stays the
original's byte for byte (tests/test_memory.py).

Table file format (TOML; one table per [section], in the original's memory order):

    [pen_scrimmage]
    address = 0x3D2C                    # DS offset of the first entry
    type = "int16"                      # every value: "int16", "double" or "farptr" ...
    columns = ["threshold", "code"]     # the values of one entry, in memory order
    rows = [                            # one entry per row (a value per column) ...
      [9780, 0],
    ]
    values = [ ... ]                    # ... or, with one column, one value per entry

    type = ["int16", "farptr"]          # ... or a type per column

int8 and uint8 are one byte (-128..127, 0..255; int8 where the code reads the byte
signed, uint8 where it reads it unsigned).
int16 values are written in decimal (-32768..65535). double values must be TOML floats;
the ones given are the original's exact doubles, printed so that they read back to the
same 64 bits (the original's compiler rounded some literals down, e.g. 0.01 is
0.009999999999999998). farptr values are far pointers into the data segment, written as
the data segment offset they point to (0x0000-0xFFFF; usually a string, which stays in
dgroup.txt and is shown in a comment); in memory they carry the data segment's number
(memory.DSEG), as in the original's executable.
"""
import os
import struct
import tomllib

from .memory import DSEG

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
TABLE_FILES = ('play_tables.toml', 'report_tables.toml', 'roster_tables.toml', 'coach_tables.toml')
TYPES = {'int16': 2, 'double': 8, 'farptr': 4, 'int8': 1, 'uint8': 1}


class Table:
    def __init__(self, name, addr, typ, columns, rows, source):
        self.name, self.addr, self.type, self.columns = name, addr, typ, columns
        self.rows, self.source = rows, source
        self.types = list(typ) if isinstance(typ, list) else [typ] * len(columns)

    def size(self):
        """Bytes per entry."""
        return sum(TYPES[t] for t in self.types)

    def encode(self):
        out = bytearray()
        for row in self.rows:
            for typ, v in zip(self.types, row):
                if typ == 'farptr':
                    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 0xFFFF:
                        raise ValueError('%s: %s: %r is not a data segment offset' % (self.source, self.name, v))
                    out += struct.pack('<HH', v, DSEG)
                elif typ in ('int8', 'uint8'):
                    lo, hi = (-0x80, 0x7F) if typ == 'int8' else (0, 0xFF)
                    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                        raise ValueError('%s: %s: %r is not a %s' % (self.source, self.name, v, typ))
                    out += struct.pack('<B', v & 0xFF)
                elif typ == 'int16':
                    if isinstance(v, bool) or not isinstance(v, int) or not -0x8000 <= v <= 0xFFFF:
                        raise ValueError('%s: %s: %r is not a 16-bit int' % (self.source, self.name, v))
                    out += struct.pack('<H', v & 0xFFFF)
                else:
                    if not isinstance(v, float):
                        raise ValueError('%s: %s: %r is not a float (write it with a decimal point)'
                                         % (self.source, self.name, v))
                    out += struct.pack('<d', v)
        return bytes(out)


def read_table_file(path):
    with open(path, 'rb') as f:
        data = tomllib.load(f)
    src = os.path.basename(path)
    tables = []
    for name, t in data.items():
        where = '%s [%s]' % (src, name)
        if not isinstance(t, dict):
            raise ValueError('%s: not a table' % where)
        unknown = set(t) - {'address', 'type', 'columns', 'rows', 'values'}
        if unknown:
            raise ValueError('%s: unknown keys %s' % (where, ', '.join(sorted(unknown))))
        typ = t.get('type')
        if not (typ in TYPES if isinstance(typ, str) else
                isinstance(typ, list) and typ and all(isinstance(x, str) and x in TYPES for x in typ)):
            raise ValueError('%s: type must be one of %s, or a list of them' % (where, ', '.join(TYPES)))
        if not isinstance(t.get('address'), int):
            raise ValueError('%s: address missing' % where)
        cols = t.get('columns')
        if not isinstance(cols, list) or not cols:
            raise ValueError('%s: columns missing' % where)
        if isinstance(typ, list) and len(typ) != len(cols):
            raise ValueError('%s: %d types for %d columns' % (where, len(typ), len(cols)))
        if ('rows' in t) == ('values' in t):
            raise ValueError('%s: give rows or values' % where)
        if 'values' in t:
            if len(cols) != 1:
                raise ValueError('%s: values is for a table of one column' % where)
            rows = [[v] for v in t['values']]
        else:
            rows = t['rows']
            for r in rows:
                if not isinstance(r, list) or len(r) != len(cols):
                    raise ValueError('%s: row %r does not have %d columns' % (where, r, len(cols)))
        tables.append(Table(name, t['address'], t['type'], cols, rows, src))
    return tables


def all_tables(files=TABLE_FILES, data_dir=DATA_DIR):
    out = []
    for f in files:
        out += read_table_file(os.path.join(data_dir, f))
    return out


def table_bytes(tables=None):
    """{DS offset: byte} for every table; overlapping tables are an error."""
    out = {}
    for t in all_tables() if tables is None else tables:
        for k, b in enumerate(t.encode()):
            off = t.addr + k
            if off in out:
                raise ValueError('table %s overlaps another table at DS:%04X' % (t.name, off))
            out[off] = b
    return out


def by_name(name):
    for t in all_tables():
        if t.name == name:
            return t
    raise KeyError(name)
