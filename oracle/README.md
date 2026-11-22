# oracle

Runs the original game deterministically. Full guide: [../docs/oracle.md](../docs/oracle.md).

```sh
NFL_GAME=/path/to/NFL sh setup.sh          # once: builds build/emu2 and build/NFL_DET.EXE
python3 runner.py jobs/reference.txt --out ../runs/c0 --color 0
python3 cmp.py ../reference/color0/R ../runs/c0
```

| Path | |
|---|---|
| `setup.sh` | clone + patch + build emu2, patch your NFL.EXE into NFL_DET.EXE (`--debug` adds the audit options) |
| `runner.py`, `cmp.py`, `pbp.py` | run games, compare runs, build the play-by-play |
| `seedpatch/` | `seed.asm`, `init.asm`, `clock.asm`, assembled `.bin`, `make_patch.py` |
| `emu2/` | `BASE_COMMIT`, `emu2-nfl-deterministic.patch`, `emu2-audit-debug.patch` |
| `jobs/` | `reference.txt` (R01-R10), `sweepA.txt` (A01-A40) |
| `build/` | build output (git-ignored) |
