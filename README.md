# NFL Challenge 2.01 in Python

An exact Python re-implementation of the game engine of **XOR NFL Challenge 2.01**
(MS-DOS, 1985-86). Give it two teams and a seed and it plays the same game the original
`NFL.EXE` plays: the same play calls, the same play-by-play, the same final score and the
same `STATS.LOG`, byte for byte. Both teams are coached by the computer, and there are no
graphics: it prints the game as text.

NFL Challenge was published by XOR Corporation. This project is an independent
re-implementation, not affiliated with or endorsed by XOR or the NFL. **It does not include
the game:** you need your own copy of NFL Challenge 2.01 (below).

## What you need

- **Python 3.11 or later.** Check with `python3 --version` (on Windows, `py --version`).
  Nothing else: the port uses only Python's standard library.
- **Git**, to download the code (or download the ZIP from GitHub's green **Code** button).
- **Your copy of NFL Challenge 2.01**: the folder with `NFL.EXE`, `CURVES.NFL`,
  `CONFIG.NFL` and the team files (`BILLS.NFL`, `BILLS.ROS`, ...). The Python port reads
  the team and data files; it doesn't run `NFL.EXE`. The version must be 2.01 (`NFL.EXE`
  md5 `f5f17462baf4cfe1f5d5bf15be14ae7a`).

## Install

1. Download the code:

   ```sh
   git clone https://github.com/mteeters/nfl-challenge-2.01.git
   cd nfl-challenge-2.01
   ```

2. Copy your NFL Challenge folder into the repository as `game/`, so that
   `game/NFL.EXE` and `game/BILLS.NFL` exist. (`game/` is ignored by git, so it is never
   uploaded.) To keep the game where it is instead, use a link, or point to it each time:

   ```sh
   ln -s /path/to/NFL game                 # macOS and Linux: a link named game
   export NFL_GAME=/path/to/NFL            # or set NFL_GAME (Windows: set NFL_GAME=C:\NFL)
   ```

   `--game-dir PATH` on the command line works too. If the folder isn't found, or isn't
   the NFL Challenge folder, `play.py` says so and where it looked.

That's all you need to play. Installing the package is only needed to run the tests
(below).

## Play a game

```sh
python3 tools/play.py Bills Dolphins --seed 12345
```

On Windows use `py` in place of `python3`.

- **The teams:** the home team comes first, then the visitors, by their short names as the
  game's team selection lists them, in any case: `Bills`, `49ers`, `Raiders`. A wrong name
  prints the league's list of teams. Teams you made or edited in the original game work the
  same way.
- **The seed** picks the game. The same teams and seed always give the same game, and it's
  the game the original plays with that seed. Leave it out and it is 12345.

What you see: the coin toss, then every play with the offense's and defense's calls
(`HB Trap vs 10 Blitz Man`), the result, the ball carrier and tackler, penalties and
scores, quarter by quarter, and the final score:

```text
Game 1: Dolphins at Bills, seed 12345
  [toss] The Dolphins call TAILS... It is HEADS Bills win the toss! and Elect to Receive

== Quarter 1 ==
  Kickoff... 45 yards. Returned 14 yards.
  HB Option Weak vs 10 Five Under
  Run... Gained 3 yards. Carried by #28, RB Greg Bell. Tackled by #51, LB Mark Brown.
  ...
Final: Dolphins 37, Bills 20
generator state 66BDA92F, 314520 clock reads
```

The last line is for checking against the original: the random-number generator's state
at the end, and how many times the game read its clock.

### Options

| Option | What it does |
| --- | --- |
| `--seed N` | The game's seed (default 12345). |
| `--games N` | Play N games in a row in one session, as the original does. |
| `--stats FILE` | Write the session's `STATS.LOG` (the box scores and player stats) to FILE. |
| `--all` | Print every line of text the game shows, not only the play-by-play. |
| `--game-dir PATH` | The game folder, if it isn't `game/` or `$NFL_GAME`. |

For example, two games with the stats file:

```sh
python3 tools/play.py Jets Broncos --seed 2990625620 --games 2 --stats STATS.LOG
```

To keep a game, send it to a file: `python3 tools/play.py Bills Dolphins > game.txt`.

## Run the tests (optional)

The tests check the port's pieces against values recorded from the original. To run them,
install the package with its test tools, ideally in a virtual environment:

```sh
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Some tests are skipped, each with its reason:

- Tests that need your game files are skipped unless `game/` (or `NFL_GAME`) is there.
- Tests that compare against captured runs of the original are skipped: those captures
  (`reference/`) aren't in the public release.
- Tests that run the original game's own code need the oracle (next section).
- Two tests that rebuild the oracle's patches from their assembly source need `nasm`.

## Check it against the original (advanced)

The oracle runs your `NFL.EXE` in a patched copy of the
[emu2](https://github.com/dmsc/emu2) DOS emulator, deterministically, so you can compare
its games with the Python port's. It needs Linux or macOS with git, a C compiler and
`make`.

```sh
# once: builds the emulator and the patched game into oracle/build
sh oracle/setup.sh                    # or NFL_GAME=/path/to/NFL sh oracle/setup.sh

# random seeds and teams, each played in Python and in the original, then compared
python3 tools/random_check.py --count 20 --jobs 2
```

`random_check.py` logs every seed (`runs/random/seeds.log`). If a game differs, it names
the first random draw made in a different place in the code and the play-by-play line it
came after. Options: `--games 2` plays two-game sessions, `--advanced` uses the Advanced
computer coaches. `--dosbox FOLDER` also writes each session as a folder to play in
DOSBox, and `--compare-dosbox FOLDER runs/random/python` compares DOSBox's results with
the Python port's.

To check that the oracle itself is deterministic on your machine, play its 10 reference
games twice and compare (`RESULT MATCH` means it is):

```sh
cd oracle
python3 runner.py jobs/reference.txt --out ../runs/a --color 0 --jobs 4
python3 runner.py jobs/reference.txt --out ../runs/b --color 0 --jobs 4
python3 cmp.py ../runs/a ../runs/b
```

More in [docs/oracle.md](docs/oracle.md).

## What's in the repository

```text
src/nflchallenge/   the Python port; data/ holds the game's built-in tables
tools/              play.py (play a game), random_check.py (compare with the original),
                    play_recorded.py (a game from the original's recorded kickoff state)
tests/              the tests and their recorded test data
oracle/             the deterministic emulator setup and its checking tools
docs/               how the original engine works and how the port was written
```

The reverse-engineering material (the decompiled `NFL.EXE` and its listings) isn't in this
public release. The documentation still names those files where they were used.

## Status

The port of 2.01 is complete. Whole sessions match the original, from the start-up and coin
toss through every game to `STATS.LOG`, with both the Normal and the Advanced computer
coaches. Graphics and the human-coached modes aren't ported: the target is
computer-vs-computer games with graphics off (`CONFIG.NFL` Color 0).

## License

MIT (see [LICENSE](LICENSE)) for this project's code and documentation. NFL Challenge, its
files and its data remain the property of their owners.

## Documentation

Start at [docs/README.md](docs/README.md). [docs/engine/overview.md](docs/engine/overview.md)
explains how the engine works; [docs/porting-rules.md](docs/porting-rules.md) and
[docs/engine/time-model.md](docs/engine/time-model.md) explain how the port was written.
