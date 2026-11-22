# Running a snap and reporting it (segment 010E)

Pseudo-C: analysis/c/010E.c. Names are the working names in [analysis/listings/names.txt](../../analysis/listings/names.txt).

```text
run_play 010E:0000   (called once per snap from play_quarter)
  - Pre-snap runoff: for a normal down (situation 2) with the clock running, time runs
    off before the snap (run_clock 0AAB:0AF7): 3 seconds when the play clock is above 27;
    for a computer offense instead the play clock minus 24, 13 or 4 when it is above that,
    by its clock mode (DS:421B / 421D: 3 hurry-up -> 24, 0 normal -> 13, 2 run the
    clock -> 4). See time-model.md.
  - Saves the "before the snap" picture used by the statistics (quarter, situation, play
    call, offense, defense, direction, ball_on, line_to_gain, down, clock) in DS:5BE8-5C04.
  - Clears the per-play stat flags DS:3CC0-3CF4 and the per-play player slots DS:5C42-5C54.
  - Dispatches on play_call (DS:3CA4):
        1 run -> report_run 010E:03F9        2 pass -> report_pass 010E:07A9
        3 punt, 5 field goal, 6 kickoff, 10 onside, 12 squib, 17-21 other kicks and
        conversions -> ov7 1A09:xxxx handlers (special-teams-penalties.md)
  - Afterwards: three key polls (0E39:094B handles pause / option keys), the statistics
    update stats_update 010E:19DA and the injury / substitution step after_play 010E:32C3.
    When G_41C1 is set (replayed / special state) it calls ov7 1A09:2033 instead.
```

```text
do_snap 010E:1749 (kind)
  Calls resolve_play(kind) and copies its outputs:
     DS:3CB0 play_kind   DS:3CAE pass_result   DS:3CB4 snap_fumble
     DS:3CB2 penalty_code   DS:3CB6 turnover
  then the result getters in 046C (5FDF injury, 6008 penalty spot, 5FBA players,
  601D times) into DS:5C56-5C6A. If the debug/edit flag DS:41CB is set, ov7 1D34 lets the
  user edit every result (not used in simulation).
  Clock: play_seconds (DS:3D24) is in TENTHS of a second; do_snap runs it off with
  0AAB:0AF7(play_seconds / 10) except on kickoffs: a kickoff, onside or squib kick inside
  the last two minutes of the half (quarter 2 or 4+) takes no time. On kickoffs the time
  is added to DS:5C24 instead.
```

```text
report_run 010E:03F9  /  report_pass 010E:07A9
  copy_play() the two chosen plays into off_play / def_play (the defensive play index is
  G_677B for runs and G_677B + 1 for passes), get their names, call do_snap(1 or 2), then
  goal_line_cross() to decide touchdown / safety / touchback flags (DS:5C32, 5C34, 5C36).
  Then, in this order: play-by-play text ("Run...", "Fumble on handoff," ...), the field
  animation (only when graphics_on and DS:5C78), player names ("Carried by #..." when the
  names option DS:41C5 is on), the stat flags for the play, fumble handling
  (report_fumble 010E:0FA7), animation pause 010E:132E (graphics only), then touchdown /
  safety / penalty / first-down handling:
     touchdown  -> ov7 1A09:0B9C      safety -> ov7 1A09:0DB9
     penalty    -> ov7 1A09:0F28 (penalty window and enforcement)
     touchback  -> touchback 010E:3591 (ball on the 20, first down)
     otherwise  -> next_down 010E:341D (down++, first_down_check) or, after a change of
                   possession, 0BFF:0001 (first down for the new offense); then 0CB9:139A.
  Interceptions: report_pass calls do_snap(14) for the return after "Interception!".
```

```text
report_fumble 010E:0FA7
  Loops: "Fumble," -> recovery text -> do_snap(15) (fumble return) -> goal line check.
  The loop repeats while the recovering side fumbles again, at most twice more.
  Ends with "Turnover!" and the FUMBLE banner (1A09:0E2E) when possession changed.
```

```text
goal_line_cross 010E:1265 (yards, *td, *safety)
  ball position after the gain (DS:5CB8 = 100 - yards_to_goal + yards):
    > 100: touchdown, display yards = yards to the goal, animation spot + random_n(4)+2
    < 0:   safety, same on the other side
  DS:5C26 = yards credited, DS:5C28 = where the animation ends.
```

```text
first_down_check 010E:342F
  Sets situation = 2; first down when yards_to_gain < 0, or == 0 and rand10000 < 7001 and
  the play gained yards (DS:5C3A > 0). On 4th down sets situation = 3 and prints
  "Fourth down, N to go."; past 4th down: turnover on downs (0B97:027B).
```

```text
stats_update 010E:19DA
  Adds the play's flags to the team statistics (stats_team1/2, 42 bytes each, layout in
  data-structures.md section 7), then individual_stats 010E:1ED6 adds them to the
  per-player tables (rushers, passers, receivers, sacks, interceptions, kick and punt
  returns, kickers). Penalty yards are handled separately (DS:3CCE / 3CD0). Yardage for
  a play with an accepted penalty is limited by clip_yards 010E:1E8F.
```

```text
after_play 010E:32C3
  If the play ended in a touchdown or safety, or less than 3 seconds remain, nothing.
  Otherwise, an injury on the play (DS:5C6E) goes to injury_sub 010E:3315 (ov0 injury
  window, substitution 120E:000C, ov0 1A6D:1675 / 432B); without an injury the normal
  substitution check 120E:04A4 runs.
```

```text
Smaller helpers
  010E:132E  animation pause (graphics only): delay, redraw, key poll
  010E:13C7  redraw the score / clock area        010E:13E7  "<offense play> vs <defense play>"
  010E:1427  "Tackled by #.." / "Pushed out of bounds by #.." text
  010E:150B  "Recovered by the <team>."           010E:1535  "Gained / Lost / No Gain" + yards
  010E:1587  "<n> yardline."                      010E:15C1  "<n> yards." / "1 yard."
  010E:1613  look up a lineup slot's player number, position and name for the text
  010E:3215  lineup slot -> player number and position
  010E:33E8  delay length for the snap (2 or 4)   010E:3558  copy the five result codes out
  010E:3591  touchback: ball on the 20, first down, situation 2
```
