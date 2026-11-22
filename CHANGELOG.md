# Changelog

## Unreleased

### Tools: draws compared by where they were made
- `src/nflchallenge/rngsites.py`: each line of the port that draws names the original's
  site in a `# RNG SEG:OFF` comment (`# RNG A/B` for several, `# RNG caller` for a helper);
  a recorder keeps each draw's site, line and screen position.
- `tools/annotate_rng_sites.py`: checks or writes the comments from the reference sets
  (R, sweepA, advR, advA: 100 sessions, 115 drawing lines; 4 lines no set reaches).
- `oracle/session/check.py` (and so `tools/random_check.py`): the draws are compared by
  site and state, and the first differing draw is reported with both sites and the
  play-by-play line before it; random_check's Python `.rng` has the sites and lines.
  The session tests check every draw's site.
- Removed or replaced: the report "rng from draw N (x / y draws)", which named the end
  of the shorter sequence, not where the games parted; `check.run` returns a `Run`
  (it still unpacks as before); random_check's `- -` columns. The source changes are
  comments only.

### Docs: interrupt timing in the original (#57)
- `docs/port/3.13-advanced.md`: a timer interrupt can leave its flags in the Advanced
  check's unset rating (bp-0x36), so the original can play one seed differently; the
  port keeps the no-interrupt value. Issue #57, linked from #48.
- Removed or replaced: nothing.

### Tool: random_check.py compares whole folders
- `--compare-dosbox DOSBOX_DIR [PYTHON_DIR]`: every session folder of the first with the
  folder of the same name in the second (default `runs/random/python`), with a summary;
  two STATS.LOG files still work. A DOSBox file still empty is reported as not played.
- Removed or replaced: the two-files-only `--compare-dosbox`; the README example.

### Tool: random_check.py says where each STATS.LOG is
- With `--dosbox`, the summary names the DOSBox folder's STATS.LOG (empty until the game
  is played there), Python's STATS.LOG and the `--compare-dosbox` command.
- Removed or replaced: nothing.

### Tool: random seeds against the original
- `tools/random_check.py`: random (or given) seeds and teams, logged before they run
  (`seeds.log`, `jobs.txt`); each session played in Python and in the oracle and
  compared (random-number sequence, play-by-play, STATS.LOG); `--dosbox DIR` prepares a
  folder per session for DOSBox(-X) with the keys to press, `--compare-dosbox` compares
  its STATS.LOG. README section.
- Removed or replaced: nothing.

### Docs: the Advanced play check's bug recorded (#48)
- `docs/port/3.13-advanced.md` "Found on the way" and `docs/project-plan.md` phase 4:
  the original's unset values on pass plays, issue #48, to be fixed in phase 4.
- Removed or replaced: nothing.

### Step 3.13 - the Advanced computer coach
- `coach.advanced_check` (ov7 196D:0000), `team_strength` (196D:081D), `strategy_row`
  (0FAC:1AA6); `nflchallenge.overlays` follows which overlay is in memory (hooks at the
  overlay thunk targets); `coach_pick_play` keeps its stack leftovers.
- Reference sets `reference/color0/advR` and `advA` (`/A`); `runner.py --args`,
  `$NFL_ARGS`; `session/check.py --args`; the coach checker traces overlay loads.
- Verified: advR 10/10, advA 40/40 whole sessions; 16,838 play selections and every
  game-flow piece identical; Normal sets unchanged. `tests/test_session.py`: the advR
  sessions, A01 and A20.
- Removed or replaced: the NotPorted of the Advanced play check (3 calls); the 3.9 doc's
  "not exercised" note, the port README row and the plan's 3.13 row rewritten.

### Fix #45 - STATS.LOG buffer when appending
- `statslog.LogFile`: the first block fills only up to the next 2 KB boundary of the
  file position (13F3:0CDE), as the runtime does; it matters when a later game of a
  session stops with `WRITE` (A20 of the Advanced sweep). `test_log_file_appending`.
