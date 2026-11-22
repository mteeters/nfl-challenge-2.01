# Work log

What was done, in order, and what each step taught us. Dates are October 2026.

## Starting point

Input: `NFLChallenge.zip` - XOR NFL Challenge 2.01 (`NFL.EXE`, 309,264 bytes, md5
`f5f17462baf4cfe1f5d5bf15be14ae7a`), 28 team files (`*.NFL`, `*.ROS`), `PLYB.NFL`
(playbook), `PLS.NFL` (play lists and computer-coach tables), `CURVES.NFL` (result
distributions), `PBP.NFL` (animation paths), `CONFIG.NFL`, `league.nfl`. XNOR's
`NFL_3.04.EXE` (which has a seed option) was available for comparison but is not used.

Requirement: a Python version that produces exactly the same output for the same seed:
RNG trace, `STATS.LOG` and play-by-play.

## Phase 1 - a deterministic oracle

1. **Executable structure.** `NFL.EXE` is an MZ executable linked with Phoenix PLINK86:
   a 104,144-byte resident root plus 11 code overlays and the data segment, loaded on
   demand by an overlay manager. All addresses are kept EXE-relative.
2. **First emulator attempt (Unicorn).** Abandoned: stale translation-block cache on
   overlay loads and crashes in cache control. Replaced with emu2, a small DOS emulator
   in C that is easy to patch.
3. **The random-number generator** was found at 1553:0124 (32-bit state, 50 shifts of a
   24-bit LFSR per call) with wrappers `rand10000` (0A77:0008) and `random_n` (130A:0272).
   The oracle logs every call (`.rng` trace).
4. **Seeding.** The game seeds from the BIOS tick count. `NFL_SEED.EXE` reads `SEED.NFL`
   instead (patch at 1553:00A3).
5. **Time.** The same seed still gave different games: the game clock, play clock and all
   delays read the time of day. Three options were considered; the user chose a virtual
   clock built into the executable: `NFL_DET.EXE` replaces the game's only clock reader
   (0AAB:0D38) with a counter (+1/100 s per read). The menu phase before the game shifted
   the counter, so `init.asm` resets it at seeding.
6. **Emulator determinism.** emu2 got a deterministic mode: instruction-counted time,
   scripted keys with detection of key waits (`EMU2_CLOCK_AT`), RNG trace, text log,
   stop-after-N-games, screen log.
7. **Tools.** `runner.py` (jobs file -> runs), `cmp.py` (RNG trace + `STATS.LOG`, later
   play-by-play and whole folders), `pbp.py` (play-by-play from the text log).
8. **Validation.** Same game across emulated CPU speeds (10x range) and Delay settings;
   the Color setting changes the game (graphics mode runs animations that draw random
   numbers). The user confirmed the patched game in DOSBox (seed 12345, Bills vs
   Dolphins: game 1 Dolphins 38-14, game 2 Dolphins 33-7) and reproduced the reference
   set R01-R10 on a Mac.
9. **Pitfalls met:** team files re-saved as UTF-8 lose the `0x9B` byte in the `5c` / `10c`
   labels; the runner had to answer "Another Game?" correctly for more than two games;
   the stop-file name had to be matched without the drive prefix; rare kick penalties
   (57 Kick too Short, 58 Kick Out of Bounds) were confirmed to be captured.

## Phase 2 - the code map

### Batch 1 - modules and RNG sites

Module map (root segments, overlays), every call site of the RNG wrappers, first labels.
Mistakes found later: overlay 0 was skipped (taken for a header), the penalty table was
read one record off, some labels were guesses.

### Batch 2 - pseudo-C, data structures, soft float

- A lifter (`analysis/tools/lift.py`) turns every function into pseudo-C: switch tables,
  the FP stack, register values carried into labels, tail calls, RNG tags.
- Data structures: file formats, the 782-byte team record, 15-byte player records,
  52-byte play records, per-play globals, game state, the penalty table (corrected).
