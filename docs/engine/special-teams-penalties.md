# Special teams, scoring, penalties and timeouts (overlay 7)

Pseudo-C: analysis/c/ov7.c. The kick resolution itself (1C22) was covered in batch 2; this batch reads the handlers around it.

## PLAY HANDLERS (called from run_play's switch on play_call)

```text
h_punt 1A09:0001          yards_to_goal > 55: normal punt (kinds 3 then 4), else
                          coffin-corner punt (kinds 8 then 9); then h_punt_play
h_punt_play 1A09:004F     do_snap(kick); blocked punt (pass_result 6): "Block!", gain or
                          loss, recovery; otherwise "<n> yards", punt stats (DS:3CC8/3CCA),
                          change of possession (0B97:027B), do_snap(return kind):
                          8 return ("Returned ..." / "Muffed catch," under -3),
                          9 fair catch, 10 down ball / bounce, anything else (11) out
                          of bounds.
                          Then fumble loop, touchback / touchdown / safety, penalty.
h_field_goal 1A09:040A    do_snap(5); kind 12 = good: 3 points, kickoff next (situation 1);
                          misses 7 wide left, 8 wide right, 9 short, else blocked; the
                          defense takes over at the spot, or touchback beyond its 20.
h_kickoff 1A09:05A7       kinds 6/7 -> h_kick_play
h_onside 1A09:05DC        kinds 10/11      h_squib 1A09:0611   kinds 12/13
h_free_kick 1A09:0646     after a safety: ball on the 20, kinds 20/7
h_kick_play 1A09:069F     do_snap(kick), change of possession, do_snap(return), text,
                          kick return from the end zone (RNG 1A09:07F1: back past the
                          20 = return, 16-20 = 50% return, else touchback), fumbles,
                          scoring, penalty
h_kneel 1A09:09A1         play 17: "Run, QB downs ball," -1 yard (0 when the ball is on
                          the offense's own 1), 10 s off the clock
h_spike 1A09:0A50         play 18: "Pass, thrown away, Incomplete", clock stops
h_safety 1A09:0DB9        2 points, "SAFETY" banner, situation 5 (free kick next)
extra_point 1A09:0AA8     play 21: rand10000 < 9801 good / < 9901 wide / blocked
h_touchdown 1A09:0B9C     6 points, touchdown animation (ov8) unless opt_fast, situation 4
h_score 1A09:0C7C         field goal / extra point animation (ov8) and points
banner 1A09:0E2E          "FUMBLE" / "INTERCEPTION" / "SAFETY" banner; draws random_n(11)
                          for the animation unless opt_fast
```

## PENALTIES

```text
penalty 1A09:0F28 is called after every play whose penalty code (DS:3CBC) is not 0.
  1. Works out the spot of the foul (DS:5C2A): normally the previous spot plus the spot
     yards from resolve_play; clipping / illegal block (12, 13) on kickoff-type plays and
     return fouls (71-74) use the shorter of the run or return yards and the spot yards.
     A spot outside the field cancels the penalty.
  2. Finds the code in the penalty table DS:4703 (unknown codes are ignored), plays the
     whistle (130A:0915, 2 random draws), and calls penalty_window 1A09:1334.
  3. penalty_window: yardage = table yards, but never more than half the distance to the
     goal line; shows the window, two delay(20) pauses.
  4. penalty_accept 1A09:1A57: automatic penalties (penalty_automatic 1A09:1D5B: 20-25,
     43, 44, 57, 58 and above 90) are always enforced. Otherwise the non-offending team
     decides (penalty_chooser 1A09:1DD7: codes under 30 and 50-69 -> the defense,
     30-49 and 70-89 -> the offense). A computer coach follows fixed rules (decline
     when the play already gained more, when it scored or changed possession, on
     4th-down situations ...); a human answers Y/N.
  5. Accepted: the pre-snap state is restored (restore_pre_snap 1A09:1E5A), possession is
     switched back for kick-return fouls, penalty_enforce 1A09:194D moves the ball and
     decides first down (flag yards 1 = automatic first down, -1 = loss of down), the
     team's penalty count and yards are added to its statistics.
delay_of_game 1A09:1E2D: code 25 when the play clock runs out.
```

## TIMEOUTS  (1DCA)

timeout 1DCA:0024 (sign of the argument picks offense / defense): no timeouts left -> message; otherwise the team loses one, the clock stops and the play clock resets. With option DS:41D5 on it also shows "Timeout" and waits (a key with a human coach in the game, delay(30) with two computer coaches). The computer coach calls timeouts from coach_offense / coach_defense near the end of a half (0FAC, through ov7 1DCA:0024 with 2 / -2).

## OTHER PARTS OF OV7

```text
196D:0000 / 081D   computer play evaluation used when the coach option is on
                   (DS:6B5D / 6B5F > 0); two random draws, not reached in the oracle games
1D34:xxxx          result editor (debug flag DS:41CB); lets a user change every result of
                   a play; never active in normal play
1E02:xxxx          game statistics screens (team totals, rushers, passers, receivers,
                   interceptions, sacks, returns, kicking)
1A09:1EBF / 2033   "Undo" of the last play (restores the pre-snap copy)
```
