# Project plan

## Goal

Re-implement the simulation engine of XOR NFL Challenge 2.01 (`NFL.EXE`) in Python so that
running the same seed through either version produces **exactly the same output**.

## Success criteria

For a given seed, home team, visiting team and settings, the Python version must produce,
compared with the original running in the oracle ([oracle.md](oracle.md)):

1. **the same random-number trace** - every draw, in the same order, with the same
   generator state (`<run>.rng`);
2. **the same `STATS.LOG`**, byte for byte (the game's own statistics log, written with
   the `/l` option);
3. **the same play-by-play** (`<run>.pbp`: play names, play results and game events).

"Exact" is meant literally: one differing draw or one differing byte is a failure.
`oracle/cmp.py` checks all three.

## Scope decisions

| Decision | Choice | Why |
|---|---|---|
| What to port | the simulation engine only, computer vs computer | human coaching is not needed |
| Graphics | none; target configuration `CONFIG.NFL` Color 0 | the game has a no-graphics mode; with graphics on the animations' control flow would also have to be ported (see [engine/time-model.md](engine/time-model.md)) |
| Seeding | `SEED.NFL` read by a patched `NFL_DET.EXE` | the original seeds from the BIOS clock |
| Clock | virtual clock built into `NFL_DET.EXE` (+1/100 s per read) | the original reads real time; this makes a game independent of machine speed |
| XNOR's 3.04 binary | not used (comparison only) | it has other changes |
| Original game files | not in the repository | copyright; each user supplies `NFL.EXE` 2.01 |
| Code map format | plain text / pseudo-C, no Ghidra | |
| Python | 3.11+ (for `tomllib`), standard library only for the engine; pytest for tests | easy to run anywhere |

## Phases

### Phase 1 - deterministic oracle (done)

A version of the original that can be run reproducibly and observed:

- `NFL_DET.EXE`: reads the seed from `SEED.NFL`; the game's only clock reader returns a
  counter that advances 1/100 s per read.
- emu2 (DOS emulator) with a deterministic mode: instruction-counted time, scripted keys,
  RNG trace, text-output log, stop after N games.
- `runner.py` / `cmp.py` / `pbp.py`; reference games R01-R10.

### Phase 2 - code map (done)

Four batches: module map and RNG sites (1), pseudo-C for every function, data structures,
soft-float semantics (2), play execution, special teams, penalties, coaches, lineups, the
time model (3), and an audit of all of it (4). See [worklog.md](worklog.md).

### Phase 3 - the Python port (in progress)

Progress per step: [port/README.md](port/README.md).

Built bottom-up. Every step is tested against the oracle before the next one starts; no
step is "done" while any reference case differs.

