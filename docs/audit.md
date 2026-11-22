# Audit of the code map (batch 4)

Checks run over the whole code map, what they found, and what was changed. Every check can be re-run with the scripts in analysis/tools/ (listed at the end).

## SUMMARY

```text
Found and fixed
  1. Decompiler: register values carried across two or more jumps were dropped. Only the
     animation code (ov4 / ov5) actually lost values; game logic was unaffected, but return
     values on merged paths are now shown explicitly everywhere.
  2. Two "random" checks in the pass code never draw a random number: the original source
     wrote rand10000 without parentheses, so the game compares the function's address (8).
     Dump-off passes are always complete; the receiver search always takes the deeper
     receiver. The pseudo-C showed these as ordinary globals.
  3. Two RNG labels were wrong: 0FAC:072E (onside kick when NOT behind with more than 3
     minutes left, aggressive coach - not "ahead late") and 1A09:07F1 (the touchback rule
     for KICKOFF returns from the end zone - not punts). All 16 "likely" labels are now
     confirmed from the code (157 of 157 sure).
  4. play-execution.md described the pre-snap runoff wrongly (time-model.md had it right).
  5. The special-teams eligibility rule in lineups-injuries.md was too simple: it goes by the
     highest-numbered depth slot a player holds, so TE2 / TE3 / WR3 / nickel / dime backs
     are eligible.
  6. The Delay setting is used by the animation frame delay (Delay / 100 / 3 + 1), not
     only by key waits. Delay 299, 300 and 900 still gave the identical R01 game.
  7. "The clock read count decides the game time" was overstated: the game is mostly robust
     to clock speed and phase, but not completely (R10 diverges at double clock speed). The
     port must still copy every clock read; time-model.md now has the measurements.
  8. Function finder: 24 false function starts inside assembler routines merged back, one
     overlay entry reached only through the thunk table added (851 functions).
New for the port
  - With graphics on (CONFIG.NFL Color not 0, the shipped setting) the port must run the
    animations' control flow, because their random draws per frame depend on the random
    values and the play paths. The touchdown / banner animation (ov8) runs even with
    Color 0. The drawing itself is not needed (see time-model.md).
  - analysis/listings/executed.txt: the 619 functions that run in a game (546 with Color 0).
Confirmed, no change needed
  - All game code is reachable and decoded the same way by the lifter and by a recursive
    disassembly; the only data in code ranges are the switch tables the lifter decodes.
  - No game code calls through a pointer, passes a function address or stores one.
  - The program's only inputs: the BIOS tick (seed, once), DOS time (one routine,
    0AAB:0D38), the keyboard (BIOS int 16h, and the keyboard buffer head) and files.
    No timer or keyboard interrupt is hooked (only the DOS critical-error handler).
  - No random number is drawn at any site missing from analysis/listings/rng_sites.txt (120 games).
  - Every number quoted in the notes and RNG labels was found in the code it cites, and
    every name in analysis/listings/names.txt sits on a real function start or a used address.
  - Lineups: the rules in lineups-injuries.md reproduce the on-field lineup in memory on all
    1,246 plays checked; special teams units and depth charts match.
  - Injury return times follow the rules in lineups-injuries.md.
```

## 1. COVERAGE  (analysis/tools/coverage.py)

Recursive disassembly of every module from every function start, following jumps, near calls and both switch dispatchers' inline tables. Unreached bytes in game code: only the dead "mov sp,bp / pop bp / retf" the compiler puts after a return, two dead jumps and overlay padding. Unreached runtime pieces: the EXE entry stub (191F:02FB), C start-up, soft-float entries the game never calls, an int86 register helper. Indirect transfers: only in the runtime (exit vector 13F3:0A88, switch returns) and the overlay manager (191F:02C8). Relocations that are not far calls exist only in start-up, the overlay manager and the overlay table; DGROUP far pointers point to the runtime, except DS:40F6 / DS:410A (finding 2). Interrupts and ports (debug emulator, EMU2_IVTLOG): int 24h set by the overlay manager; one stray start-up write by print_at (150F) into the int 22h vector before the video segment is set (harmless). Ports: speaker 42h / 43h / 61h, CGA status 3DAh (retrace wait); none of the values read affect the game. All interrupt calls go through the runtime's int86 (13F3:0717); the full list: DOS 21h/2Ch time (0AAB:0D38), BIOS 1Ah tick (1553:00A3 seeding), 16h keyboard (1582, 158D, 1586, 1599, 15AC), 10h video (130A, 1537, 1548, 1550, 157C, 1593, 15B0, 15D1, 15D4).