- Removed or replaced: `LogFile._put`'s fixed 2,048-byte limit.

### Fix #17 - offsetting penalties
- `specials._offsetting_window` (1A09:1334, codes above 0x5A): the window with
  "Offsetting Penalties," and "Yardage Cancelled."; the unset width slot is the whistle's
  saved frame pointer, negative (`OFFSETTING_STALE_WIDTH`); sound off raises NotPorted.
- Verified: A11 (whole data segment, `oracle/game/check_trace.py --whole`), and the 16
  parity games and M007 as whole sessions: now R 10/10, sweepA 40/40, parity 900/900,
  parity sessions 25/25. `tests/test_session.py` plays A11.
- Removed or replaced: the `NotPorted('offsetting penalties ...')` in
  `specials.penalty_window`; the "not ported" notes on #17 in the 3.7, 3.10, 3.11, 3.12
  docs, the port README and README rewritten as fixed.

### Step 3.12 - whole sessions from nothing
- `nflchallenge.startup` (196D:0000, main 0000:0000, the coin toss 196D:58B2, 0031:0458's
  way to the next game, 1A6D:4E13, 196D:0B24), `nflchallenge.images` (the field's
  images), `loaders.pick_special_teams` (196D:097B, called at the end of `load_team`).
- `oracle/session/check.py`; `tests/test_session.py`; `tools/play.py`; docs
  `port/3.12-wholegame.md`.
- Verified: R01-R10, sweepA 39/40, parity 884/900, parity sessions 24/25 identical
  (random-number sequence, play-by-play, STATS.LOG); the rest stop at #17.
- Removed or replaced: `load_team` now writes the special-teams pick (DS:6B61-6B88);
  `oracle/loaders/spec.py` `NOT_HERE` emptied, the pick part of the team output, 114
  team digests in `tests/data/loaders.txt` / `loader_variants.txt` updated; the
  play_recorded.py docstring and the 3.4 doc's notes on the pick rewritten.

### Plan: team files read more forgivingly
- `docs/project-plan.md`, phase 4: read a speed without its tenths as x.0 (and look at
  the other damaged-line cases of the same kind).
- Removed or replaced: nothing.

### Loader variants: speeds without tenths
- `oracle/loaders/variants.py`: `team_speed_whole` (one player's speed "5" for "5.0"),
  `team_speeds_whole` (every x.0 speed), `team_speed_whole_first` (the first player:
  stack leftovers, an expected difference); jobs V40-V42; their results in
  `tests/data/loader_variants.txt` (the first two identical to the original).
  `tests/test_loaders.py`: `test_speed_without_tenths`. `docs/port/3.4-loaders.md`.
- Removed or replaced: nothing.

### Plan: the kickoff spot as a setting
- `docs/project-plan.md`, phase 4: the kickoff spot (and the safety free-kick spot)
  becomes a setting; where the original fixes them (0B97:029D, 1A09:0646) and what to
  check first.
- Removed or replaced: nothing.

### Tool: STATS.LOG from a replayed game
- `tools/play_recorded.py R01 --stats [FILE]`: after the game, the ported writer writes
  its STATS.LOG (default `R01-STATS.LOG`) and compares it with the reference run's (all
  ten identical). The writer's own reads come from `tests/data/statslog_snaps.txt.gz`.
- Removed or replaced: nothing.

### Issue #36 - P0592 confirmed in DOSBox-X
- `tests/test_statslog.py`: P0592's STATS.LOG as DOSBox-X left it (4,096 bytes, "WRITE"),
  next to P0523's; both are the port's byte for byte. `docs/port/3.11-outputs.md` says so.
- Removed or replaced: `test_p0523_as_dosbox` (now `test_as_dosbox`, for both games).

