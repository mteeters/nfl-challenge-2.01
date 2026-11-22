# Time model - the game clock, the play clock and delays

## THE SHORT VERSION

The game clock and the 30-second play clock both run in real time while plays are being chosen, and every delay in the program is a loop that reads the time of day. In NFL_DET.EXE the time of day is a counter that advances 1/100 s each time it is read (seed patch, clock.asm). Game time between snaps is counted in whole DOS seconds: the play clock and the game clock each tick when they see the seconds value change.

```text
How sensitive is the game to the exact number of reads? Measured in the audit:
    R01, clock step 2/100 per read instead of 1        identical game
    R01, clock start shifted by 0.37 s or by 50 s       identical game
    R01, Delay 299, 300, 900 (animation delays grow)   identical game
    R01, clock step 3/100 per read                     identical random stream and
                                                       play-by-play; time of possession
                                                       23:37 -> 23:35
    R01-R10, clock step 2/100 per read                 9 identical; R10 diverges on the
                                                       first play of the 4th quarter
```

In R10 the computer coaches picked their plays once more in the original (three extra draws at 0CB9:1498 / 0FAC:136B) before the snap: how many times a coach re-decides during the selection loop depends on where the counter is when the quarter starts. So the game is mostly robust to the clock's speed and phase, but not always - the port must copy every clock read exactly, which is cheap and guarantees a match. A small slip shows up first as a time-of-possession difference or as extra coach draws at a quarter or half start.

```text
R01 (one game) reads the clock 383,120 times (re-measured in the audit with the call graph):
    caller (return address)   reads     what it is
    0AAB:0CCF from 0AAB:0CBC  305,044   timer_wait: the delay() loop          (130A:0755)
    0AAB:0965 from 0E39:05FB   53,911   tick_play_clock during play selection (0AAB:0905)
    0AAB:07BF from 0E39:0622   13,906   tick_game_clock during play selection (0AAB:0793)
    0AAB:0C73 from 130A:07D4    6,511   timer_start (one per delay() call)
    0AAB:0CCF from 1A6D:4FB7    3,537   timer_wait from the between-quarters screen (ov0)
    0AAB:08AE (several)           193   play-clock reset before each snap (0AAB:085A)
    others                         19
    (measured with emu2 EMU2_TRACE_AT=+0AAB:0D38)
```

## THE PIECES

```text
read_dos_time 0AAB:0D38   (patched in NFL_DET: counter clock, +1/100 s per read)
    stores hours DS:6701, minutes DS:670F, seconds DS:670B, hundredths DS:670D.
```

```text
delay(n) 130A:0755   n in tenths of a second
    opt_fast (DS:44B2) caps n at 3, opt_fast + opt_no_delay (DS:44B0) skips it; options
    DS:44AC / 44AE lengthen or shorten it by 25% / 60%.
    timer_start(n) reads the clock once; timer_wait() loops: key check (1582:0007), read the
    clock, subtract the tenths that passed (seconds*10 + hundredths/10, with a 600-tenth
    wrap at the minute) until n tenths are used up. With the counter clock a delay(n)
    costs about 10*n reads, the exact count depends on where the counter is.
```

```text
select_loop 0E39:057B   (play selection; used for both teams, human or computer)
    every pass of the loop: key check, tick_play_clock (one read), tick_game_clock (one
    read), then the computer coaches get a chance to decide (computer_ready 0E39:12F8 ->
    coach_think 0FAC:000F).
```

```text
tick_play_clock 0AAB:0905
    when the seconds value changes, play_clock DS:6715 goes down by 1 (it starts at 30 at
    0AAB:085A). At 0 it calls play_clock_expired 0AAB:0D8A (delay of game, penalty code
    25); the computer coaches always answer before that.
```

```text
tick_game_clock 0AAB:0793
    when clock_running is set and the seconds value changes, the game clock loses a second.
    So between snaps, while the clock is running, the game clock runs in step with the
    play clock.
```

```text
coach_think 0FAC:000F
    A computer coach does not answer at once while the play clock is running: depending on
    its state it waits until the play clock is down to 28 or 26 (offense) or 27 / 25
    (defense); 3 less with the coach option against a human. With opt_fast it answers at
    once. This is the computer "running the clock".
```

```text
run_play 010E:0000
    before the snap, while the clock is running, extra time runs off by play-clock rules:
    3 seconds when the play clock is still above 27; for a computer offense, whatever is
    left above 24, 13 or 4 on the play clock, by its clock mode (DS:421B/421D: 3 hurry-up,
    0 normal, 2 run the clock).
```

Measured play clock at the snap in R01: 25 on 145 snaps, 28 on 21, 30 on 14.

## WHAT THIS MEANS FOR THE PORT

- Keep one counter clock (hundredths) exactly like clock.asm, starting from 12:00:00.00 at program start (init.asm) and reset to it at every seeding, and advance it by one on every read.
- Reproduce every loop that reads it, with the same number of reads per pass. The loops are short and fully determined by the counter, so this is cheap in Python.
- Graphics mode (CONFIG.NFL Color not 0) runs the field and play animations (ov4 / ov5) and the touchdown / banner animations (ov8 - these run with Color 0 too). They draw random numbers (per frame) and call delay(); in R01 one field-animation routine (ov4 196D:123D) makes 4,405 of the delay() calls. The number of frames depends on the random values and the play's path data, so the port has to run the animations' control flow (frame loops, speeds, positions) without drawing. The drawing primitives (ov6) return nothing that is used and write no data the game reads.
- The CONFIG.NFL Delay value: DS:5168 = Delay / 100 at start-up. It sets the animation frame delay (Delay / 100 / 3 + 1 tenths, ov4 196D:123D, 196D:0492, 196D:0906), the "Another Game?" key wait, sound lengths (sound on only) and, only when option DS:41D5 is on, the pause after the play (010E:132E). Delay 0-299 give the same frame delay; 300 and more give longer delays, which in the R01 test did not change the game (see above).
