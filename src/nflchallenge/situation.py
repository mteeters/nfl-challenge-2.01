"""The game situation the play engine asks about: time left, the hurry-up offense and the
end of a half (roots 0AAB, 0E39, 0FAC).

    game_elapsed_sec  0AAB:0A08   quarter x 900 - clock (seconds; the end of the current quarter
                                  counted from the start of the game, minus the clock)
    time_left         0AAB:0A2B   seconds left in the game (overtime: in the overtime period)
    clock_running     0AAB:05E7   DS:66FF
    clock_mode        0FAC:15C9   the offense's clock strategy (0 normal, 2 run it, 3 hurry)
    hurry_up          0E39:0109   1 if the offense is in its hurry-up offense
    end_of_half       0FAC:1710   1 in the last seconds of a half (no time for a normal play)
"""
from .rng import to_int16

QUARTER = 0x57EA
OFFENSE = 0x57EC
CLOCK_MIN, CLOCK_SEC = 0x6719, 0x6717
CLOCK_RUNNING = 0x66FF
CLOCK_MODE_TEAM1, CLOCK_MODE_TEAM2 = 0x421B, 0x421D
COACH_TEAM1, COACH_TEAM2 = 0x83CB, 0x83FC
HURRY_TEAM1, HURRY_TEAM2 = 0x4213, 0x4215     # the human coach's hurry-up switch per team


def game_elapsed_sec(mem):
    """0AAB:0A08."""
    return to_int16(mem.sw(QUARTER) * 0x384 - to_int16(mem.sw(CLOCK_MIN) * 0x3C + mem.sw(CLOCK_SEC)))


def time_left(mem):
    """0AAB:0A2B: 3600 - elapsed in regulation, 4500 - elapsed in overtime (quarter 5)."""
    t = game_elapsed_sec(mem)
    if mem.sw(QUARTER) >= 5:
        return to_int16(0x1194 - t)
    return to_int16(0xE10 - t)


def clock_running(mem):
    """0AAB:05E7."""
    return mem.sw(CLOCK_RUNNING)


def clock_mode(mem):
    """0FAC:15C9: team 1's clock mode when team 1 has the ball, else team 2's."""
    return mem.sw(CLOCK_MODE_TEAM1 if mem.sw(OFFENSE) == 1 else CLOCK_MODE_TEAM2)


def hurry_up(mem):
    """0E39:0109: a human coach's own switch (coach type 1), else 1 when the offense's
    clock mode is 3. The original then draws the hurry-up indicator on the screen
    (0C5F:04F2), which the port leaves out."""
    off = mem.sw(OFFENSE)
    if off == 1 and mem.sw(COACH_TEAM1) == 1:
        return mem.sw(HURRY_TEAM1)
    if off == 2 and mem.sw(COACH_TEAM2) == 1:
        return mem.sw(HURRY_TEAM2)
    return 1 if clock_mode(mem) == 3 else 0


def end_of_half(mem):
    """0FAC:1710: 1 with under 10 seconds left in the half, or under 24 with the clock
    running and the offense not in its hurry-up."""
    t = time_left(mem)
    if mem.sw(QUARTER) < 3:
        t = to_int16(t - 0x708)
    if t < 0xA:
        return 1
    if clock_running(mem) != 0 and t < 0x18 and hurry_up(mem) == 0:
        return 1
    return 0