### Fix #36 - issue #3's stop as on DOS, not as in the emulator
- `nflchallenge.statslog`: a format pointer outside the data segment (the interrupt
  vector table) counts as non-empty, as on DOS: a scoreless home team without a kick
  always stops the program. DOSBox-X confirms P0523 (its 4,096-byte STATS.LOG is the
  port's). The oracle's emulator, with its own vector table, finishes P0523 and P0592.
- `oracle/statslog/check_trace.py` counts those as an oracle artifact (the port's file
  must be the emulator's cut at a 2 KB boundary); `tests/data/statslog_snaps.txt.gz`'s
  expected files for P0523 and P0592; `tests/test_statslog.py` checks P0523 against the
  DOSBox-X file. Docs: 3.11, oracle notes, port index.
- Removed or replaced: the port's model of the emulator's vector table (moved to the
  checker, `emu2_vector_byte`); the two games' expected digests.

### Step 3.11 - STATS.LOG and the play-by-play
- `nflchallenge.statslog`: the STATS.LOG / AVGSTATS.LOG writer (ov9 2091:0000: team
  section, season sums / minima / maxima / averages, the eight individual sections with
  the players' sort ov7 1E02:273B), the runtime's buffered text file (`LogFile`), and
  issue #3's stop (`ProgramExit`, `Slot`: the stack slot the broken fprintf reads).
- `nflchallenge.pbp`: the play-by-play from the port's text, as `oracle/pbp.py`.
- `nflchallenge.screen`: an event label per printed line (`labels`, `print_event`,
  `window`, `add`, `clear`); the penalty, injury, timeout, two-minute and message-line
  prints are labelled.
- `oracle/statslog/check_trace.py`, `oracle/jobs/shutouts.txt`; `oracle/game/check_trace.py`
  compares labels and the play-by-play. `tests/test_statslog.py` with
  `tests/data/statslog_snaps.txt.gz`; `tests/test_game.py` compares the play-by-play with
  the reference runs'. `tools/play_recorded.py` prints the ported play-by-play.
- Issue #3 solved (cause and reproduction); issue #34 (the reference play-by-play drops
  "Loss of down").
- Removed or replaced: `tools/play_recorded.py`'s own play-by-play formatting (now
  `nflchallenge.pbp`); the game checker resets the text with `Screen.clear`. Nothing else.

### Fix #32 - step 3.12 in the port index
- `docs/port/README.md`: the missing row for step 3.12 (whole games), planned.
- Removed or replaced: nothing.

### Tool: play a reference game in Python
- `tools/play_recorded.py R01`: one of the ten reference games played by
  `game.play_game` from the original's state at kickoff (taken from
  `tests/data/game_snaps.txt.gz`, since the set-up before the game is not ported yet);
  prints the play-by-play by quarter and the score, and compares the end with the
  original's game (all ten identical).
- Removed or replaced: nothing.

### Fix #29 - printf test cases the same on every platform
- `oracle/crt/crt_cases.py`: the powers of ten of the printf cases are parsed
  (`float('1e%d')`) instead of computed with `**`, which uses the C library's `pow` and
  gave other values on macOS; `tests/data/printf_cases.txt` recorded again against the
  original runtime (100,000 cases, identical to the model).
- Removed or replaced: the `10.0 ** e` expressions of `pf_double`; the recorded digests.

### Step 3.10 - the game flow
- `nflchallenge.game`: `play_game` (0031:000F, up to the STATS.LOG writer at 0031:0458),
  in pieces `game_start`, `play_quarter` (0031:07FD) and `game_between`; the game set-up
  (0031:070E), the quarter changes, the second half, overtime and its coin toss, the
  break between quarters (ov0 1A6D:500A / 52D9), `clock_runoff` (0AAB:0A59), the
  scoreboard and clock-box helpers (0C5F, 0AAB), `reset_coach_memory` (0FAC:15E8), the
  statistics screen (ov7 1E02:0004 / 03EB). A human coach's waits raise NotPorted.
