"""Field position helpers: which way a team is going and how far it is to the goal line and
to the first-down marker (root 0031 / 0BFF).

    team_dir      0031:0D16   +1 / -1: the direction team 1 / team 2 moves (DS:5BE0 / 5BE2)
    yards_to_goal 0BFF:00E1   yards between the ball and the goal line the offense attacks
    yards_to_gain 0BFF:010C   yards to the first-down marker

All values are 16-bit ints (the game's int arithmetic).
"""
from .rng import to_int16

OFFENSE = 0x57EC               # team number (1 / 2) with the ball
DIR_TEAM1, DIR_TEAM2 = 0x5BE0, 0x5BE2
BALL_ON = 0x6733               # absolute yard line 0-100
LINE_TO_GAIN = 0x6731
DOWN = 0x672F


def team_dir(mem, team):
    """0031:0D16: team 1's direction for 1, team 2's for anything else."""
    return mem.sw(DIR_TEAM1 if team == 1 else DIR_TEAM2)


def yards_to_goal(mem):
    """0BFF:00E1: 100 - ball_on when the offense moves in direction +1, else ball_on."""
    if team_dir(mem, mem.sw(OFFENSE)) == 1:
        return to_int16(100 - mem.sw(BALL_ON))
    return mem.sw(BALL_ON)


def yards_to_gain(mem):
    """0BFF:010C: 10 - (ball_on - line_to_gain) * direction (16-bit)."""
    d = team_dir(mem, mem.sw(OFFENSE))
    return to_int16(10 - to_int16((mem.sw(BALL_ON) - mem.sw(LINE_TO_GAIN)) * d))