- Software floating point: the runtime's mul / div / add truncate instead of rounding,
  float stores round half away from zero and overflow near powers of two, double-to-int
  returns 0 on overflow. Every FP call in R01 was logged as test vectors.
- Overlay 0 added (rosters, lineups, injuries).

### Batch 3 - play execution, special teams, coaches, lineups, time

- `run_play` (010E) and the play-by-play reporting; ov7 special teams, scoring, penalties
  (half-the-distance rule, accept / decline), timeouts.
- Computer coaches: situation variables, clock strategy, category tables, tendency
  counters, the play-clock wait.
- Lineups per formation, the special-teams unit, injuries and returns.
- **Time model:** game time between snaps is counted while plays are selected; the
  computer coaches let the play clock run; one game reads the clock about 383,000 times.
- Lifter fix: values read before a write to the same memory.

### Batch 4 - audit of batches 1-3

Coverage, decompiler, every quoted number, and the main claims at runtime. Results in
[audit.md](audit.md). Highlights:

- Decompiler liveness bug (values across two or more jumps dropped; affected only
  animation code) - fixed.
- The original's `rand10000`-without-parentheses bug: two "random" checks always use 8.
- Two RNG labels wrong, three notes wrong; all 157 RNG sites confirmed.
- Clock: the game is mostly, not completely, robust to clock speed.
- Graphics mode would require porting the animations' control flow.
- New debug options for the oracle (call graph, memory dumps at any address).

### Decision: Color 0

The port targets `CONFIG.NFL` Color 0 (no graphics). Remaining display code with Color 0:
the touchdown animation (always 67 draws), the turnover / safety banner (1 draw), the
scoring display, and their delay calls. Reference sets `reference/color0/` were made for
this target.

### Repository

This repository was set up before phase 3: oracle, reference data, analysis output and
the documentation, so that all Python work is tracked from its first commit.

## Phase 3 - the Python port

Plan: [project-plan.md](project-plan.md); per-step documents in [port/](port/README.md).

### Step 3.1 - random-number generator

`nflchallenge.rng`: the LFSR, seed-file parsing, `rand`, `rand10000`, `random_n`. Found
while porting: the game seeds twice at start-up (before and after the coin toss), which
the trace shows as the state returning to the seed after two draws. Verified against all
639,476 draws of the 100 reference runs. [port/3.1-rng.md](port/3.1-rng.md)

### Step 3.2 - software floating point

`nflchallenge.softfloat`: the runtime's 20 floating-point routines transcribed from the
8086 code. To test them on any input, a small DOS program (`oracle/softfloat`) loads a
copy of the runtime segment from NFL.EXE and calls the routines the way the game does;
4,040,000 generated cases gave no difference. The ten Color 0 reference games were also
logged call by call (a new debug-emulator option records the memory a float load or store
touches): all 782,975 calls agree. Found while porting: the float store's "power of two"
bug turns every value that rounds up to the next power of two into about 6.8e38 (not
only some), d2i keeps only the low 16 bits, and -0.0 as a float is read back as a tiny
negative number. [port/3.2-softfloat.md](port/3.2-softfloat.md)

### Step 3.3 - clock and timed waits

`nflchallenge.clock`: the virtual clock and the waits built on it (`timer_start`,
`timer_tick`, `delay`). Checked read by read on all 2,927,680 clock reads of the ten Color
0 reference games, using two traces of each game (the counter, and the tenths a wait still
has to run): every one of the 23,750 waits and its 2.2 million countdown values agree. A
first attempt took the timer arguments from a call log and failed on two games: a call log
can drop an entry or exit when a timer interrupt hits the call, so traces of memory at a
fixed address are the reliable source. Found: the counter is reset once per run, at the
second seeding; a Color 0 game reads the clock about 240,000-330,000 times.
[port/3.3-clock.md](port/3.3-clock.md)

### Parity set

