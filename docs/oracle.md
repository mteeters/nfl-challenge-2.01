# The oracle

The oracle is the original game running in a DOS emulator in a fully reproducible way.
Everything the Python port produces is compared with it.

## Why the original needs patching

Out of the box `NFL.EXE` cannot be replayed:

1. it seeds its random-number generator from the BIOS tick counter, and
2. the game clock, the 30-second play clock and every delay read the real time of day, so
   how much game time passes between snaps depends on the speed of the machine.

`NFL_DET.EXE` fixes both with three small in-place patches (8086 assembly in
`oracle/seedpatch/`):

| Patch | Replaces | New behaviour |
|---|---|---|
| `seed.asm` | 1553:00A3 seed routine | reads the seed (decimal 0..4294967295) from `SEED.NFL`; without the file, the original BIOS-tick seed |
| `init.asm` | 1553:000B generator init | same constants, written directly; also resets the virtual clock to 12:00:00.00 at every seeding |
| `clock.asm` | 0AAB:0D38, the game's only clock reader (DOS 21h/2Ch) | a counter that advances 1/100 s per read |

`oracle/seedpatch/make_patch.py` checks that the input is the original `NFL.EXE` 2.01
(md5 `f5f17462baf4cfe1f5d5bf15be14ae7a`), patches it and redirects the relocation entries
that pointed into replaced code. The result has md5
`3f73721fe7c9c9a7074d9ede3fb8c90d`. The `.bin` files are committed; to rebuild them:
`nasm -f bin seed.asm -o seed.bin` (likewise `init`, `clock`).

`NFL_DET.EXE` also runs in DOSBox or on real DOS: same seed + same settings = same game
on any machine speed. (A key press during the game cuts a wait short and changes it.)

## The emulator