| Step | Module(s) | Tested against |
|---|---|---|
| 3.1 | `rng` - the generator, seeding from `SEED.NFL`, `rand10000`, `random_n` | the state values in every `.rng` trace |
| 3.2 | `softfloat` - the runtime's float arithmetic, float stores, conversions | the original routines themselves (harness in `oracle/softfloat`), every soft-float call of the reference games, `tests/data/fp_vectors.txt` |
| 3.3 | `clock` - the counter clock, `timer_start` / `timer_wait`, `delay()` | clock-read counts from the oracle |
| 3.4 | `memory` (game memory model), `crt` (the runtime's file reading), loaders - `CONFIG.NFL`, `league.nfl`, menu screens, team files, `PLYB.NFL`, `PLS.NFL`, `CURVES.NFL`, `PBP.NFL` | memory dumps before / after each loader |
| 3.5 | `curve` and player-rating helpers | trace values at the curve sites |
| 3.6 | play resolution (046C): run, pass, penalties, fumbles, injuries; kicks (ov7 1C22); the lineup set-up it calls (115C:0072, brought forward from 3.8) | per-play memory snapshots before / after `resolve_play` |
| 3.7 | play reporting (010E), ball spot, downs, scoring, penalties enforcement (ov7), the animations that draw random numbers (ov8), the per-play statistics (010E:19DA) | per-play snapshots, play-by-play text |
| 3.8 | after the play (010E:32C3): injuries, substitutions through the roster screen, returns (120E, ov0 1A6D, with the 115C helpers; the lineup set-up itself was done in 3.6) | per-snap snapshots at the call and return of `after_play`, text |
| 3.9 | computer coaches and play selection (0CB9, 0FAC, select loop, play clock), with the computer timeouts (ov7 1DCA) and the computer's injury substitution (ov0 1A6D:53C9) | snapshots at the call and return of `select_plays`, text |
| 3.10 | game flow (0031): quarters, overtime, coin toss, between quarters, the statistics screen (ov7 1E02), with the runtime's printf it needs | snapshots at `play_game`'s entry, each `play_quarter` call and return, and the STATS.LOG call: each piece and whole games in one run; printf against the runtime itself |
| 3.11 | outputs: `STATS.LOG` writer (ov9), play-by-play text | snapshots at the writer's call and return, `STATS.LOG` byte for byte (the reference sets and the parity shutouts of issue #3), the play-by-play against `oracle/pbp.py` on the same text |
| 3.12 | whole games | `reference/color0/R` and `reference/color0/sweepA`: trace, stats and play-by-play identical (done: the trace's random-number sequence, also over the parity runs; comparing its draw sites is a follow-up) |
| 3.13 | the Advanced computer coach (coach level "Advance", DS:44A0 / 44A2: the overrides of `coach_offense` / `coach_defense` that only it enables, and its second look at the drawn play, ov7 196D:0000 / 081D); see [port/3.9-coaches.md](port/3.9-coaches.md), issue #25 | new reference games with both teams Advanced (the `/A` switch, or set per team), and Advanced against Normal: the same per-snap checks as 3.7-3.9 and whole games as 3.12 (done with both Advanced, `reference/color0/advR` and `advA`; one team alone needs the in-game coach setup screen's keys, not covered) |

The oracle can stop and dump memory at any code address (debug build, `EMU2_DUMP_AT`), so
each function can be checked in isolation: load the state from a dump taken at its entry,
run the Python function, compare with a dump taken at its exit. The port keeps game memory
in the original's layout for this reason (`nflchallenge.memory`, step 3.4).

### Phase 4 - after the port

Once every comparison of phase 3 is exact (3.1-3.13), the port goes on as its own program.
Decided so far:

- **The original's bugs** found on the way (each step's "Found on the way"; those to
  fix are also GitHub issues with the bug label, e.g. #48, the Advanced play check) are
  corrected then, not before: until the match is complete the port reproduces them.
- **The Advanced computer coach becomes the default** coach level (the original's default
  is Normal); Normal stays available.
- **The built-in tables become user-definable** from the table files the port already
  reads ([port/standalone-data.md](port/standalone-data.md)).
- **The kickoff spot becomes a setting** (with the free-kick spot). In the original they
  are constants in the code, not table values: every kickoff is placed by 0B97:029D at
  50 - 15 x the kicking team's direction, the kicking team's own 35 (the port's
  `specials.kickoff_spot`; used for the opening kickoff, the second half and overtime,
  after field goals and extra points, and for onside and squib kicks), and the free kick
  after a safety from the kicking team's 20 (1A09:0646, `specials.h_free_kick`). Before
  making them settings, check that no kick logic assumes the 35 (touchbacks, a kickoff
  out of bounds, the onside kick's distance).
- **Team files read more forgivingly.** A speed written without its tenths ("5" for
  "5.0") stops the original's player-line scanf at the missing ".": the player keeps
  the previous player's tenths and ratings and gets no name (step 3.4,
  [port/3.4-loaders.md](port/3.4-loaders.md); variants `team_speed_whole`,
  `team_speeds_whole`). Read "5" as 5.0 then, and look at the other damaged-line cases
  of the same kind (a height without its ' and ").

## Rules for the port

[porting-rules.md](porting-rules.md) lists what the Python code must do to stay exact
(16-bit integer arithmetic, signed bytes, the software floating point, every clock read,
the original's bugs).
