# Data structures - files, team records, per-play globals, statistics

DS:xxxx = offset in DGROUP (segment 23D6; file offset 0x466C0 + xxxx for initialised data). Offsets at DS:5000 and above are mostly uninitialised (BSS) and are filled at run time. "checked" = value confirmed in a DGROUP dump taken at the end of game R01 (emu2 EMU2_DUMP), compared against that game's STATS.LOG and the team files.

## 1. FILES THE ENGINE READS

```text
CONFIG.NFL  (text; ov10 196D:2FF3: skip a line, fscanf "%s %d %d %d")
    Drive  Color  Delay  Special
    -> DS:514A drive string, DS:515E cfg_color, DS:5160 cfg_delay, DS:5162 cfg_special.
    (Corrected in step 3.4; 196D:51B0 is the selection screen's key handler.) Without the
    file: drive "b:", Color 0 on a monochrome display else 1, Delay 100, Special 0. File
    names are built after the drive string's first two characters (DS:514A+2).
    Color 0 turns graphics off (DS:41A7 graphics_on = 0); any other value turns it on.
    Graphics mode runs the field and play animations (ov4 / ov5 / ov8), which draw random
    numbers and call delay(), so Color changes the game.
    Delay (DS:5160): DS:5168 = Delay / 100 is computed at start-up. Used by: the key-wait
    loops ("Another Game?", ov4 0C8D, counted in polls, no clock reads); the animation frame
    delay, Delay / 100 / 3 + 1 tenths (ov4 196D:123D and 196D:0492 / 0906); sound lengths
    (130A:09DF, only with sound on); the pause after a play when option DS:41D5 is on
    (010E:132E). Audit result: R01 with Delay 100, 299, 300 and 900 (and 0 in phase 1) gave the identical
    RNG trace, statistics and play-by-play (Delay 300+ changes how many clock reads the
    animation makes, and the game is robust to that; see time-model.md).
```

```text
<TEAM>.NFL  (text team file; ov0 load_team 196D:0000)
    line 1 = title, then column headers (all digits in it = player count), a rule line,
    then one line per player, read with
      "%d %s %d'%d\" %d %d %d.%d %d %d %d %d %d %s %s %s %s"
       No. Pos Ft'In" Wt Yrs Spd(4.5) Run Rcv Blk Pass Kick  Name (up to 4 words)
    values are clamped: No 0-100, Ft 5-7, In 0-11, Wt 100-400, Yrs 1-30, Spd 4.0-7.9,
    ratings 50-99. Player count comes from the header ("Players: 49", 32-49).
    After the players: a "STARTERS" section, then lines "<position> <number>" that fill
    the position map (team+0x2E1), then two "%1s" lines: offense and defense coaching style
    letter (a = 1, c = 0, other = 2) -> DS:8499/849D (team 1), DS:849B/849F (team 2).
```

<TEAM>.ROS  roster listing for the screen (not used by the engine).

```text
league.nfl  (text; ov10 196D:3B11, the team selection screen)
    count; per team a full-name line and a short name (-> far pointers DS:B138[], DS:B1B8[]);
    then 6 "teams per column" numbers (DS:B29C) and 12 screen positions (DS:B284 / B290).
    The selection copies the chosen names to DS:83CF / 83DE (home: short, full) and
    DS:8400 / 840F (visitor) and frees the league strings. DS:83CB / 83FC coach type,
    DS:83CD / 83FE field direction (+1 / -1, the 'r' / 'l' key), DS:B134 / B136 league
    index of home / visitor.
```

```text
PBP.NFL  (binary; ov1 203D:0009): play-by-play / animation paths
    count; per record: flag byte, 11 (position, argument) byte pairs = the formation,
    11 paths (length n, then n + 3 + flag bytes), and without the flag a 12th path (n bytes).
    flag set   -> 0x42-byte records at DS:94D5 (11 x {word n, far ptr})
    flag clear -> 0x48-byte records at DS:87C0 (12 x {word n, far ptr})
    Distinct formations are stored once (22 bytes, far pointers DS:A23D[26] / DS:9468[16];
    more is a fatal error), each record's formation number in DS:A2A5[] / DS:94A8[].
```

```text
Menu screens B, C, D, E, F  (binary; ov3 196D:0000 via 130A:0AB0): rows, columns, screen.
    Window table DS:4157, 5 x 16 bytes: +0 position (initialised data), +2 columns,
    +4 rows, +8 far pointer to the window's DS text, +C far pointer to the screen.
```

