# Play selection and the computer coaches

Pseudo-C: analysis/c/0CB9.c, analysis/c/0FAC.c, analysis/c/0E39.c.

## SELECTING A PLAY  select_plays 0CB9:0008   (once per snap, from play_quarter)

```text
By situation (DS:688F):
  1 kickoff     menu 0: kickoff / onside / squib (play_call 6, 10, 12)
  2 normal      both teams pick offensive and defensive plays (0CB9:0441)
  3 4th down    menu 3: go for it (back to situation 2), punt or field goal
  4 after a TD  play_call 21, extra point (there is no two-point try)
  5 after a safety  play_call 20, free kick
Each choice goes through select_loop 0E39:057B (time-model.md), which keeps polling
until a human presses a key or computer_ready 0E39:12F8 reports a computer decision.
play_call (DS:5BE4 -> DS:3CA4) comes from the menu tables at DS:4157.
```

## COMPUTER COACH  coach_think 0FAC:000F (team)

```text
Fills the situation variables, then calls coach_offense / coach_defense once per snap
(the first time it is asked) and answers when the play clock allows (time-model.md):
   DS:42F8 / 42FE  own and opponent score     DS:6B3B / 6B3D  own / opponent timeouts
   DS:6B45 yards to goal     DS:6B47 yards to gain     DS:6B4B down (0-2, 4th as 3rd)
   DS:6B49 distance class 0-3 from the table DS:42E7 (short / medium / long / very long
           per down)
   DS:6B4D seconds left in the game (0AAB:0A2B: 3600 - elapsed, 4500 - elapsed in
           overtime)
   DS:6B4F seconds left in the half      DS:6B51 play clock     DS:6B41 clock running
   DS:6B3F end_of_half 0FAC:1710: under 10 s left in the half, or under 24 s with the
           clock running and no hurry-up -> special end-of-half plays
   DS:6B53 coaching style from the team file (DS:8499..849F), DS:6B59 / 6B5B clock mode
   DS:6B5D / 6B5F coach option (DS:44A0 / 44A2): enables the extra overrides and the
           ov7 play evaluation
```

```text
clock_mode_offense 0FAC:1472 / clock_mode_defense 0FAC:1546 (DS:421B / 421D)
   2 "run the clock" when ahead (by 15+ at any time, smaller leads late in the game),
   3 "hurry up" when behind late or near the end of a half, else 0.
   Used for the play-clock wait, the pre-snap runoff and the hurry-up flag (0E39:0109).
```

```text
coach_offense 0FAC:03ED
   kickoff (situation 1): normal kick; onside when behind in the last 3 minutes with
     the hurry-up clock mode (40%, 0FAC:0755), or as a surprise (4%, 0FAC:072E) when not
     behind with more than 3 minutes left and an aggressive coach
   4th down (situation 3): punt / field goal / go for it from the field-goal chance
     (curve 8, which draws no random number), the score, the clock and the distance;
     one random roll: 4th and 1 or less inside the opponent 50, not a conservative
     coach, normal clock mode: 50% go for it instead of punting (0FAC:081D)
   normal downs: end-of-half special categories (20-23), timeouts,
     then a category list from DS:421F (rows by style, distance class and down,
     table DS:4283), with situational overrides (0FAC:0B17 random draw)
   -> coach_pick_play 0CB9:13FD: weighted random choice of category (weights =
     cat_weights, the count of plays per category in PLS.NFL) and of the play in it
coach_defense 0FAC:0DB7
   same idea with the defensive tables DS:42A7 / 42CF; overrides for goal line, long
   yardage and the scouting counters (most of those draws need the coach option).
   Two draws happen without it: a balanced coach plays the snap as conservative or
   aggressive 50/50 (0FAC:1123), and when no category is chosen yet one roll is always
   made (0FAC:136B: on 2nd / 3rd and short an aggressive coach uses row 0 two times in 3)
```

```text
scout_update 0FAC:1768   (called by run_play before every run or pass)
   The computer keeps per-team tendency counters (DS:6AF1 / 6B12, values 0-8) built
   from the plays the opponent calls, using the strategy tables loaded from PLS.NFL
   (DS:68FC / 6A37). They feed coach_threshold 0FAC:0D45, which turns them into
   thresholds for the overrides. So the computer's choices depend on everything both
   teams called earlier in the game.
```

Human coaches are not part of the simulation target; their path is the same loop waiting for keys.