- `nflchallenge.crt`: the runtime's printf (`sprintf`, `format`, the formatter 16F9:000C,
  `ltoa` 1756:0005, `fp_convert` / `fp_scale` / `fp_digits` 1839:0007 / 0228 / 05E1).
- `oracle/crt`: a sprintf record in the harness; `crt_cases.generate_printf`;
  `make_crt_cases.py --printf`; `tests/data/printf_cases.txt` (100,000 cases).
- `oracle/game/check_trace.py` (pieces, `--whole`, `--record`, `--ref`, `--trace`);
  `tests/test_game.py` with `tests/data/game_snaps.txt.gz`.
- `docs/port/3.10-gameflow.md`; README, port index, plan, worklog, oracle notes.
- Issue #27 (colour 3: 130A:0005 writes DS:5164).
- Removed or replaced: DS:8513-8516 (the far pointer to the last screen file read) added
  to the checkers' ignored bytes; the C-runtime harness binary rebuilt with the sprintf
  record; `read_recorded` in `tests/test_crt.py` takes a file name. Nothing else.

### Plan: the Advanced computer coach
- `docs/project-plan.md`: step 3.13, the Advanced computer coach (coach level "Advance",
  its overrides and its second look at the drawn play, with new reference games); a
  phase 4 section with the decisions for after the port: the original's bugs corrected
  then, Advance as the default coach level, the tables user-definable.
  `docs/port/README.md`: 3.13 planned. Issue #25.
- Removed or replaced: nothing.

### Fix #23 - the Advanced coach's play check
- `docs/port/3.9-coaches.md`, `docs/worklog.md`: ov7 196D:0000 is the Advanced computer
  coach's second look at its drawn play (lineup ratings, strategy tables, scouting
  counters, random draws; it may change the play), not "play-calling help"; DS:44A0 /
  44A2 is the coach level (Normal / Advance, setup screen or `/A`).
- `nflchallenge.coach`: the NotPorted message and the constant names (`ADVANCED1/2`,
  `C_ADV_OFF/DEF`, were `HELP1/2`, `C_HELP_OFF/DEF`). No change in behaviour.
- Removed or replaced: the wrong name in the docs, the message and the constants.

### Step 3.9 - play selection and the computer coaches
- `nflchallenge.coach`: `select_plays` (0CB9:0008), `select_scrimmage`, `select_loop`, the
  computer coaches (`coach_think`, `coach_offense`, `coach_defense`, `coach_pick_play`,
  clock modes), the play and game clocks during selection, the two-minute warning,
  timeouts (ov7 1DCA), the computer's injury substitution (ov0 1A6D:53C9).
- `oracle/coach/check_trace.py` (whole data segment at the calls and returns of
  select_plays in play_quarter, text, `--ref`, `--record`, `--trace`);
  `tests/test_coach.py` with `tests/data/coach_snaps.txt.gz` (the 1,876 calls of the
  reference games).
- Built-in tables: `data/coach_tables.toml` (the coaches' category lists, list choice
  and distance classes; 224 bytes); table files have one-byte types `int8` and `uint8`.
- Docs: `docs/port/3.9-coaches.md`; notes in oracle, standalone-data, project-plan, port
  README, README status and layout.
- Removed or replaced: 224 bytes of `data/dgroup.txt` replaced by `--` (values in
  `coach_tables.toml`, assembled data unchanged); `tests/test_memory.py`'s unknown-type
  example is now "int32". Nothing else removed.