```text
PLYB.NFL  (binary playbook; ov1 208E:000A). All values are single bytes (fgetc; the
"signed" reader 208E:0316 stores the same byte it reads):
    count (<= 97)
    per play:  id, b1, (skipped), b3, b4, name_len, name[name_len],
               8 header bytes (signed: values > 200 mean value - 256),
               1 skipped byte,
               11 x 4 assignment bytes (signed the same way)
    -> play_dir DS:7F3D (12 bytes each: id, b1, b4, b3, far name ptr)
    -> playbook DS:6B89 (52 bytes each: 8 header bytes + 11 x 4 assignment bytes)
    play_count DS:83C9 = 97 (checked)
```

```text
PLS.NFL  (text play lists; ov1 20C2:0004)
    first line contains the revision date; its 6 digits are rearranged to YYMMDD. A date after
    1985-08 sets DS:44A4 = 1, which loads two strategy tables at the end of the file
    (sections 99 and 100 -> DS:68FC, 45 x 7 bytes, and DS:6A37, 26 x 7 bytes) used by the
    computer coach. With the shipped file (04/03/86) the tables are loaded.
    Then menu windows:  "window entries assoc colour", followed by entries "play_id category".
      windows 10-14 = offense menus (DS:6793, 5 x 28 bytes), 20-23 = defense (DS:681F, 4 x 28)
    cat_weights DS:689D (24 bytes) = number of plays listed in each category; the computer
    coach picks categories with these weights (checked: 4 7 6 6 3 4 1 4 1 6 3 3 3 3 4 4 3 3 3).
    Play ids 101 and 106 (defense window) are stored in DS:6783/6785 and ids 114, 42, 31 in
    DS:6781, DS:864B, DS:678D; the engine tests for these specific plays.
    Menu records (28 bytes): +0 / +2 / +4 window position and size, +8 window, +A entries,
    +C associated window, +E colour, +10 screen save area, +14 far pointer to the play
    indexes, +18 far pointer to the categories. A category of 10 for play 42 becomes 9.
    The window list ends where fscanf "%d %d %d %d" fails ("Offense: 45"); the strategy
    tables follow (20C2:0602): "%*s %d" count, a header line, then lines of 7 numbers:
    play id, option, attack, M2M, blitz, protect, (recv, not stored) -> 7 bytes:
    play index, option / 10, option % 10 (adjusted, see port/3.4-loaders.md), attack, M2M,
    blitz, protect.
```

```text
CURVES.NFL  (text; ov1 20C2:0872). 20 curves in file order:
     0 Injury            5 Punt             10 Kick Return 1   15 Puntcc Return
     1 Running           6 Punt return      11 Kick Return 2   16 Kick onside
     2 Passing           7 Blocked punts    12 Kick Return 3   17 Kick squib
     3 Block time        8 Field Goal       13 Puntcc yardline 1   18 Int runback 3
     4 Scramble Run      9 Kickoff          14 Puntcc yardline 2   19 Int runback 4
    each curve: header line, "count flag", count lines "y x", a 999 terminator.
    -> DS:5E39 count[20], DS:5E61 flag[20] (1 = interpolate), DS:5E89 first index[20],
       DS:5EB1 y[] (yards / slot), DS:62C3 x[] (cumulative thresholds out of 10000)
    checked counts: 22 39 52 39 33 37 29 36 47 29 19 28 25 18 16 6 6 7 17 6
    checked flags:   0  1  0  0  0  1  1  0  0  0  1  1  1  1  1  1  1  1  0  1
    LOAD-TIME ADJUSTMENT: every y value of curve 1 (Running) except the last is decreased by 1
    after loading (20C2:0A3A). The Python loader must do the same.
```

```text
curve(id)  (0A77:0147):
  r = rand10000(), except id 8: r = yards_to_goal() + 17 (kick distance, no random draw)
  idx = first entry (in file order) whose x > r; if none, the last entry
  flag 0: return y[idx]
  flag 1: curve_interp (0A77:0225):
          if idx is the curve's first entry: return y[idx]
          dy = (float)(y[idx] - y[idx-1]);  dx = (float)(x[idx] - x[idx-1])
          f  = (float)((x[idx] - r) / dx)
          return y[idx] - (int)(f * dy)          (float32 temporaries, see soft-float.md)
```

## 2. TEAM STRUCTURE  (782 bytes; team1 DS:516A = home, team2 DS:5478 = visitor)

```text
+0x000  word  team number (index into the league / file name list)           checked
+0x002  49 x 15-byte player records
+0x2E1  34 bytes  position map: depth chart slot -> player index (0xFF = none)
+0x303  11 bytes  players on the field: lineup slot 0-10 -> player index      checked
```

```text
player record (15 bytes)                                     checked against BILLS.NFL
  +0  number          +1  position code       +2  height in inches
  +3  weight - 150    +4  years                +5  speed x 10 (4.8 -> 48)
  +6  run   +7 receive   +8 block   +9 pass   +10 kick
  +11 far pointer to the name string
```

