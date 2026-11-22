# Porting rules

Every rule below comes from the code map and was checked against the oracle (see
[audit.md](audit.md)). Breaking any of them makes the Python version drift from the
original, usually many plays later than where the mistake is.

## 0. Game state lives in the original's memory layout

- Globals are read and written in `nflchallenge.memory.Memory` at their DS offsets
  (`mem.sw(0x6733)`, `mem.set_b(...)`), not copied into Python objects, so sizes, signs,
  overlaps and overruns behave as in the original and a function can be checked against
  dumps taken at its entry and exit ([port/3.4-loaders.md](port/3.4-loaders.md)).
- Far pointers are compared by what they point to, never by value.
- Local arrays that are indexed (the blocking and coverage tables of `run_play` /
  `pass_play`) live in a `play.Frame` with the original's stack layout: an index one past
  an array reaches the neighbouring local as in the original, and an index outside every
  declared array, or a read of a byte never written, raises instead of guessing at
  leftover stack ([port/3.6-resolve.md](port/3.6-resolve.md)).
- Built-in tables and constants (the original's initialised data) are read from memory
  at their original addresses; their values are defined in `nflchallenge/data`
  (`dgroup.txt`, and named tables such as `play_tables.toml`), not repeated in the code.
  Numbers that are immediates in the original's instructions (most thresholds of the
  play code) stay in the code.
- File reading goes through `nflchallenge.crt`, which copies the game's C runtime
  (its scanf counts literals, stores on failed conversions, ...), not Python's.

## 1. Integers are 16 bits

- Every C `int` in the game is 16-bit and wraps. Do arithmetic on Python ints and wrap to
  signed 16 bits where the original would (after `+ - *`, shifts, increments).
- `a * b` keeps the low 16 bits unless the code uses the high word (`HI(...)` in the
  pseudo-C), in which case it is a 32-bit product.
- Division and `%` truncate toward zero (C), **not** Python's floor `//` and `%`:
  `-7 / 2 == -3` and `-7 % 2 == -1`.
- `>>` on a signed value is arithmetic (`sar`); `>>u` in the pseudo-C is a logical shift on
  the unsigned 16-bit value.
- Comparisons marked `<u`, `<=u`, `>u`, `>=u` are unsigned 16-bit comparisons.
- `a +c+ b` / `a -b- b` are the high words of 32-bit additions / subtractions.

## 2. Bytes are signed unless masked

A byte read as a value is sign-extended (`cbw`) - `B[p]` in the pseudo-C. `B[p] & 0xff` is
an unsigned read. Player ratings never exceed 127, but other bytes do (an empty depth slot
is `0xFF` and reads as `-1`).

## 3. Floating point is the runtime's own

- Every float variable is a 32-bit float; expressions are evaluated in double and rounded
  to float on every store.
- The runtime's multiply, divide and add truncate instead of rounding (results are
  sometimes one or two ulps smaller than IEEE); the float store rounds half away from zero
  and has an overflow bug near powers of two.
- The port never uses Python floats for game values: every float or double is kept as
  its bit pattern and goes through `nflchallenge.softfloat`, a word-for-word copy of the
  runtime's routines, tested against the original code itself
  ([port/3.2-softfloat.md](port/3.2-softfloat.md); background in
  [engine/soft-float.md](engine/soft-float.md)).
- Double-to-int keeps only the low 16 bits (`d2i(40000.0) == -25536`), and a float
  stored from a value that rounds up to a power of two becomes about 6.8e38.
- Operand order: in the pseudo-C `(a / b)` means `a` is the top of the FP stack:
  `div(a, b)`; `(a - b)` is `sub(b, a)` (the routine computes d - t).

## 4. Random numbers

- One generator (`rand`, 1553:0124): 32-bit state, 50 shifts of a 24-bit LFSR per call.
  `rand10000() = (int)(10000 * r) + 1`, `random_n(n) = (int)(n * r)`.
- Every call site is listed in `analysis/listings/rng_sites.txt` (157 sites). The port
  must make every draw the original makes, in the same order, **including draws whose
  value is never used** (crowd noise draws 2 numbers before every play even with sound
  off; the coaches roll at `0FAC:136B` on every snap that reaches it).
- Two places in the pass code look like draws but are not: the original source wrote
  `rand10000` without parentheses, so the value is the function's offset, always **8**
  (`046C:4F71` dump-off: always complete; `046C:59E3` receiver search: always moves on).
  No random number is drawn there.
- `curve(8)` (field goal) is a table lookup and draws nothing.
- Game 2 in a session continues the same random stream; there is no reseed.

## 5. Time

- The clock is a counter in hundredths of a second, starting at 12:00:00.00 and reset at
  seeding; every read advances it by one ([engine/time-model.md](engine/time-model.md)).
- Reproduce every loop that reads it with the same number of reads per pass: `delay()`,
  the selection loop (play clock and game clock ticks), the between-quarters screen. The
  clock and the waits are `nflchallenge.clock` ([port/3.3-clock.md](port/3.3-clock.md)).
- The game is mostly robust to small timing slips, but not always (a double-speed clock
  changes one of ten reference games), so exactness here is required.
- Game seconds tick when the seconds value of the clock changes. The game clock's
  last-seen second (DS:6713) is never re-synced, so its first read after a play can tick
  at once; the play clock's (DS:6711) is re-synced when the play clock is reset to 30
  (0AAB:085A).

## 6. Graphics off still runs some display code

With Color 0:

- the field set-up draws 37 numbers at program start;
- the touchdown animation always makes 67 draws (1 `rand`, then 33 x `random_n(2)`,
  `random_n(16)`), the fumble / interception / safety banner 1 draw;
- these and the scoring display call `delay()`, which moves the clock.

The port reproduces the draws and the delay calls, without drawing.

## 7. Lineups, special teams, injuries

Follow [engine/lineups-injuries.md](engine/lineups-injuries.md) exactly, including the
quirk that special-teams eligibility looks only at the highest-numbered depth slot a
player holds.

## 8. Strings and files

- `strncpy` in this runtime copies the whole source string whatever the count; only the
  zero padding is limited (`loaders._strncpy`).
- Text is cp437. Team files must contain the byte `0x9B` (cent sign) in the `5c` / `10c`
  labels; a file saved as UTF-8 breaks the depth chart.
- `STATS.LOG` uses CRLF line ends and the runtime's `printf` formatting (`%1.1f` etc.);
  the port's formatter must match it byte for byte.

## 9. Return values

Some functions return whatever is left in AX on some paths; when a caller uses the
result, the pseudo-C shows the value on every path (`ax = ...; goto ...`). Port those
values, not a "cleaner" return.