### Step 3.8 - after the snap: injuries and substitutions
- `nflchallenge.after`: `after_play` (010E:32C3), `injury_sub`, `injury_returns`, the
  injury list and substitute search (120E); `nflchallenge.roster`: the roster screen of
  overlay 0 (the computer coach's substitutions through its keys), the injury and
  return windows, the injury record, special-teams replacements, the deferred play-call
  windows (0CB9).
- `oracle/after/check_trace.py` (whole data segment at the call and return of
  after_play, text, `--ref`, `--record`, `--trace`); `tests/test_after.py` with
  `tests/data/after_snaps.txt.gz` (the 1,873 snaps of the reference games).
- `oracle/report/check_trace.py`: `trace_job` and `Recorder` take the trace points and the
  function to run; IGNORED also has the C runtime's far-heap rover (DS:3C32-3C35).
  `make_snaps.py` takes a title. `tests/test_report.py`: `read_snaps` takes a file name.
- Built-in tables: `data/roster_tables.toml` (position names, depth-chart labels and
  entries, the injury window's lines; 406 bytes).
- Docs: `docs/port/3.8-after.md`; notes in oracle, standalone-data, project-plan, port
  README, README status and layout.
- Removed or replaced: 406 bytes of `data/dgroup.txt` replaced by `--` (values in
  `roster_tables.toml`, assembled data unchanged).
  Nothing else removed.

### Fix #19 - notes on grounding's loss of down
- `docs/port/3.7-report.md`, the `penalties` comment in `data/report_tables.toml` (and
  `analysis/tools/move_tables.py`, which writes it), `docs/worklog.md`: intentional
  grounding's loss of down is applied (`penalty` calls `next_down` when the table's
  first_down is -1). The 3.7 notes said it was not. No code change.
- Removed or replaced: the wrong "Found on the way" item of 3.7 and the wrong comment.

### Step 3.7 - the snap, its report, and the statistics
- `nflchallenge.report`: `run_play` (010E:0000) up to the statistics, the run and pass
  reports, downs, the text pieces; `nflchallenge.specials`: the special plays, scoring,
  penalties (overlay 7) and the animations (overlay 8); `nflchallenge.stats`:
  `stats_update`, the player tables; `nflchallenge.fieldview`: the field strip and the
  scoreboard; `nflchallenge.gametime`: the clock runoff, the timed waits;
  `nflchallenge.screen`: text output as a list of lines; `nflchallenge.engine`: the state
  a game runs on.
- `oracle/report/check_trace.py` (whole data segment at three points of each snap, the
  text between them, `--ref`, `--record`, `--trace`) and `make_snaps.py`;
  `tests/test_report.py` with `tests/data/report_snaps.txt.gz` (the 1,873 snaps of the
  reference games, compact).
- Built-in tables: `data/report_tables.toml` holds the penalty table and five animation
  tables (1,118 bytes); table files have a `farptr` type and a type per column.
- The debug emulator writes `M|<record>` to the message log at each memory-trace record
  (`oracle/emu2/emu2-audit-debug.patch` regenerated); `oracle/pbp.py` skips those lines.
- Docs: `docs/port/3.7-report.md`; notes in oracle, standalone-data, project-plan, port
  README, README status and layout. Issue #17: offsetting penalties (not ported yet).
- Removed or replaced: 1,118 bytes of `data/dgroup.txt` replaced by `--` (the values are in
  `report_tables.toml`; the assembled data is unchanged); `play_tables.toml` re-written
  with a space before long rows' comments (whitespace only); `Memory` has a `dseg`
  attribute; `move_tables.py` keeps other files' `# moved:` notes. Nothing else removed.

### Docs: README brought up to date
- `README.md`: status (steps 3.5 and 3.6 done, 3.7 next), the new modules, `data/` and
  `oracle/resolve/` in the layout, Python 3.11. `docs/workflow.md`: a step also updates the
  README's status and layout.
- Removed or replaced: the README's old status line (3.1-3.4 done) and module list.

### Table files in TOML
- `src/nflchallenge/data/play_tables.txt` became `play_tables.toml` (same 12 tables and
  values, same comments); `nflchallenge.tables` reads it with `tomllib` and checks types
  (int16 values must be 16-bit ints, double values must be floats).
- Python 3.11 or later is now required (`tomllib`); `pyproject.toml` ships `data/*.toml`.
- `analysis/tools/move_tables.py` writes TOML and takes `--bytes FILE` (the initialised
  data to write the tables from, for a format change like this one).
- Removed or replaced: `play_tables.txt` (replaced by `play_tables.toml`); the old
  `table name ADDR col:w` format and its reader; the `# moved:` notes in `dgroup.txt` now
  name the .toml file; Python 3.10 support. The assembled start-up data is unchanged
  (same SHA-256).

### Docs: the end of a half in step 3.6
- `docs/port/3.6-resolve.md`: new section on what changes when the half is ending (no
  penalty on the play, the last-play heave, no fumble roll after completions and sacks).
- Removed or replaced: nothing.

### Step 3.6 - play resolution
- `nflchallenge.play`: `resolve_play` and the 046C engine (runs, passes, penalties,
  snaps, injuries, fumbles, interception and fumble returns); `nflchallenge.kicks`: the
  kicking game (overlay 7); `nflchallenge.lineup`: `set_lineup` and the special-teams
  lineups; `nflchallenge.situation`: hurry-up, end of half, time left; `nflchallenge.arith`:
  `round_d`, int division, float variables, data-segment constants.
- `oracle/resolve/check_trace.py` (whole data segment at resolve_play's entry and return,
  `--record`, `--trace`) and `make_calls.py`; `tests/test_resolve.py` with
  `tests/data/resolve_calls.txt` (the 2,110 calls of the reference games, compact).
- Built-in tables: `nflchallenge.tables` reads named table files; `data/play_tables.txt`
  holds the play engine's 12 tables (1,210 bytes) and `analysis/tools/move_tables.py`
  moved them; tests in `test_memory.py`.
- `analysis/tools/lift.py`: `LIFT_FP_EXPLICIT=1` prints the soft-float calls with their
  operands in order.
- Docs: `docs/port/3.6-resolve.md`; notes in porting-rules, pseudo-c, oracle,
  standalone-data, project-plan (set_lineup brought forward from 3.8).
- Removed or replaced: 1,210 bytes of `data/dgroup.txt` replaced by `--` (the values are in
  `play_tables.txt`; the assembled data is unchanged); `memory.read_dgroup_file` now
  merges the tables (new optional argument). Nothing else removed.
### Fix #11 - notes on resolve_play's results
- `docs/engine/data-structures.md`: a field goal takes 30 tenths (was 40); receiver record
  +6 is the receive rating (was "depth"). `analysis/listings/names.txt` and
  `analysis/tools/lift_names.txt`: def_pos is {engaged, level, lateral} (was "depth");
  play_tenths is in tenths of a second (was "seconds").
- Removed or replaced: only those four wrong words; nothing else.

### Step 3.5 - curves and player ratings
- `nflchallenge.curves`: `curve`, `curve_interp`, `get_player_ratings`;
  `nflchallenge.field`: `team_dir`, `yards_to_goal`, `yards_to_gain`.
- Debug emulator: `EMU2_MEMTRACE` (registers, stack and data-segment ranges at chosen
  addresses, one file). `oracle/curves/check_trace.py` checks the functions call by call
  in whole games and that the traced games are the reference games; `make_calls.py`
  records `tests/data/curve_calls.txt`; `tests/test_curves.py`.
- `oracle/runner.py`: the patched game comes from `NFL_DET_EXE` (was `NFL_EXE`, which the
  analysis tools use for the original game) and must be NFL_DET.EXE (md5 checked).
- Removed or replaced: runner's `NFL_EXE` variable (now `NFL_DET_EXE`); in the debug patch
  the dump-address parsing uses `strtok_r` instead of `strtok`, and the per-instruction hook
  line now also calls the memory trace.

### Step 3.4 follow-up: C-runtime harness and damaged files
- `oracle/crt/`: `CRTH.EXE` (NFL.EXE with main replaced by `crth.asm`, built in
  `setup.sh`) runs the game's own sscanf / fopen / getc / ungetc / fgets / fscanf on test
  records; `crt_harness.py`, `crt_cases.py`, `make_crt_cases.py`. 1,000,000 cases, no
  difference. `tests/data/crt_cases.txt` (50,000 cases as digests); `test_crt.py` checks
  them, runs fresh cases through the original (needs_oracle) and checks crth.bin (nasm).
- `oracle/loaders/variants.py` and `oracle/jobs/loader_variants.txt`: 39 edited / damaged
  game-file variants run through the original; `check_dumps.py` handles runs that stop
  early and compares messages; `tests/data/loader_variants.txt`, tests in `test_loaders.py`.
- `nflchallenge.loaders`: the loaders print the original's messages (`mem.console`) and
  stop with them; files are opened by the whole drive + name string as the original does
  (an empty or other drive fails), with DOS 8.3 names; `load_game_data` stops when
  CONFIG.NFL is missing (the original asks on screen). `nflchallenge.crt.scanf` can report
  the bytes it stores. `Memory.malloc` gives blocks of at least 4 bytes, even-sized, as the
  runtime does; a pointer the port never handed out reads zeros.
- `runner.py`: with `NFL_SAVE_ERR`, also keeps the game's text output as `<name>.out`.
- Removed or replaced: `loaders.find_file` returns None instead of raising (the new
  `open_or_exit` prints the original's message and raises); `LoadError` texts are now the
  original's messages ("bad curves.nfl" became "Bad c:curves.nfl", ...); `runner.py` no
  longer discards the game's standard output (it is captured, and saved only with
  `NFL_SAVE_ERR`); in `make_dumps.py` the per-run line no longer says INCOMPLETE (a variant
  is expected to stop early). (The new modules are named `crt_*` because
  `oracle/softfloat` already has `harness.py` and `cases.py`.)

### Built-in data in the package
- `src/nflchallenge/data/dgroup.txt`: the game's initialised data (DS:0000-514F, 20,816
  bytes) as an annotated hex listing, extracted with `analysis/tools/extract_dgroup.py`.
