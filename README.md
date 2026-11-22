# nfl-challenge-py

An exact Python re-implementation of the simulation engine of **XOR NFL Challenge 2.01**
(MS-DOS, 1985-86, `NFL.EXE`).

The goal is a Python program that, given the same seed, teams and settings, produces
**exactly** the same game as the original: the same random-number stream, the same
`STATS.LOG` byte for byte, and the same play-by-play. Graphics are out of scope; the
target is computer-vs-computer games with graphics off (`CONFIG.NFL` Color 0).

It plays computer-vs-computer games from the game's own team files and, for the same
seed, gives the original's game play for play: the same random-number stream, the same
`STATS.LOG` byte for byte, the same play-by-play. Graphics are out of scope (`CONFIG.NFL`
Color 0).

NFL Challenge was published by XOR Corporation. This project is an independent
re-implementation and is not affiliated with or endorsed by XOR or the NFL. You need your
own copy of the game (below).

## Status

The 2.01 port is complete: whole sessions, from the start-up and coin toss through every
game and `STATS.LOG`, match the original, with the Normal and Advanced computer coaches.
This repository is that release (tag `port-2.01`).

## Repository layout

```text
src/nflchallenge/    the Python port (phase 3): rng.py, softfloat.py, clock.py, memory.py,
                     crt.py, loaders.py, curves.py, field.py, play.py, kicks.py, lineup.py,
                     situation.py, arith.py, tables.py, engine.py, report.py, specials.py,
                     stats.py, fieldview.py, gametime.py, screen.py, after.py, roster.py, coach.py,
                     game.py, statslog.py, pbp.py, images.py, startup.py, overlays.py
  data/                the game's built-in data: dgroup.txt (hex) and named tables
                       (play_tables.toml, report_tables.toml, roster_tables.toml,
                       coach_tables.toml)
tools/               play.py: plays a session in Python from nothing (game files, seed, two
                     teams) and prints its play-by-play and score; play_recorded.py: a
                     reference game from the original's recorded state at kickoff;
                     random_check.py: random seeds and teams, played in Python and in the
                     oracle (or prepared for DOSBox) and compared
tests/               pytest tests; tests/data holds test vectors (soft-float, recorded calls and snaps, ...)
oracle/              everything needed to run the original game deterministically
  setup.sh             builds emu2 + NFL_DET.EXE from YOUR NFL.EXE into oracle/build
  runner.py            plays games in the emulator, writes RNG trace / STATS.LOG / play-by-play
  cmp.py               compares two runs or two folders of runs
  pbp.py               builds the play-by-play from the emulator's text log
  seedpatch/           the seed-file and virtual-clock patches (8086 asm + builder)
  emu2/                patches for the emu2 emulator (deterministic mode, debug options)
  softfloat/           harness that runs the game's own floating-point routines
  crt/                 harness that runs the game's own file reading, scanf and sprintf
  curves/              call-by-call check of the curve and rating functions in whole games
  resolve/             call-by-call check of resolve_play (whole data segment) in whole games
  report/              snap-by-snap check of run_play and stats_update (data segment, text) in whole games
  after/               snap-by-snap check of after_play (injuries, substitutions) in whole games
  coach/               check of every play selection (computer coaches, clocks) in whole games
  game/                check of the game flow: each quarter and break, and whole games in one run
  statslog/            check of the STATS.LOG writer: the data segment, the file byte for byte
  session/             whole sessions from nothing against the reference runs' trace, play-by-play, STATS.LOG
  clock/               check of the clock model against traces of the game's clock reads
  loaders/             memory dumps around the data-file loaders, edited/damaged file variants, the check
  jobs/                job lists (name seed home visitor) for the reference sets
docs/                documentation (start at docs/README.md)
```

## The original game files are not included

`NFL.EXE`, the team files and the other data files of NFL Challenge are not part of this
repository. (The Python port does not need `NFL.EXE`: the game's built-in tables were
extracted into `src/nflchallenge/data/`, partly as readable TOML tables; it does read the
data files.) Put your copy of the game (version 2.01, `NFL.EXE` md5
`f5f17462baf4cfe1f5d5bf15be14ae7a`) in a folder named `game/` at the top of the repo (it is
git-ignored; a symbolic link works), or point `NFL_GAME` at it.

## Quick start (oracle)

```sh
# once: build the emulator and the patched game (needs git, a C compiler, make, python3)
NFL_GAME=/path/to/NFL sh oracle/setup.sh

# play the 10 reference jobs with graphics off, twice, and compare the runs
cd oracle
python3 runner.py jobs/reference.txt --out ../runs/a --color 0 --jobs 4
python3 runner.py jobs/reference.txt --out ../runs/b --color 0 --jobs 4
python3 cmp.py ../runs/a ../runs/b
```

`RESULT MATCH` means the oracle is deterministic on your machine. Details:
[docs/oracle.md](docs/oracle.md).

## Tests

Python 3.11 or later.

```sh
pip install -e .[dev]
pytest
```

The reverse-engineering material (the pseudo-C of `NFL.EXE`, its listings and the lifter)
and `reference/`, the original's captured runs, are not in this public release; the tests
that compare against those captures are skipped. Tests that need the original game files are skipped unless `game/` (or `NFL_GAME`) is
present; the ones that run the original code also need the oracle build
(`sh oracle/setup.sh`, which also builds `oracle/build/SFH.COM`). Two tests re-assemble
the committed binaries from their sources and are skipped when `nasm` is not installed;
they only matter if someone edits the `.asm` files.

## Playing a game in Python

With the original game files in `game/` (or `NFL_GAME`):

```sh
python3 tools/play.py Bills Dolphins --seed 12345              # home team first
python3 tools/play.py Jets Broncos --seed 2990625620 --games 2 --stats STATS.LOG
```

The session is the one the oracle plays (`NFL.EXE /l`, Color 0, computer coaches); the
same seed gives the original's game, play for play.

To check that on seeds nobody chose, `tools/random_check.py` picks random seeds and
teams, logs them (`runs/random/seeds.log`), plays each session in Python and in the
oracle (it needs `sh oracle/setup.sh`) and compares the random draws (where each was
made, and the generator's state), the play-by-play and STATS.LOG. A difference names
the first draw made at a different place in the code, with the play-by-play line it
came after:

```sh
python3 tools/random_check.py --count 20 --jobs 2          # add --games 2, --advanced
python3 tools/random_check.py --dosbox ~/dosbox-runs       # also a folder per session for DOSBox
python3 tools/random_check.py --compare-dosbox ~/dosbox-runs runs/random/python   # every session folder
```

## License

MIT (see [LICENSE](LICENSE)) for this project's code and documentation. The original game,
its files and its data remain the property of their owners.

## Documentation

Start at [docs/README.md](docs/README.md). The most important documents for writing the
port are [docs/porting-rules.md](docs/porting-rules.md),
[docs/engine/overview.md](docs/engine/overview.md) and
[docs/engine/time-model.md](docs/engine/time-model.md).
