# Engine overview - how a simulated game runs

Read with analysis/c/\*.c (pseudo-C for every function) and [analysis/listings/names.txt](../../analysis/listings/names.txt). Function names below are the working names from [analysis/listings/names.txt](../../analysis/listings/names.txt); addresses are EXE-relative.

```text
STARTUP  main 0000:0000
  ov10 196D:0000   read CONFIG.NFL, seed the RNG (196D:0033 -> 1553:00A3), select
                   teams, coin toss (2 draws: 196D:5DA5, 196D:5AC6)
  1553:00A3        seed the RNG again with the same seed (NFL_DET: from SEED.NFL), so
                   the game proper starts from the seed; see docs/port/3.1-rng.md
  ov4 196D:0075    field display setup: 37 draws (196D:009F), every start
  load data        PBP.NFL (animation), PLYB.NFL (playbook), PLS.NFL (menus, category
                   weights, strategy tables), CURVES.NFL, both team files (ov0 load_team)
  loop while another_game:  play_game 0031:000F
     Game 2 and later continue the same random stream (no reseed).
```

```text
GAME  play_game 0031:000F
  for quarter 1..4 (5 = overtime when tied; overtime toss 0031:0AD8):
     play_quarter 0031:07FD
  "Another Game (y/n)?": with two computer coaches it times out and answers yes.
```

## PLAY LOOP  play_quarter 0031:07FD   (while clock_left_sec() > 0, or situation == 4)

```text
0CB9:0008        play selection for both sides; computer coaches use coach_offense
                 0FAC:03ED / coach_defense 0FAC:0DB7 -> coach_pick_play 0CB9:13FD
                 (weighted random pick, site 0CB9:1498)
snd_crowd 130A:0980   crowd noise: 2 draws before every play, sound on or off
run_play 010E:0000    switch on play_call:
                       1 run, 2 pass -> 010E:03F9 / 010E:07A9 -> resolve_play(1|2)
                       kicks and returns -> ov7 1A09:xxxx -> resolve_play(3..20)
                      then the report: play-by-play text (msg 0BFF:04C5), ball spot,
                      first-down check (010E:3455), scoring, penalties window (ov7)
clock_runoff 0AAB:0A59  time between plays (site 0AAB:0A86)
```

## PLAY RESOLUTION  resolve_play 046C:0008 (kind, out x5) -> yards

```text
run   penalty_check_scrimmage, snap_mishap, run_play 046C:06F2 (blocking matchups,
      curve 1, tackler, out of bounds, run penalties, fumble_check), injury_check
pass  penalty_check_scrimmage, snap_mishap, pass_play 046C:19BC:
      protection (curve 3 per gap) -> pass-rush time -> sack / pressure / attempt
      pass_attempt (curve 2, completion / dump-off / incomplete / interception),
      receiver and tackler choice, pass penalties, fumble_check, injury_check
kicks ov7 1C22:xxxx (punt, returns, field goal, kickoff, onside, squib, free kick)
14/15 interception and fumble returns
Results come back through the per-play globals (data-structures.md, section 4).
```

## WHERE RANDOM NUMBERS ARE DRAWN  ([analysis/listings/rng_sites.txt](../../analysis/listings/rng_sites.txt) has all 157 call sites)

```text
Game logic:   046C (play resolution), ov7 1C22 (kicking game), 010E:3455 (measurement),
              0AAB (clock runoff), 0CB9 / 0FAC (computer coaches), 0031 (overtime toss).
Display only, but the Python port must make the same draws in the same order:
  - crowd noise and sound effects (130A) - every play, even with sound off
  - field display and play animation (ov4, ov5), goal-line animation spot (010E:1265)
  - touchdown animation (h_touchdown 1A09:0B9C -> ov8 20EA) and the fumble / interception /
    safety banner (1A09:0E2E, draw 1A09:0E6E) - both also with Color 0
  - coin toss screen (ov10)
```

## THINGS THAT CHANGE THE RANDOM STREAM WITHOUT CHANGING THE SEED

- CONFIG.NFL Color: graphics_on (DS:41A7) decides whether run_play calls the field animation (ov4 196D:00BE -> ov5), which draws several numbers per play. This is why the Color setting changed the game in the phase-1 tests.
- Option DS:44B2 opt_fast (in-game toggle): skips the touchdown and banner animations and their draws, shortens every delay, and makes the computer coaches answer at once.
- The clock: game time between snaps is counted in whole seconds of the (virtual) clock; the game is mostly but not completely robust to how many reads happen, so the port copies every read ([time-model.md](time-model.md)).
- Coach type (human / computer) and the computer coach option per team (DS:44A0 / 44A2, copied to DS:6B5D / 6B5F): several coach_defense / coach_offense draws only happen with non-default settings. The 14 sites never reached in the 90 oracle games are coach settings like these, very rare plays, or the credits screen.
- Number of games in the session: game 2 starts where game 1's stream ended. None of these depend on wall-clock time any more in NFL_DET.EXE.

## PORTING NOTES COLLECTED SO FAR

```text
- Every float variable is a 32-bit float and the arithmetic is the runtime's own soft-float
  (soft-float.md). Ratings, curves and blocking maths all go through it.
- curve 1 (Running) is adjusted at load time: all y values but the last minus 1.
- curve 8 (Field Goal) is a lookup by distance and draws no random number.
- Two random draws that never happen (a bug in the original source, found in the audit):
  the code says "x = rand10000;" without the parentheses, so the compiler stored the far
  address of rand10000 in the data segment (DS:40F6, DS:410A) and the game reads its offset
  word, which is always 8. No random number is drawn. Effects:
    dump_off 046C:4F71     8 < 8001, so a dump-off pass is always complete
    pass_target 046C:59E3  8 < 7001, so the receiver search always moves to the receiver
                           with the larger value at +0x0F (the intended 70% is 100%)
  The pseudo-C shows both as "8 /* (int)rand10000 ... */"; the port must use 8.
- The penalty table is indexed by code; batch 1 had the names shifted by one record
  (corrected in data-structures.md).
```