```text
get_player_ratings(team far*, slot, out far*)  (0A77:0035)
  slot 0-21 (11-21 are taken modulo 11: the caller passes the defending team)
  out (8 words): weight-150 (unsigned), years, speed, run, receive, block, pass, kick
```

Lineup slots follow the play record's 11 assignments. In the kicking game slot 10 is the kicker/punter (ratings read with slot 10); in scrimmage plays slot 10 is the QB (ball_carrier == 10 means the QB has the ball).

## 3. PLAY RECORDS  (52 bytes; copied by copy_play 1295:0001)

```text
DS:8431 off_play   current offensive play          DS:8465 def_play   current defensive play
header (8 signed bytes)
  offense +0  run hole / direction (G_5CD0; runs measure blockers' distance from it,
              holes 0 and 8 are the outside and raise the out-of-bounds chance)
  offense +1..+6  three (value, slot) pairs that reassign players before a pass play
  offense +7  play variant (G_5CD6): 0 normal, 1 and 2 select the special run/pass
              handling (pass_type1 046C:5332, pass_type2 046C:550E, QB-run branches)
  defense +1..+4  two (value, slot) pairs read by the run play (L70 / L6E)
  defense +7  blitz level (G_5CD8): values above 3 add yards to completed passes
assignments: 11 x 4 bytes {target, arg1, arg2, kind}, one per lineup slot
  offense kind: 1 and 10 block, 5 pass route (arg1 depth, arg2 zone), 6 ball carrier on
                runs, 7 QB on passes, 8 and 9 backs that block or release
  defense kind: 3 line, 4 linebacker (run levels 0 and 1), 2 coverage (arg2 zone)
zone tables (22 zones): DS:3D9A remap inside the 15, DS:3DC6 depth level,
                        DS:3DF2 lateral position 0-100
```

## 4. PER-PLAY RESULT GLOBALS  (set by resolve_play 046C:0008)

```text
resolve_play(kind, out far* x5) dispatch on kind:
  1 run          2 pass           3 punt           4 punt return     5 field goal
  6 kickoff      7 kickoff return 8 coffin punt    9 coffin return  10 onside kick
 11 onside recovery  12 squib kick  13 squib return  14 interception return
 15 fumble return    20 free kick
It returns the yards (capped at 110) and writes play_kind, pass_result, snap_fumble,
penalty_code, turnover to the five out pointers.
```

```text
DS:5CBC play_kind      DS:5CBE pass_result     DS:5CC0 snap_fumble
DS:5CC2 penalty_code   DS:5CC4 turnover        DS:3D08 penalty_spot_yards
DS:3D24 play_tenths    time the play takes in TENTHS of a second (e.g. run 45 + |yards|,
                       punt 60, field goal 30, kickoff 50); do_snap runs it off as /10
DS:3D10 ball_carrier   DS:3D12 tackler   DS:3D14 recovered_by   (lineup slots, 11+ = defense)
DS:3D16 out_of_bounds  DS:3D18..3D1E injury (flag, slot, type, length)
DS:3D0A yards_to_goal at the snap
DS:3D22 pass depth, DS:3D26 pass-rush time, DS:3D28 catch depth, DS:3D2A yards
DS:5CDE receivers: 11 x 17-byte records {state, level, lateral, receive rating,
        float score, covered, defender, route depth}
DS:5D99 def_pos: 11 x 6-byte records {engaged, level, lateral}
```

## 5. GAME STATE

```text
DS:57EA quarter (5 = overtime)          checked     DS:57EC offense / DS:57EE defense (team 1 or 2)
DS:6719 clock_min, DS:6717 clock_sec     checked     DS:66FF clock_running
DS:6733 ball_on (absolute 0-100), DS:6731 line_to_gain, DS:672F down
DS:5BE0 / 5BE2 direction of team 1 / team 2 (+1 / -1)          checked
DS:5BDC / 5BDE timeouts left                                     checked
DS:4122 / 4124 score team 1 / team 2                             checked (14 / 38)
DS:6765 / 676F points by quarter, int[5]                         checked
DS:688F situation: 1 kickoff, 2 normal down, 3 fourth down, 4 and 5 untimed plays
        (the play loop keeps going at 0:00 while it is 4)
DS:83CB / 83FC coach type of team 1 / 2 (1 human, 2 computer)
DS:5CC8 hurry_up (two-minute mode, from 0E39:0109)
DS:3CA4 play_call for the current snap (switch in run_play 010E:0000)
```

## 6. RANDOM-DRAW TABLES (thresholds out of 10000)

