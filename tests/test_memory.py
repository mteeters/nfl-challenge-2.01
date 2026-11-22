"""The game's initial data ships with the package (nflchallenge/data/dgroup.txt) and is
byte for byte what NFL.EXE 2.01 holds."""
import hashlib
import re

import pytest

from nflchallenge import memory
from nflchallenge.memory import DGROUP_INIT_LEN, Memory


def test_data_file_reads_back():
    init = memory.read_dgroup_file()
    assert len(init) == DGROUP_INIT_LEN
    header = open(memory.DATA_FILE, encoding='ascii').read(400)
    want = re.search(r'SHA-256 ([0-9a-f]{64})', header).group(1)
    assert hashlib.sha256(init).hexdigest() == want


def test_initial_memory():
    m = Memory.initial()
    assert len(m.ds) == 0x10000
    assert m.ds[DGROUP_INIT_LEN:] == bytes(0x10000 - DGROUP_INIT_LEN)
    # a far pointer into the data segment: pos_names[0] -> "OL"
    assert m.far_cstr(m.ul(0x4300)) == b'OL'


@pytest.mark.needs_game
def test_data_file_matches_exe(game):
    assert Memory.initial().ds == Memory.from_exe(str(game / 'NFL.EXE')).ds


def test_moved_tables_fill_the_marked_bytes():
    """Every byte dgroup.txt marks "--" comes from exactly one named table."""
    from nflchallenge import tables
    marked = sum(line.split('|', 1)[0].split()[1:].count('--')
                 for line in open(memory.DATA_FILE, encoding='ascii')
                 if line.strip() and not line.startswith('#'))
    assert marked == len(tables.table_bytes()) > 0


def test_table_values():
    from nflchallenge import tables
    t = tables.by_name('pen_scrimmage')
    assert (t.addr, t.rows[0], t.rows[-1]) == (0x3D2C, [9780, 0], [10001, 44])
    m = Memory.initial()
    assert m.sw(0x3D2C) == 9780 and m.sw(0x3D2C + 30) == 44
    # a double written with all its digits reads back to the original's bits
    c = tables.by_name('play_constants')
    assert c.rows[7] == [0.009999999999999998] and m.ul(0x3EE6) == 0x47AE147A
    # a table with a type per column; a farptr is the data segment offset of a string
    p = tables.by_name('penalties')
    assert (p.addr, p.size(), len(p.rows), p.rows[0]) == (0x4703, 12, 43, [11, -10, 0, 0, 0x1AFF])
    assert m.ul(0x4703 + 8) == memory.DSEG << 16 | 0x1AFF and m.far_cstr(m.ul(0x4703 + 8)) == b'Holding'
    # byte tables: signed (-1 = none) and unsigned
    o = tables.by_name('offense_lists')
    assert (o.size(), o.rows[2][:2]) == (10, [1, -1]) and m.ub(0x421F + 21) == 0xFF


def test_tables_and_marks_must_agree(tmp_path):
    """A table without "--" bytes for it, or "--" bytes without a table, is an error."""
    from nflchallenge import tables
    with pytest.raises(ValueError, match='marked'):
        memory.read_dgroup_file(tables=[])
    t = tables.by_name('pen_kickoff')
    with pytest.raises(ValueError, match='marked'):
        memory.read_dgroup_file(tables=[x for x in tables.all_tables() if x.name != t.name])
    bad = tmp_path / 'bad.toml'
    for text, msg in (('[x]\naddress = 0\ntype = "int16"\ncolumns = ["a"]\nrows = [[1, 2]]\n', 'columns'),
                      ('[x]\naddress = 0\ntype = "double"\ncolumns = ["a"]\nvalues = [1]\n', 'not a float'),
                      ('[x]\naddress = 0\ntype = "int16"\ncolumns = ["a"]\nvalues = [70000]\n', '16-bit'),
                      ('[x]\naddress = 0\ntype = "int32"\ncolumns = ["a"]\nvalues = [1]\n', 'type'),
                      ('[x]\naddress = 0\ntype = "farptr"\ncolumns = ["a"]\nvalues = [-1]\n', 'offset'),
                      ('[x]\naddress = 0\ntype = ["int16"]\ncolumns = ["a", "b"]\nrows = [[1, 2]]\n',
                       '1 types for 2 columns'),
                      ('[x]\naddress = 0\ntype = ["int16", "word"]\ncolumns = ["a", "b"]\nrows = [[1, 2]]\n',
                       'type'),
                      ('[x]\naddress = 0\ntype = "int8"\ncolumns = ["a"]\nvalues = [128]\n', 'int8'),
                      ('[x]\naddress = 0\ntype = "uint8"\ncolumns = ["a"]\nvalues = [-1]\n', 'uint8')):
        bad.write_text(text)
        with pytest.raises(ValueError, match=msg):
            tables.table_bytes(tables.read_table_file(str(bad)))