## 2. DECOMPILER  (analysis/tools/patterns.py, analysis/tools/lift.py)

Instruction forms in game code: 172. Unusual ones (string instructions, loop, rotates, byte-register arithmetic, 32-bit carries, unsigned mul/div) occur almost only in the drawing primitives (ov6), assembler helpers and animation code. Liveness bug: fixed (finding 1). Example, ov4 1AAD:0772: "L5 = ax \* bx" with neither value known; now "bx = -1 / 1 / 0" and "ax = |L19|, capped at L25" before it. Return values: a function's return register is now tracked when any caller reads it (213 functions read AX, 54 also DX); e.g. tick_play_clock 0AAB:0905 now shows every path's result, which matters because select_loop compares it with -777. Checks after the fix: every RNG tag and every call is still present in game code; for all 621 game functions the set of globals written in the pseudo-C equals the set written by the machine code; floating-point operand order spot-checked against the disassembly. Legend completed in c/README_c.txt (signed bytes, unsigned compares, carry pairs, HI/LO, 16-bit arithmetic, truncating division).

## 3. NUMBERS IN THE NOTES  (analysis/tools/checknums.py)

Every line that names a function was checked: each number had to appear in that function (immediate, displacement, table value in memory, or float constant). Remaining items were checked by hand. Corrections: findings 3-6. Also confirmed: the menu tables (kickoff 6 / 10 / 12; 4th down 0 / 3 / 5; end of half 3 / 5 / 17 / 18 / 19), the penalty tables, the coach play-clock thresholds, the team-file clamps, all RNG label thresholds.

## 4. RUNTIME CHECKS  (debug emulator: analysis/tools/emu2-audit-debug.patch)

```text
New oracle options (debug build only, apply on top of the deterministic patch):
  EMU2_FARCALLS=<file>     count every far call (target, caller) -> call graph
  EMU2_DUMP_AT=+s:o[,...]  dump DGROUP each time execution reaches an address
  EMU2_DUMP_PREFIX, EMU2_DUMP_AT_MAX, EMU2_IVTLOG
RNG sweep: 40 new games (A01-A40, two games each, every team; traces, play-by-play,
STATS.LOG and the jobs file are in reference/color1/sweepA, so they can be re-run and compared
with cmp.py like ref1 / ref2): 114 sites seen, all in the static list. Never reached in
90 games: 14 sites - the coach-option logic (off by default), the credits screen, two pass
tie-breaks, a punt bounce and a short coffin-corner punt (labels checked statically).
Color 0: the per-play animation draws disappear; the field set-up (37 draws per game) and
the touchdown / banner animation remain.
Lineups and injuries: finding 5 and the confirmations above.
Clock: 383,120 reads in R01, same breakdown as before; perturbation tests in
time-model.md.
```

## 5. TOOLS ADDED

```text
coverage.py      recursive disassembly, gaps, indirect calls, near-call targets
patterns.py      instruction-form inventory, risky forms per function
executed.py      resolve EMU2_FARCALLS logs to functions (writes analysis/listings/executed.txt data)
callgraph.py     dynamic call graph: python3 callgraph.py 0AAB:0D38 run/farcalls.txt
globals_rw.py    direct DGROUP reads / writes per module
checknums.py     number check for the notes (uses a DGROUP dump, NFL_DUMP=...)
check_lineups.py lineup rules against EMU2_DUMP_AT dumps
```
