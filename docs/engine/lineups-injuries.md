# Lineups, special teams and injuries

Pseudo-C: analysis/c/115C.c, analysis/c/120E.c, analysis/c/ov0.c. These draw no random numbers, but they decide which player's ratings each play uses, so the port needs them exactly.

## DEPTH CHART  (team + 0x2E1, 34 bytes: depth slot -> player index, 0xFF = empty)

```text
Filled from the STARTERS section of the team file: "<label> <number>" lines.
Labels (DS:43A0) and the slot they fill (DS:4434):
   0 LT    1 LG    2 C     3 RG    4 RT    5 TE    6 SE    7 FL    8 FB    9 HB   10 QB
  11 TE2  12 TE3  13 WR3  14 RE   15 RDT (also R/NT)  16 LDT (also L/NT)  17 LE
  18 ROLB 19 RILB (also RMLB)  20 LILB (also LMLB)  21 LOLB
  22 RCB  23 LCB  24 SS   25 FS   26 5c (nickel back)  27 10c (dime back)
  28 nose tackle (R/NT, L/NT)   29 middle linebacker (RMLB, LMLB)
  30 P    31 K    32 PR   33 KR (AR = kick returner as well)
A label can appear in both tables (R/NT -> 15 and 28 ...), so one player can hold two
depth slots. Position codes (player record +1, names DS:4300):
  0 OL  1 C  2 TE  3 WR  4 RB  5 QB  6 DL  7 LB  8 DB  9 P  10 K
```

```text
ON THE FIELD  set_lineup 115C:0072, called by resolve_play at the start of every play
  (checked in the audit: these rules reproduce the lineup in memory on all 1,246 plays of
  R01 and A01-A03, two games each; defensive formation 10 never occurred)
  Offense: lineup slots 0-10 = depth 0-10 (LT LG C RG RT TE SE FL FB HB QB).
    The offensive play's formation code (play_dir entry +6) swaps in extras:
      2: slot 9 = TE2      3: slot 9 = WR3      4: slots 6, 7 = TE2, TE3
  Defense: slots 0-10 = ROLB, RE, RILB, NT, LILB, LE, LOLB, RCB, LCB, SS, FS (depth 18, 14,
    19, 28, 20, 17, 21, 22-25: a 3-4 front).
    defensive formation codes: 6, 9, 10, 11 -> slots 2-4 = RDT, MLB, LDT (4-3 front);
    9 also slot 3 = LILB, slot 10 = RILB; 7, 8, 10, 11 -> slot 0 = nickel back;
    8, 11 -> slot 6 = dime back.
  Kicking plays use set_kick_lineup 115C:05A8 instead:
    punt, coffin punt, free kick (3, 8, 20): both teams' special teams units, slot 10 =
      punter (kicking team) and punt returner (receiving team)
    field goal, kickoff, onside, squib (5, 6, 10, 12): slot 10 = kicker and kick returner
    returns (4, 7, 9, 11, 13) keep the lineup from the kick
```

## SPECIAL TEAMS UNIT  pick_special_teams ov0 196D:097B  (DS:6B61, 10 players per team)

Eligibility: 120E:0424 returns the HIGHEST-numbered depth slot (0-29) a player holds; the player is left out when that slot is 0-10 (offensive starters), 14-25 (defensive starters) or 28-29 (NT / MLB), or when he holds any of P / K / PR / KR (30-33). Players whose highest slot is TE2, TE3, WR3, 5c or 10c (11-13, 26-27) stay eligible, even if they also start somewhere with a lower slot number. Then, in roster order: the first 5 eligible OL / C / DL fill slots 0-4; every later one with a higher block rating (+8) replaces the current weakest (first lowest found); then the same for 5 runners from the other positions by run rating (+6), slots 5-9. Checked: recomputed units equal DS:6B61 for both teams in R01.

## INJURIES

```text
resolve_play decides whether someone is hurt and the length (batch 2: 046C:0636 etc.).
after_play 010E:32C3 -> injury_sub 010E:3315 -> injury_apply ov0 1A6D:1675:
  injury_record ov0 1A6D:4B3C converts the length into a return time in game seconds
  (DS:85D9) and a category for the window:
    over 30, or over 10 in overtime -> out for the game (return time 5000)
    11-30 -> out for the half (back at 1800 s in the first half, 3600 s in the second)
    6-10  -> length in minutes from now; in the first half not past halftime ("Minor")
    1-5   -> same rule ("Shaken")
  The player leaves the depth chart and a replacement at the same position code is
  put in (1A6D:1B83); punters and kickers have special handling.
  The list holds up to 10 injured players per team (DS:8601 count, DS:85B1 player,
  DS:85D9 return time, DS:8605 position).
Return: the normal substitution check 120E:04A4 (every play without an injury) brings
  back every player whose return time has passed (ov0 1A6D:4681).
New game: reset_depth_chart ov0 1A6D:4E13 clears the injury list and restores the
  depth chart and special teams saved after loading.
```

## BETWEEN QUARTERS  between_quarters ov0 1A6D:500A

Shows the roster screen loop (select_loop again, so it reads the clock - see [time-model.md](time-model.md)) and continues once both computer teams are ready.