[emu2](https://github.com/dmsc/emu2) at commit `oracle/emu2/BASE_COMMIT`, with
`emu2-nfl-deterministic.patch`. In deterministic mode (`EMU2_DET=1`) time is counted in
executed instructions, keys come from a script, and the emulator can log what the game
does. The options `runner.py` uses:

| Option | Meaning |
|---|---|
| `EMU2_DET=1`, `EMU2_INS_PER_MS` | deterministic time (instructions per emulated ms) |
| `EMU2_KEYS=<file>` | key script (team selection, coach types, start) |
| `EMU2_KEYS_END=<key>`, `EMU2_KEYS_END_MAX` | key to press at every later key wait ("Another Game?") |
| `EMU2_CLOCK_AT=+0AAB:0D38` | NFL_DET's clock routine (tells the key-wait detector that time was read) |
| `EMU2_TRACE=<file>`, `EMU2_TRACE_AT=+1553:0124`, `EMU2_TRACE_MEM=+23D6:B2D0` | RNG trace: one line per call of `rand`, with caller and generator state |
| `EMU2_MSG_AT`, `EMU2_MSGLOG` | log the text the game prints (play window and screen) - the play-by-play source |
| `EMU2_SCREENLOG` | text screens at key waits and at the end |
| `EMU2_STOP_FILE=STATS.LOG`, `EMU2_STOP_AFTER=<n>` | stop after the game has written its stats log n times |
| `EMU2_DUMP=<prefix>` | dump the 64 KB data segment each time the stop file closes |

`+seg:off` addresses are EXE-relative (segment 0 = start of the load image), the same
numbering used everywhere in this repository.

Both builds can also log every far call into one segment, with the stack at entry and
exit: `EMU2_CALLLOG=<file>`, `EMU2_CALLLOG_SEG=+seg:0`, `EMU2_CALLLOG_MAX=<n>` (default
2,000,000 calls).

The debug build (`sh oracle/setup.sh --debug`, adds `emu2-audit-debug.patch`) has more
options, used in the audit and for function-level tests:

| Option | Meaning |
|---|---|
| `EMU2_FARCALLS=<file>` | count every far call (callee, caller) - a dynamic call graph |
| `EMU2_DUMP_AT=+s:o[,...]`, `EMU2_DUMP_PREFIX`, `EMU2_DUMP_AT_MAX` | dump the data segment each time execution reaches an address |
| `EMU2_IVTLOG=1` | log interrupt-vector changes and writes to low memory |
| `EMU2_CALLLOG_PTR=1` | in the call log of segment 13F3, add the four bytes a float load (0648) reads and a float store (068E) writes |
| `EMU2_DUMP_FULL=1` | `EMU2_DUMP_AT` dumps all memory from the load image to 1 MB (file offset 8 + EXE-relative linear address), after an 8-byte header: load segment, SS, SP, DS; far pointers can be followed in it |
| `EMU2_DUMP_AT_EXIT=k` | end the program after the dump at the k-th `EMU2_DUMP_AT` address (counting from 0) |
| `EMU2_MEMTRACE=<file>`, `EMU2_MEMTRACE_AT=+s:o[,...]` | append a record to the file each time execution reaches one of the addresses (up to 32): `M`, the address number, CS IP AX BX CX DX SI DI BP SP SS DS ES (segments EXE-relative) and the load segment (14 words), then the stack and DS ranges below; with `EMU2_MSGLOG`, also the line `M|<record number>` in the message log |
| `EMU2_MEMTRACE_STACK=n`, `EMU2_MEMTRACE_DS=a-b[,...]`, `EMU2_MEMTRACE_MAX=n` | bytes from SS:SP in each record (default 64); data-segment ranges (inclusive, hex); stop after n records |

`EMU2_DUMP_AT` takes up to 32 addresses. An address in the overlay area (196D, 1B69, ...)
fires in whichever overlay is loaded there, so pick the first dump of an address when the
overlay you mean runs first.

## Checking the clock: `oracle/clock/`

`check_trace.py` replays two traces of the clock routine (`EMU2_TRACE_AT=+0AAB:0D38` with
`EMU2_TRACE_MEM` at the counter `+0AAB:0D82` and at DS:4118 `+23D6:4118`) through
`nflchallenge.clock`, read by read. See [port/3.3-clock.md](port/3.3-clock.md).

## Dumps around the data-file loaders: `oracle/loaders/`

`make_dumps.py` runs jobs in the debug emulator and stops after the loaders, with a
full-memory dump at the entry and exit of each loader; `check_dumps.py` compares the
Python loaders with them, `spec.py` says what each loader writes. Two job lists:
`jobs/loaders.txt` (every team once as home and once as visitor) and
`jobs/loader_variants.txt`, whose fifth column names an edited or damaged copy of the game
files (`variants.py`); there the original may stop early with an error message, which
`runner.py` keeps as `<name>.out` when `NFL_SAVE_ERR` is set. See
[port/3.4-loaders.md](port/3.4-loaders.md).

## Function calls in whole games: `oracle/curves/`

`check_trace.py` plays games with a memory trace at the entry and return of chosen
functions and runs the Python versions on the memory recorded at each entry (step 3.5:
curve, curve_interp, get_player_ratings, yards_to_goal, yards_to_gain, team_dir). See
[port/3.5-curves.md](port/3.5-curves.md).

## Play resolution: `oracle/resolve/`

`check_trace.py` traces `resolve_play` (046C:0008 / 04F3) with the whole data segment in
each record and checks that the Python `resolve_play`, run on the data segment at entry,
leaves it byte for byte as the original does (step 3.6); `--record` and `make_calls.py`
write `tests/data/resolve_calls.txt`. See [port/3.6-resolve.md](port/3.6-resolve.md).

## The snap and its report: `oracle/report/`

`check_trace.py` traces `run_play` at its start (010E:0000), the call of `stats_update`
(010E:03CD) and the call of `after_play` (010E:03D2), with the whole data segment in each
record and a marker line `M|<record>` in the message log at each record (debug build),
and checks per snap that the Python `run_play` leaves the data segment, the generator
state and the text as the original does, and that `stats_update` does the same for its
part (step 3.7). Far pointers to the heap are followed into a full memory dump
(`EMU2_DUMP_FULL`). `--record` and `make_snaps.py` write
`tests/data/report_snaps.txt.gz`. See [port/3.7-report.md](port/3.7-report.md).

## After the snap: `oracle/after/`

`check_trace.py` traces the call of `after_play` in `run_play` (010E:03D2) and the
instruction after it (010E:03D7), whole data segment and message log markers as above,
and checks per snap that the Python `after_play` (injuries, substitutions, returns)
leaves the data segment, the generator state and the text as the original does (step
3.8). It shares the trace, recording and comparison code of `report/check_trace.py`;
`--record` and `report/make_snaps.py` write `tests/data/after_snaps.txt.gz`. See
[port/3.8-after.md](port/3.8-after.md).

## Play selection: `oracle/coach/`

`check_trace.py` traces the two calls of `select_plays` in `play_quarter` (0031:0835,
0031:08B0) and the instructions after them, and checks per call that the Python
`select_plays` (the computer coaches, the play and game clocks, timeouts) leaves the
data segment, the generator state and the text as the original does (step 3.9); the
clock is in the data segment, so every clock read counts. `--record` and
`report/make_snaps.py` write `tests/data/coach_snaps.txt.gz`. The overlay manager's
loads (191F:01C2) are traced too, so each call knows which overlay is in memory (the
Advanced coach's check depends on it, step 3.13). See
[port/3.9-coaches.md](port/3.9-coaches.md) and [port/3.13-advanced.md](port/3.13-advanced.md).

## Game flow: `oracle/game/`

`check_trace.py` traces the entry of `play_game` (0031:000F), every call of
`play_quarter` (0031:07FD), the instructions after those calls (0031:0082, 00A2, 00C2,
00E2, 015C) and the call of the STATS.LOG writer (0031:0458). Each piece between two
records (the start of the game, a quarter, a break) runs in Python from the recorded data
segment and must leave the data segment, the generator state and the text as the original
does (step 3.10); `--whole` also runs each game in one piece from `play_game`'s entry,
compared at every record. At the first `play_game` entry of a run the virtual clock is the
one the start-up seeding set back to 12:00:00.00, not the time of day stored in the data
segment (no read since the reset); later games go on from the stored time. `--record` and `report/make_snaps.py` write `tests/data/game_snaps.txt.gz`. See
[port/3.10-gameflow.md](port/3.10-gameflow.md).

## STATS.LOG: `oracle/statslog/`

`check_trace.py` traces the call of the STATS.LOG writer in `play_game` (0031:0466) and
the instruction after it, and the stack in each kicking section (2091:3311). Each call
runs in Python and must leave the data segment and the text as the original does; the
files Python writes over a session must equal the STATS.LOG the original left, byte for
byte; and the stack slot that issue #3's broken `fprintf` takes as its format must be
the one `statslog.Slot` predicts. The emulator ends a run when its last game closes
STATS.LOG, so the last call has no return record; whether the original stopped with
`WRITE` comes from the game's stderr (`NFL_SAVE_ERR`). `jobs/shutouts.txt` lists the 17
shutouts of the parity set. Known oracle artifact (issue #36): the emulator's interrupt
vector table (vector i = 0000:i) is not DOS's, and in P0523 and P0592 issue #3's format
pointer reads a zero byte there, so the emulator finishes STATS.LOG where DOS (DOSBox-X)
stops; the checker reports these as "oracle artifact" and checks the port's file against
the emulator's cut at a 2 KB boundary. `--record` writes `tests/data/statslog_snaps.txt.gz`'s
records. `game/check_trace.py --whole` also compares the play-by-play
(`nflchallenge.pbp`) and the event label of each printed line. See
[port/3.11-outputs.md](port/3.11-outputs.md).

## Whole sessions: `oracle/session/`

`check.py` plays each job of a jobs file as a whole session in Python from nothing
(`nflchallenge.startup`: NFL.EXE `/l`, Color 0, computer coaches, the home team defending
to the right, `--games` games) and compares it with a folder of oracle runs: the draws
of `<name>.rng` one by one, each by its site and its state, `<name>.pbp` line for line and `<name>/STATS.LOG` byte for byte. It needs no
emulator, only the runs' files, so it also checks the full parity runs. For P0523 and
P0592 (issue #36) the port must stop with `WRITE` and its STATS.LOG must be the
emulator's cut at a 2 KB boundary. See [port/3.12-wholegame.md](port/3.12-wholegame.md).

A draw's *site* is where the original drew: the trace's caller column for a draw
through rand10000 (0A77:001E) or random_n (130A:0285), else its own column. Each line of
the port that draws names its site in a `# RNG SEG:OFF` comment
(`src/nflchallenge/rngsites.py`; `# RNG A/B` for a line that stands for several sites,
`# RNG caller` for a helper whose callers carry the sites). The first draw whose site
or state differs is reported with both sites and the play-by-play line before it: that
is the play where the games parted. The states alone say little, since every draw
advances the same sequence and one game's states are always the start of the other's.

`tools/annotate_rng_sites.py` checks the comments, or writes them with `--write`, from
the reference sets R, sweepA, advR and advA: there the port's draw i is the oracle's
draw i, so the port's line gets that draw's site. It also lists drawing lines that no
reference game reaches.

## Running the game's own C runtime: `oracle/crt/`

`CRTH.EXE` is NFL.EXE with `main` replaced by a harness (`crth.asm`; `build.py` makes it
from your NFL.EXE in `setup.sh`): the game's runtime starts as usual, then the harness runs
its sscanf / fopen / getc / ungetc / fgets / fscanf / fclose and sprintf (with the
argument bytes as the caller pushes them: words, longs, doubles) on records from `IN.BIN`
and writes the results to `OUT.BIN`. It must be named NFL.EXE when run (the overlay manager
reopens that file). `crt_harness.py` runs cases through it and through
`nflchallenge.crt`, `crt_cases.py` generates them, `make_crt_cases.py` records
`tests/data/crt_cases.txt` (and, with `--printf`, `tests/data/printf_cases.txt`).

## Running the game's own floating-point code: `oracle/softfloat/`

`SFH.COM` is a small DOS program that runs a copy of the runtime segment 13F3 (the
software floating point) on test records, calling each routine the way the game does.
`setup.sh` builds it from your `NFL.EXE` (`oracle/softfloat/build.py`); only the
harness shell, assembled from `sfh.asm`, is in the repository. `harness.py` runs records
through it in emu2, `make_cases.py` regenerates `tests/data/softfloat_cases.txt`, and
`check_calls.py` checks every soft-float call in a call log of a whole game. See
[port/3.2-softfloat.md](port/3.2-softfloat.md).

## Running games: `oracle/runner.py`

```sh
python3 runner.py JOBS [--out DIR] [--games N] [--jobs J] [--color C] [--args '/A']
```

`--args` adds command-line switches after `/l` (`/A`: both computer coaches Advanced);
the checkers, which start runs themselves, take them from `$NFL_ARGS`.

`JOBS` lists one run per line: `name seed home visitor` (team short names from
`league.nfl`, e.g. `R01 12345 Bills Dolphins`; `#` starts a comment). Each run gets a fresh
copy of the game folder, the seed file and a key script that picks the teams, sets both
coaches to Computer and starts the game with `/l` (statistics logging). `--color C`
writes `CONFIG.NFL` with that Color value (0 = no graphics, the port's target); otherwise
the game folder's `CONFIG.NFL` is used.

Output per run in `DIR`:

| File | Content |
|---|---|
| `NAME.rng` | RNG trace: one line per `rand` call (return address, caller, state) |
| `NAME/STATS.LOG` | the game's own statistics log |
| `NAME.pbp` | play-by-play: play names, results and events (built by `pbp.py`) |
| `NAME.msglog` | raw text-output log (`pbp.py` input) |
| `NAME.screens` | text screens at key waits and at the end |

Defaults: the game folder is `game/` at the repo root (`NFL_GAME`), the emulator and
`NFL_DET.EXE` are taken from `oracle/build/` (`EMU2`, `NFL_DET_EXE`). The runner refuses an
executable that is not `NFL_DET.EXE` (md5 `3f73721fe7c9c9a7074d9ede3fb8c90d`): the original
would ignore `SEED.NFL`. (`NFL_EXE` is the analysis tools' variable for the original.)

## Comparing: `oracle/cmp.py`

```sh
python3 cmp.py DIR_A DIR_B          # every run found in either folder
python3 cmp.py A/R01.rng B/R01.rng  # one run
```

Compares the RNG trace (first differing call), `STATS.LOG` (byte for byte, first
differing line) and the play-by-play (first differing line). Exit status 0 only if
everything matches.

## Reference sets (`reference/`)

| Set | Jobs | Games | CONFIG.NFL |
|---|---|---|---|
| `color0/R` | `oracle/jobs/reference.txt` (R01-R10) | 1 each | Color 0 - **the port's target** |
| `color0/sweepA` | `oracle/jobs/sweepA.txt` (A01-A40, every team) | 2 each | Color 0 |
| `color0/advR` | R01-R10, `/A` (both coaches Advanced) | 1 each | Color 0 |
| `color0/advA` | A01-A40, `/A` | 2 each | Color 0 |
| `color1/R` | R01-R10 | 1 each | shipped (Color 1, Delay 100) |
| `color1/sweepA` | A01-A40 | 2 each | shipped |

Every set was produced twice with identical results; `color1/R` was also reproduced on a
Mac. To regenerate, e.g.:

```sh
python3 runner.py jobs/sweepA.txt --out ../runs/sweepA_c0 --games 2 --color 0 --jobs 8
python3 cmp.py ../reference/color0/sweepA ../runs/sweepA_c0
```

## The parity set (`oracle/jobs/parity*.txt`, `reference/parity/`)

The final proof that the Python version matches is a large number of whole games:

| Jobs | Runs | Games | Contents |
|---|---|---|---|
| `jobs/parity.txt` | 900 | 900 | every ordered home/visitor pairing (756), 17 edge-case seeds (0, 1, 2^32-1, values that wrap, 10^10, ...), random pairings |
| `jobs/parity_multi.txt` | 25 | 100 | four-game sessions: games 2-4 continue the random stream of game 1 |

All with Color 0. Keeping the full output (about 600 MB) in the repository is not
practical, and exact parity only needs to know whether two outputs are identical, so
`oracle/parity.py` reduces each run to SHA-256 digests of its random-number trace,
`STATS.LOG` and play-by-play, plus the number of draws and the final score:

```sh
python3 parity.py manifest RUN_DIR jobs/parity.txt > MANIFEST   # from oracle output
python3 parity.py check ../reference/parity/parity.txt RUN_DIR   # compare a run with it
```

The manifests `reference/parity/parity.txt` and `parity_multi.txt` come from two complete
oracle passes with identical results. When a run does not match, replay that job with
`runner.py` (a one-line jobs file) and compare the full files with `cmp.py`.

Eight of the 900 one-game runs stop with the C runtime's `WRITE` error while `STATS.LOG`
is written (exit code 142, `runner.py` reports FAIL, the file is cut off at 2 or 4 KB);
the manifest marks them `[STATS.LOG incomplete]`. DOSBox-X shows the same error for P0008
(Packers 0, Redskins 23), so this is a bug in the original, not in the emulator, and the
port must reproduce it. The cause is open:
[issue #3](https://github.com/mteeters/nfl-challenge-py/issues/3).

## Known differences between emu2 and DOS

- File names: DOS cuts a name to 8.3 (`BillsBillsBill.nfl` opens `BILLSBIL.NFL`); emu2
  looks for the long name on the host. Only a team short name longer than 8 characters in
  league.nfl reaches this; the port follows DOS.

## What does and does not change a game

Tested with the oracle:

| Change | Effect |
|---|---|
| seed | different game |
| teams (home / visitor order matters) | different game |
| `CONFIG.NFL` Color 0 vs other | different game (animations draw random numbers and call delays) |
| `CONFIG.NFL` Delay 100, 299, 300, 900 (Color 1, R01) | same game |
| emulated CPU speed (300-3,000 instructions per ms) | same game |
| number of games in the session | game 2 continues game 1's random stream |
| a key press during play | different game (cuts a wait short) |
| virtual clock twice as fast | 9 of 10 reference games identical, R10 differs from the 4th quarter |

The last row is why the port reproduces every clock read exactly
([engine/time-model.md](engine/time-model.md)).
