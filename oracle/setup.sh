#!/bin/sh
# Build the oracle: the deterministic emu2 emulator and NFL_DET.EXE.
#   NFL_GAME=/path/to/your/NFL/folder sh oracle/setup.sh
# NFL_GAME must hold the original game files (NFL.EXE 2.01, md5 f5f17462baf4cfe1f5d5bf15be14ae7a).
# Default: ./game next to oracle/ (a folder or a link; it is git-ignored).
# Needs git, a C compiler and make. Everything is built in oracle/build (git-ignored).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
GAME=${NFL_GAME:-$ROOT/game}
BUILD=$HERE/build
mkdir -p "$BUILD"

if [ ! -f "$GAME/NFL.EXE" ]; then
    echo "NFL.EXE not found in $GAME - set NFL_GAME to your game folder" >&2
    exit 1
fi

# 1. emu2 at the tested commit + the deterministic patch
if [ ! -d "$BUILD/emu2-src" ]; then
    git clone https://github.com/dmsc/emu2 "$BUILD/emu2-src"
fi
cd "$BUILD/emu2-src"
git checkout -q "$(cat "$HERE/emu2/BASE_COMMIT")"
git checkout -q -- .
git clean -qfd
git apply "$HERE/emu2/emu2-nfl-deterministic.patch"
if [ "$1" = "--debug" ]; then
    patch -p1 -s < "$HERE/emu2/emu2-audit-debug.patch"   # call graph / memory dump options
fi
make -s
cp emu2 "$BUILD/emu2"
cd "$ROOT"

# 2. NFL_DET.EXE (seed file + virtual clock) from your NFL.EXE
python3 "$HERE/seedpatch/make_patch.py" "$GAME/NFL.EXE" "$BUILD/NFL_DET.EXE" seed clock init

# 3. SFH.COM: harness that runs the game's own soft-float routines (tests/test_softfloat.py)
python3 "$HERE/softfloat/build.py" "$GAME/NFL.EXE" "$BUILD/SFH.COM"

# 4. CRTH.EXE: harness that runs the game's own C-runtime file reading and scanf (tests/test_crt.py)
python3 "$HERE/crt/build.py" "$GAME/NFL.EXE" "$BUILD/CRTH.EXE"

echo "oracle ready: $BUILD/emu2, $BUILD/NFL_DET.EXE (expected md5 3f73721fe7c9c9a7074d9ede3fb8c90d), $BUILD/SFH.COM, $BUILD/CRTH.EXE"
