# EXE structure - root segments and overlays

Addresses are EXE-relative seg:off (segment 0 = start of the load image), the same numbering the oracle traces use. Overlays that share an address range are swapped in by the PLINK86 overlay manager, so an overlay address is only meaningful with its module. The overlay table (root segment 18B4) has 12 entries, ov0 to ov11. Batch 1 skipped entry 0 by mistake; it is a 27,904-byte code overlay (rosters, lineups, injuries). Root code calls overlay functions through 12-byte thunks in segment 18B4 (lcall 191F:02D1; dw overlay+1; jmp far target); the pseudo-C shows the real target.

```text
ROOT (always resident, 104,144 bytes): one segment per C source file
  0000    1 functions  main(): startup, data loading, the outer "another game" loop
  0031   24 functions  game flow: play_game (quarters, overtime toss, Another Game?), play_quarter (the play loop)
  010E   27 functions  run_play: calls the play, then reports it (play-by-play text, ball spot, first downs, scoring)
  046B    1 functions  tiny helper
  046C   34 functions  PLAY RESOLUTION ENGINE: resolve_play dispatcher, run and pass plays, penalties, fumbles, injuries, returns
  0A77    4 functions  CURVES.NFL sampler: rand10000, curve(id), interpolation, player ratings lookup
  0AAB   41 functions  game clock: clock display, clock_runoff, two-minute warning, DOS time (patched in NFL_DET)
  0B97    9 functions  field position / scoreboard helpers
  0BFF   24 functions  ball position (ball_on, line_to_gain, down) and the play-window text routine msg()
  0C5F   12 functions  scores by quarter and team accessors
  0CB9   24 functions  play selection: human menus and coach_pick_play (weighted random pick)
  0E39   31 functions  options, toggles, prompts, hurry-up flag
  0FAC   12 functions  computer coach strategy: coach_offense, coach_defense (situation tables)
  115C   13 functions  player/position helpers used when setting lineups
  120E   11 functions  roster, substitution and timeout menus
  1295    7 functions  playbook access: copy_play, play directory lookups
  12CA   11 functions  file helpers: team names, CONFIG/league files
  130A   40 functions  screen attributes, delays, sound effects (consume random numbers), random_n, round_d
  13F3-18B3  230 functions  C runtime library (soft float, printf/scanf, files, strings, long maths), RNG at 1553
  18B4   overlay table + 93 overlay call thunks;  191F  overlay manager
```

## OVERLAYS

```text
ov0   load 196D   27904 bytes   54 functions  segments 196D 1A6D
       team files and rosters: load_team, lineups and substitution, injuries window, roster screens
ov1   load 203D    4864 bytes    9 functions  segments 203D 208E 20C2
       data loaders: PBP.NFL, PLYB.NFL, PLS.NFL, CURVES.NFL
ov2   load 203D    7616 bytes   19 functions  segments 203D
       save / restore game
ov3   load 196D    4208 bytes   15 functions  segments 196D 197C
       options menu, credits screen
ov4   load 196D    8128 bytes   28 functions  segments 196D 1AAD
       field display (consumes random numbers)
ov5   load 1B69   23104 bytes    7 functions  segments 1B69 1BBC
       play animation (consumes random numbers every play)
ov6   load 1B69    7616 bytes   30 functions  segments 1B69 1C3B 1C8B 1CEF 1D02 1D0C 1D3C 1D3E
       graphics helpers (assembly)
ov7   load 196D   29248 bytes   63 functions  segments 196D 1A09 1C22 1D34 1DCA 1E02
       kicking game (punts, kickoffs, field goals, returns), penalty window, timeouts, game statistics screens, computer play evaluation
ov8   load 2091    6496 bytes   23 functions  segments 2091 20BF 20EA 216B 21FD
       touchdown animation (consumes random numbers)
ov9   load 2091   13392 bytes   15 functions  segments 2091
       STATS.LOG / AVGSTATS.LOG writer, individual statistics
ov10  load 196D   25536 bytes   32 functions  segments 196D 1F94
       setup: configuration, team selection, coin toss, restore game, league file
ov11  load 23D6   20816 bytes  DGROUP: initialised data, strings, tables (resident)
```