```text
DS:3D2C pre-snap penalties  {threshold, code} x 8
    9780:0  9825:20  9831:21  9845:22  9884:23  9894:24  9907:43  10001:44
DS:3D4C kickoff             9749:0  10001:58
DS:3D58 run-play penalties  {threshold, code, spot mode} x 11
    9696:0  9900:11/0  9936:32/1  9958:12/2  9965:13/2  9972:17/0  9979:33/1
    9986:34/1  9993:35/1  10000:36/1  10001:91/0
    spot mode 0 = previous spot, 1 = end of the run, 2 = random_n(3) + 4
DS:3E1E pass-play penalties {threshold, code, spot mode} x 18 (normal);
DS:3E8A replaces the thresholds in hurry-up mode.
```

```text
PENALTY TABLE DS:4703 (43 records of 12 bytes: code, yards, flag, flag, far name)
The batch-1 notes had this table shifted by one record; the correct pairs are:
  11 Holding -10       12 Clipping -15       13 Illegal Block -15   14 Personal Foul -15
  15 Off. Pass Interference -10   16 Ineligible Receiver -10   17 Illegal Use of Hands -10
  18 Intentional Grounding (spot) 20 Illegal Motion -5  21 Illegal Formation -5
  22 Illegal Procedure -5  23 False Start -5  24 Offsides -5   25 Delay of Game -5
  31 Defensive Holding 5   32 Face Mask 1 5   33 Face Mask 2 15  34 Personal Foul 15
  35 Unsportsmanlike Conduct 15   36 Unnecessary Roughness 15   37 Roughing the Passer 15
  38 Illegal Contact 5  39 Illegal Chuck 5  40 Illegal Hands in Face 15
  41 Pass Interference (spot)   43 Encroachment 5   44 Offsides 5
  51 Ineligible Receiver -10   52 Holding -5   53 Face Mask 1 5   54 Face Mask 2 15
  55 Unnecessary Roughness 15  56 Interference with the Catcher 15
  57 Kick too Short -5   58 Kick Out of Bounds -5   60 Offsides -5
  71 Holding -10  72 Clipping -15  73 Illegal Block -15  74 Illegal Use of Hands -10
  75 Roughing the Kicker 15   76 Running into the Kicker 5   91 (combined, 0)
So: 58 Kick Out of Bounds comes from the kickoff roll (046C:055C); 57 Kick too Short is an
onside kick that does not go 10 yards (1C22:0FA8); 60 is kicking-team offsides on a
kickoff (1C22:0B5F).
```

## 7. STATISTICS  (batch 3; checked against the R01 dump and its STATS.LOG)

```text
DS:57C0 stats_team1 (home), DS:5796 stats_team2 (visitor), 21 words each:
  +00 first downs rushing   +02 first downs passing   +04 first downs by penalty
  +06 3rd-down attempts     +08 3rd-down conversions
  +0A rushes   +0C rushing yards   +0E pass attempts   +10 completions
  +12 interceptions thrown  +14 passing yards (before sacks)
  +16 sacks taken  +18 sack yards  +1A punts  +1C punt yards  +1E return yards
  +20 penalties  +22 penalty yards  +24 fumbles  +26 fumbles lost
  +28 time of possession in seconds
R01: Bills 3-11-1 first downs, 291 passing yards - 30 sack yards = 261 net, 1417 s =
23:37 possession, exactly as STATS.LOG prints them.
```

```text
Individual tables. Two sets; the first address is the set used when team 1 has the
ball, the second when team 2 has it (so sacks and interceptions in the first set
belong to team 2's defenders):
  rushers 12 x 7 bytes {number, position, attempts, yards (word), long, TDs}
          DS:5844 / 57F0, counts DS:3C7E / 3C7C
  passers 6 x 9 bytes {number, position, attempts, completions, yards (word), TDs,
          interceptions, long}    DS:58CE / 5898, counts DS:3C82 / 3C80
  receivers 20 x 7 (DS:5990 / 5904), sacks 12 x 3 (5A8C / 5AB0), interceptions 8 x 7
          (5A1C / 5A54), kick returns 6 x 7 (5AD4 / 5AFE), punt returns 6 x 7
          (5B28 / 5B52), kickers (5BAC / 5B7C); counts DS:3C84-3C9A
Counts are bytes in several places (attempts, long gain ...), so they wrap at 255
exactly as in the original.
```

## 8. DEPTH CHART AND LINEUPS  (batch 3; see [lineups-injuries.md](lineups-injuries.md))

team + 0x2E1: 34 depth slots (labels and numbers in [lineups-injuries.md](lineups-injuries.md)). The loaded chart is saved at DS:8559 (2 x 44 bytes: 34 depth slots + 10 special-teams players) and restored for every new game. Checked: the saved R01 chart matches the STARTERS section of BILLS.NFL slot for slot, and the special-teams units computed from the rules in [lineups-injuries.md](lineups-injuries.md) match DS:6B61 for both teams. The labels "5c" and "10c" have their second character changed to 0x9B (the cp437 cent sign) at start-up (115C:0AF7), so team files must contain the 0x9B byte there.