1,000 oracle games for the final proof (`oracle/jobs/parity.txt`: 900 one-game runs with
every ordered pairing, edge-case seeds and random pairings; `parity_multi.txt`: 25
four-game sessions), played twice with identical results. Stored as SHA-256 manifests
(`reference/parity/`, `oracle/parity.py`) rather than full output. Found: in 8 of the 900
games the original stops with the C runtime's "WRITE" error while writing STATS.LOG and
leaves the file cut off ([issue #3](https://github.com/mteeters/nfl-challenge-py/issues/3)).
The user reproduced P0008 and P0064 in DOSBox-X: same scores, same `WRITE` error, and
STATS.LOG cut off at the same byte, so the bug is the original's and the port must copy it.
All eight failing games are shutouts (but only 8 of the 17 shutouts fail).

### Step 3.4 - data-file loaders

The step that set how the port holds game state: `nflchallenge.memory` keeps the data
segment as a 64 KB byte array in the original's layout, initialised from the user's
NFL.EXE, so every routine can be checked against memory dumps taken at its entry and exit.
`nflchallenge.crt` copies the C runtime's file reading, because its scanf is not standard
(it counts matched literals and suppressed items, and stores on failed conversions) and the
team-file reader depends on that. `nflchallenge.loaders` transcribes the readers of
CONFIG.NFL, league.nfl, the menu screens, PBP.NFL, PLYB.NFL, PLS.NFL, CURVES.NFL and the
team files. The debug emulator got full-memory dumps; `oracle/loaders` dumps the original
at 18 points around the loaders for 28 runs (every team as home and visitor) and compares
each loader alone and the whole sequence: all identical, with Color 0 and Color 1. Found:
CONFIG.NFL is read by 196D:2FF3 (the notes said 51B0); the runtime's strncpy ignores its
count; PLS.NFL's window list ends where scanf fails on "Offense: 45"; the menu screens
B-F size the play menus; the PBP.NFL format. [port/3.4-loaders.md](port/3.4-loaders.md)

### Built-in data in the package

At the user's request the port is standalone: the game's initialised data (20,816 bytes of
tables and texts) was extracted from NFL.EXE into `src/nflchallenge/data/dgroup.txt`, and
the port starts from it instead of reading the executable. Tables will move out of it into
named definitions as the steps that use them are ported, so they can become
user-definable later. [port/standalone-data.md](port/standalone-data.md)

### Step 3.4 follow-up: the runtime harness and damaged files

To test what the loaders do with edited or damaged files against the original, two
additions. A harness (`oracle/crt`) runs the game's own C runtime - NFL.EXE with main
replaced, so the runtime starts as in the game - on generated scanf and file-reading
cases: 1,000,000 cases, no difference from `nflchallenge.crt`. And 39 variants of the game
files (missing CONFIG.NFL, damaged team lines, missing STARTERS, bad categories, truncated
binary files, ...) run through the original with the loader dumps: 37 identical,
including every error stop and its message; the 2 others depend on stack or heap
contents left by earlier code and are documented as expected differences. Found: with no
values in CONFIG.NFL the original cannot open any file (empty drive string); a missing
CONFIG.NFL leads to an interactive set-up screen; an over-long team name overruns into the
visitor's coach type; emu2 does not cut long file names to 8.3 as DOS does.

### Step 3.5 - curves and player ratings

`nflchallenge.curves` (curve, curve_interp, get_player_ratings) and `nflchallenge.field`
(team_dir, yards_to_goal, yards_to_gain). The debug emulator got a memory trace (registers,
stack and chosen data-segment ranges at given addresses, appended to one file), and
`oracle/curves/check_trace.py` checks every call of these functions in whole games: the ten
reference games and the 80 sweepA games, about 40 million calls, all identical. With the
shipped curves the soft-float interpolation never differs from plain floating point (all
120,000 possible inputs tried). Found: the runner and the analysis tools both used `NFL_EXE`
with opposite meanings, which made traced games run the unpatched game; no stored result
was affected, and the runner now has its own variable and checks the executable.

### Step 3.6 - play resolution

`resolve_play` and everything it calls: the run and pass engines of root segment 046C
(blocking by zone, pass protection, routes and coverage, the kinds of pass, tacklers,
penalties, fumbles, injuries, returns), the kicking game of overlay 7, the lineup set-up
(brought forward from step 3.8) and the clock helpers it asks. Transcribed from the
lifted pseudo-C with every soft-float operation written out (`LIFT_FP_EXPLICIT=1`). The
local arrays sit in a frame laid out like the original's stack, which caught the one place
the original indexes outside an array. `oracle/resolve/check_trace.py` compares the whole
data segment after every call with the original's: 18,485 calls in the ten reference
games and the 80 sweepA games, all identical, every kind of play included. The play
engine's built-in tables (penalty thresholds, zone tables, 103 floating-point constants)
moved out of the hex data into `play_tables.txt`, the first tables to do so. Found: runs of
most types can never go out of bounds (`||` for `&&`); two "random" draws read the address
of `rand10000` instead of calling it, so every dump-off is complete; handoff fumbles rolled
on pass plays are dropped; the compiler stored some decimal constants a little low.
[port/3.6-resolve.md](port/3.6-resolve.md)

### Table files in TOML

At the user's request the table files are TOML, the format the port's configuration will
use later: `play_tables.txt` became `play_tables.toml` with the same values and comments,
read with Python's `tomllib` (Python 3.11 now required). The assembled start-up data is
byte for byte unchanged, which the existing checksum test guarantees.

### Step 3.7 - the snap, its report, and the statistics

`run_play` (010E:0000) from the snap up to the hand-off to the injury and substitution
code: the run and pass reports, the special plays and scoring of overlay 7, the
penalty window and its enforcement, the banner, touchdown and kick animations of overlay
8 (they wait and draw random numbers even with graphics off), the field strip, the
scoreboard, the clock runoff, and `stats_update` with the player tables. The port keeps no
screen: the text is a list of lines, drawing calls do nothing, but every wait, draw and
variable the drawing code keeps is there. A new checker traces the whole data segment at
three points of each snap and adds a marker to the emulator's message log at each, so the
data segment, the generator, the clock and every line of text are compared snap by snap:
16,545 snaps of the ten reference games and the 80 sweepA games identical, with one
exception, an offsetting penalty (A11) whose window width comes from a stack slot the
original never sets (issue #17). The penalty table and the animation tables moved out of
the hex data (`report_tables.toml`, with far pointers as a new value type). Found: on a
play with an accepted penalty the fumbles are not counted.
[port/3.7-report.md](port/3.7-report.md)

### Fix #19 - grounding's loss of down

The 3.7 notes said the grounding penalty's "Loss of down" was only shown in the penalty
window. Replaying the recorded snaps showed otherwise (R01: 1st down, grounding accepted,
2nd down next): `penalty` advances the down after the enforcement when the table's flag
is -1. The port already did this and matched; only the notes were corrected.

### Step 3.8 - after the snap: injuries and substitutions

`after_play` (010E:32C3) and what it reaches: the injury list (120E), the injury and
"now available" windows, and the roster screen of overlay 0, which a computer coach
drives with simulated keys ("next position", "select") to replace an injured player or
put a better one back when he returns. About 70 functions run in computer-vs-computer
games; the human-only keys and the coach's menu raise NotPorted. A second checker traces
the whole data segment at the call and return of `after_play`: 16,545 snaps of the
ten reference games and the 80 sweepA games identical (data segment, generator, clock,
text). One more heap pointer is left out of the comparison, the C runtime's far-heap rover
(DS:3C32), which only the allocator uses. Found: for a special-teams-only player the
substitute search divides by an unset local; its value is always the return offset left on
the stack by the call just before (1A6D:1B6B), which the port now passes explicitly. Also:
injuries on scoring plays or in the last 3 seconds of a quarter are dropped, and so is an
injury with no free substitute. The roster screen's tables moved to `roster_tables.toml`.
Replaying the recorded 3.7 snaps showed the grounding penalty's loss of down is applied
after all (fix #19).
[port/3.8-after.md](port/3.8-after.md)

### Step 3.9 - play selection and the computer coaches

`select_plays` (0CB9:0008) and everything it reaches in computer-against-computer games:
the play-call windows, the select loop with the play and game clocks, the computer
coaches (their view of the situation, the category lists, the weighted draw of a play,
the clock modes), timeouts, the two-minute warning, and the computer's injury
substitutions on the roster screen (the second half of step 3.8's work). A computer coach
decides at once but presses its keys only as the play clock runs down, so the select loop
runs a few hundred passes per snap, each reading the clock; the port makes the same reads
(1.4 million in the ten reference games). A third checker traces the whole data segment
at the calls of `select_plays` in the quarter loop: 16,577 calls of the ten reference
games and the 80 sweepA games identical. The computer coach level "Advance", which enables
most of the scouting report, is off in every checked game; its overrides are ported but
never ran, and its second look at the drawn play (ov7 196D:0000) raises NotPorted. The coaches' tables moved to
`coach_tables.toml` (one-byte value types).
[port/3.9-coaches.md](port/3.9-coaches.md)

### Step 3.10 - the game flow

`play_game` (0031:000F) up to the STATS.LOG writer, and what it reaches: the game set-up,
`play_quarter`, the quarter changes, the second-half kickoff, the break between quarters
(injured players back), the half-time and end-of-game statistics screen, overtime and
its coin toss, "Another game". The statistics screen prints soft-float averages with
`sprintf("%1.1f")`, so the runtime's printf came first: the formatter and its integer
and floating-point conversions, checked against the runtime itself through a new
`sprintf` record of the C-runtime harness (200,000 generated cases identical). A fourth
checker traces `play_game`'s entry, every `play_quarter` call and return and the
STATS.LOG call, and runs each piece, and each game in one run, against the original:
the ten reference games and the 80 sweepA games identical from the first kickoff to the
end (three of them with overtime), apart from the one offsetting penalty of issue #17. One thing learned: at the first game's entry the clock counter is not the time stored
in the data segment, because the start-up seeding reset it after the last read (the
second game of a session is not seeded again). A new issue (#27):
the colour routine writes DS:5164 under colour setting 3.
[port/3.10-gameflow.md](port/3.10-gameflow.md)

### Step 3.11 - STATS.LOG and the play-by-play

The STATS.LOG writer (overlay 9) with the runtime's buffered text file, and the
play-by-play the oracle makes from the printed text. Issue #3 was solved on the way: the
kicking section of a team without a kicking entry calls `fprintf` without its file, so
the runtime uses the string " *** None ***" as the FILE (file number 0x2D25: "WRITE",
exit, the buffer lost) and a leftover stack slot as the format. Whether it writes at all
depends on that leftover: for the visiting team it is the home team's last kicker
(always fails), for the home team small numbers left by earlier sections, which point
into the interrupt vector table; there the oracle's emulator has zeros except at the
start of each vector, so two of the four home-team cases write nothing and the file is
complete. The port models the slot and the emulator's vector table, and a new checker
confirms the slot in every kicking section. STATS.LOG is identical byte for byte in the
reference games, the sweep and the 17 parity shutouts (8 cut off); the play-by-play
matches the reference runs'. Two new issues: the reference play-by-play drops "Loss of
down" (#34), and the colour routine of #27.
[port/3.11-outputs.md](port/3.11-outputs.md)

### Step 3.12 - whole sessions from nothing

The start-up of main and the set-up overlay, in the original's order: CONFIG.NFL, the
seeding (twice, each setting the virtual clock back), the switches, the session's
STATS.LOG sums, the team selection and the coin toss (two draws, the flips' waits), the
field's images and the 37 draws after them, the screen files, the menus, the data files,
the team files with the special-teams pick (196D:097B, until now left out of the
loaders), the roster screens; and after a game, "pick new teams" (no), the depth charts
reset and the next toss. Compared at `play_game`'s entry first (every byte the game
reads identical), then as whole sessions against the reference runs' own files - the
random-number sequence, the play-by-play with its coin toss, STATS.LOG: the ten
reference sessions, 39 of the 40 two-game sweep sessions, 884 of the 900 parity games
and 24 of the 25 four-game parity sessions identical; every other one stops at the
offsetting penalty of issue #17, identical up to there. The draw sites of the trace
(its addresses) are left for a follow-up. `tools/play.py` plays a session from nothing.
[port/3.12-wholegame.md](port/3.12-wholegame.md)

### Fix #17 - offsetting penalties

The penalty window for offsetting penalties sizes itself from a line length the original
never sets (bp-0x36). Traced in all 18 offsetting penalties of the oracle's games (A11,
16 parity games, M007): the slot always holds 0xFED4, a frame pointer saved under the
tone routine of the referee's whistle, which runs just before the window. Negative as a
signed int, it never wins the comparison, so the width is the longest of the title and
21. With that ported every whole session of the reference, sweep and parity sets is
identical (A11 also with the whole data segment, piece by piece). The sound-off case,
which only a human's key reaches, raises NotPorted.

### Fix #45 - the STATS.LOG buffer when appending

The runtime's text stream fills its buffer only up to the next 2 KB boundary of the file
position, so the second game's STATS.LOG section starts with a short block. Nothing
showed it until a second game stopped with issue #3's `WRITE` (A20 with Advanced
coaches): the port cut the file 1,457 bytes short. Fixed in `statslog.LogFile`.

### Step 3.13 - the Advanced computer coach

The Advanced coach's second look at the drawn play (ov7 196D:0000): every row of the
PLS.NFL strategy table scored against the situation, both lineups' strength and the
opponent's scouting counters, with draws for ties and better rows. New reference sets
with both coaches Advanced (`/A`): advR (10 games) and advA (40 two-game sessions). One
surprise: the check reads two locals it does not set on pass plays. Their leftovers come
from the play draw just before, unless the overlay manager had to read ov7 from the disk
for the call, which leaves its own data segment there; only that case changes a score.
So the port now follows which code overlay is in memory (`overlays.py`). Every whole
session, every play selection (16,838 calls) and every game-flow piece of both sets is
identical to the original. Advanced against Normal needs the in-game coach setup
screen's keys and is not covered. Issue #45 was found and fixed on the way.
[port/3.13-advanced.md](port/3.13-advanced.md)

### Docs - the original depends on interrupt timing (#57)

A random Advanced session (seed 2705953233, Packers at Broncos) parted from the oracle
at its 15th play selection. Not the port: the oracle's run rating in the Advanced check,
a local the original never sets on passes (#48), held 582, the FLAGS word a timer
interrupt had pushed into the slot below the stack pointer. In DOS that depends on the
clock, so the original itself can play the same seed two ways. The port keeps the
no-interrupt value; recorded as issue #57 and in the 3.13 notes.

### Tools - draws compared by where they were made

The session checker compared only the generator's states, and those always agree up to
the shorter game's end: every draw advances the same sequence. So "rng from draw 4612"
in the #57 case named the end of Python's game, not the play where the two parted. Now
every drawing line of the port names the original's call site (`# RNG SEG:OFF`), mapped
from the 100 reference sessions where Python and the oracle draw identically, and the
checker compares sites draw by draw. The #57 case now reports draw 466: the oracle made
the Advanced check's tie-break draw (196D:0713) where Python went on to the defence's
pick, right after pbp line 27. All reference sets stay identical with sites compared.
