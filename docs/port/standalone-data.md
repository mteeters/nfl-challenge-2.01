# The game's built-in data, in the port

The original keeps its tables, texts and default values in the executable: the
initialised part of the data segment, 20,816 bytes (DS:0000-514F) - penalty tables,
random-draw thresholds, field-zone tables, depth-chart and position labels, play-by-play
and screen texts, file names. The port must not need `NFL.EXE`, and these tables are to
become user-definable later, so they live in the repository as data of the port's own.

## Now: one data file

`src/nflchallenge/data/dgroup.txt` holds all 20,816 bytes as a hex listing, 16 bytes per
row with the DS offset and the bytes as text, and a note before each row that holds a
named global (from `analysis/listings/names.txt`). It was extracted once with
`analysis/tools/extract_dgroup.py`; the executable itself is not in the repository.
`Memory.initial()` builds the start-up data segment from it (the rest of the segment is
zero). Tests: the file reads back to the SHA-256 in its header, and, when the original game
is present, equals NFL.EXE's data byte for byte (`tests/test_memory.py`).

Far pointers in the data keep the executable's segment number for the data segment, 23D6
(bytes `d6 23`), which `nflchallenge.memory` resolves.

## Then: one named table at a time

Started in step 3.6: the play engine's penalty thresholds, zone tables and floating-point
constants (12 tables, 1,210 bytes) are in `src/nflchallenge/data/play_tables.toml`, written
by `analysis/tools/move_tables.py`; see [3.6-resolve.md](3.6-resolve.md). Table files are
TOML (one `[section]` per table: address, type, column names, one row per entry, comments
with the penalty names or the code that uses each value), read with Python's `tomllib`;
the format is described in `nflchallenge/tables.py`.

Step 3.7 moved the penalty table and the animation tables of overlay 8 (6 tables, 1,118
bytes) into `report_tables.toml`; see [3.7-report.md](3.7-report.md). Tables can now hold
far pointers into the data segment (`farptr`, written as the offset of what they point
to, such as a penalty's name) and give a type per column.

Step 3.8 moved the roster screen's and the injuries' tables (6 tables, 406 bytes: position
names, depth-chart labels and entries, the injury window's lines) into
`roster_tables.toml`; see [3.8-after.md](3.8-after.md).

Step 3.9 moved the computer coaches' tables (5 tables, 224 bytes: the category lists,
the list chosen by style, distance and down, the distance classes) into
`coach_tables.toml`, with one-byte value types (`int8`, `uint8`); see
[3.9-coaches.md](3.9-coaches.md).


When a step ports the code that uses a table, the table moves out of `dgroup.txt` into a
readable definition of its own (for example the penalty table: code, yards, flags, name
per row), which the port writes into memory at start-up at the original address. The bytes
in `dgroup.txt` become `--`, with a note where the table starts naming its file, and a
test checks that the start-up memory built from all the pieces is still identical to the
original's. When every table the engine uses has been moved, what is left in the hex file
is only data the engine never reads.

This keeps two things true at every step: the port starts from exactly the original's
memory, and each table has one place where it is defined - which is where a later version
can let the user change it (with the memory layout as the constraint until the port moves
away from it).