- `Memory.initial()` starts from it; the port no longer reads NFL.EXE. Replaced: the
  loader tests and `oracle/loaders/check_dumps.py` used `Memory.from_exe` (kept, now only
  to check the data file against the executable); `check_dumps.py` lost its `--game`
  option, which only served that. `pyproject.toml` ships `data/*.txt`.
- `tests/test_memory.py`; docs `docs/port/standalone-data.md`.

### Step 3.4 - data-file loaders
- `nflchallenge.memory`: game memory as the original lays it out (the 64 KB data segment
  as a byte array, initialised from the user's NFL.EXE; far pointers; the far heap).
- `nflchallenge.crt`: the C runtime's getc / fgets / scanf / sscanf / atol, transcribed
  with their differences from standard C.
- `nflchallenge.loaders`: CONFIG.NFL, league.nfl and the team selection result, the menu
  screens, PBP.NFL, PLYB.NFL, PLS.NFL (with the strategy tables), CURVES.NFL, the team
  files; `load_game_data` runs them in the original's order.
- `oracle/loaders/`: `make_dumps.py` (memory dumps at the entry and exit of every loader),
  `check_dumps.py` (isolated and whole-sequence comparison), `spec.py` (what each loader
  writes); `oracle/jobs/loaders.txt` (28 runs: every team as home and as visitor).
- Debug emulator: `EMU2_DUMP_FULL` (dump all memory, with load segment and registers),
  `EMU2_DUMP_AT_EXIT`, up to 32 `EMU2_DUMP_AT` addresses.
- `tests/test_loaders.py` with `tests/data/loaders.txt` (digests of every loader's output
  in the original), `tests/test_crt.py`.
- docs: `docs/port/3.4-loaders.md`; data-structures.md corrected (CONFIG.NFL is read by
  196D:2FF3) and extended (league.nfl, PBP.NFL, menu screens, PLS.NFL records).

### Parity set
- `oracle/jobs/parity.txt` (900 one-game runs: every ordered pairing, edge-case seeds,
  random pairings) and `parity_multi.txt` (25 four-game sessions): 1,000 games, Color 0.
- `reference/parity/`: manifests of both sets from two identical oracle passes.
- `oracle/parity.py`: writes manifests (SHA-256 of trace, STATS.LOG, play-by-play) and
  checks runs against them.
- Issue #3 (the `WRITE` error in 8 games) confirmed in DOSBox-X: a bug in the original.

### Step 3.3 - clock and timed waits
- `nflchallenge.clock`: NFL_DET's virtual clock (`read_dos_time`, reset at seeding) and the
  game's waits: `timer_start`, `timer_tick`, `timer_wait`, `delay` with its options.
- `oracle/clock/check_trace.py`: checks the model read by read against two oracle traces
  of the clock routine (counter, and the tenths left to wait).
- `tests/test_clock.py` with `tests/data/clock_waits.txt` (the 23,750 waits of the ten
  Color 0 reference games) and `tests/data/clock_reads.txt` (clock reads per game by
  caller).
- docs: `docs/port/3.3-clock.md`.

### Process
- Every step on its own branch, merged by pull request; one GitHub issue per problem
  (`docs/workflow.md`).

### Step 3.2 - software floating point
- `nflchallenge.softfloat`: the C runtime's double arithmetic (segment 13F3) transcribed
  routine by routine: `add`, `sub`, `rsub`, `mul`, `div`, `neg`, the six compares,
  `i2d`, `u2d`, `l2d`, `ul2d`, `d2i`, `d2l`, `ld32`, `st32`.
- `oracle/softfloat/`: SFH.COM harness that runs the original routines (built from your
  NFL.EXE by `build.py`, also by `setup.sh`), case generator, `make_cases.py`,
  `check_calls.py` (checks every soft-float call of a logged game).
- `oracle/emu2/emu2-audit-debug.patch`: new option `EMU2_CALLLOG_PTR` (logs the bytes a
  float load reads / a float store writes).
- `tests/test_softfloat.py` with `tests/data/softfloat_cases.txt` (20,000 results of the
  original routines); a fresh random run against the original when the oracle is built.
- docs: `docs/port/3.2-softfloat.md`; porting rules and README updated (the nasm test is
  optional).

### Step 3.1 - random-number generator
- `nflchallenge.rng`: `Rng` (state, seeding, `rand`, `rand10000`, `random_n`),
  `parse_seed_file`, `to_int16`.
- `nflchallenge.oracle_trace`: reader for `.rng` traces and job files.
- `tests/test_rng.py`: replays all 100 reference traces (639,476 draws) plus unit tests.
- docs: `docs/port/` (status, `3.1-rng.md`); seeding at start-up documented.
- pytest finds `src/` without installing (`pythonpath` in pyproject.toml).

### Added
- Repository set up for phase 3 (the Python port):
  - `oracle/`: seed and virtual-clock patches with their builder, emu2 patches
    (deterministic mode and the audit debug options), `setup.sh`, `runner.py` (now with
    `--color`), `cmp.py`, `pbp.py`, job lists.
  - `reference/`: RNG traces, `STATS.LOG` and play-by-play for R01-R10 and A01-A40, with
    graphics off (Color 0, the port's target) and on.
  - `analysis/`: pseudo-C of all 851 functions, generated listings, the analysis tools.
  - `docs/`: project plan, work log, workflow, oracle guide, porting rules, the engine
    documents and the audit (converted from the phase-2 notes).
  - `tests/`: oracle and reference-data checks; soft-float test vectors.
