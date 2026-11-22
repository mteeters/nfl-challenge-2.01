"""The eleven players on the field for a play (roots 0031, 115C, 1295).

Each team record (DS:516A team 1, DS:5478 team 2) holds a depth chart at +0x2E1 (player
indexes by depth-chart position) and the lineup at +0x303: the player index in each of the
eleven slots of the play. Slots 0-10 are the offense's positions in the play record; the
plays address the defense's slots as 11-21.

    team_ptr         0031:0C9E   DS:team1 for team 1, else DS:team2
    formation        1295:0287   the formation type of a playbook entry (play_dir + 6)
    set_lineup       115C:0072   both lineups for a play
    set_kick_lineup  115C:05A8   the kicking-game lineups (1 if the play is a kick)
    special_teams    115C:06DC   slots 0-9 from the special-teams list
"""
from .loaders import PLAY_COUNT, PLAY_DIR, TEAM1, TEAM2

OFFENSE, DEFENSE = 0x57EC, 0x57EE
OFF_PLAY_INDEX, DEF_PLAY_INDEX = 0x6779, 0x677B
SPECIAL_TEAMS = 0x6B61          # 2 x 10 words: player indexes for team 1, team 2
DEPTH = 0x2E1                   # depth chart in the team record
LINEUP = 0x303                  # lineup in the team record

# defensive slot -> depth-chart position (base defense)
DEF_BASE = (0x12, 0xE, 0x13, 0x1C, 0x14, 0x11, 0x15, 0x16, 0x17, 0x18, 0x19)


def team_ptr(team):
    """0031:0C9E."""
    return TEAM1 if team == 1 else TEAM2


def formation(mem, index):
    """1295:0287: word 6 of the play-directory entry, 0 for an index outside the playbook."""
    if index < 0 or index >= mem.sw(PLAY_COUNT):
        return 0
    return mem.sw(PLAY_DIR + index * 0xC + 6)


def _copy(mem, team, slot, depth):
    mem.set_b(team + LINEUP + slot, mem.ub(team + DEPTH + depth))


def special_teams(mem, team):
    """115C:06DC: slots 0-9 = the low bytes of the team's ten special-teams words."""
    k = 0 if team == TEAM1 else 1
    for i in range(0xA):
        mem.set_b(team + LINEUP + i, mem.uw(SPECIAL_TEAMS + k * 0x14 + i * 2))


def set_kick_lineup(mem, kind, off, dfn):
    """115C:05A8. Punts, coffin-corner punts and free kicks (3, 8, 20): special teams with
    the punter (depth 0x1E) and the returner (0x20) in slot 10; field goals, kickoffs,
    onside and squib kicks (5, 6, 10, 12): the kicker (0x1F) and the returner (0x21).
    Returns (4, 7, 9, 11, 13) keep the lineup of the kick. 0 for anything else."""
    if kind in (3, 8, 20):
        special_teams(mem, off)
        special_teams(mem, dfn)
        _copy(mem, off, 0xA, 0x1E)
        _copy(mem, dfn, 0xA, 0x20)
        return 1
    if kind in (5, 6, 10, 12):
        special_teams(mem, off)
        special_teams(mem, dfn)
        _copy(mem, off, 0xA, 0x1F)
        _copy(mem, dfn, 0xA, 0x21)
        return 1
    if kind in (4, 7, 9, 11, 13):
        return 1
    return 0


def set_lineup(mem, kind):
    """115C:0072: the kicking lineups, or the offense's first eleven of the depth chart
    with the formation's substitutions and the defense's base eleven with its own."""
    off = team_ptr(mem.sw(OFFENSE))
    dfn = team_ptr(mem.sw(DEFENSE))
    fo = formation(mem, mem.sw(OFF_PLAY_INDEX))
    fd = formation(mem, mem.sw(DEF_PLAY_INDEX))
    if fo < 0 or fo > 0xB:
        fo = 0
    if fd < 0 or fd > 0xB:
        fd = 0
    k = set_kick_lineup(mem, kind, off, dfn)
    if k:
        return k
    for i in range(0xB):
        _copy(mem, off, i, i)
    if fo == 2:
        _copy(mem, off, 9, 0xB)
    elif fo == 3:
        _copy(mem, off, 9, 0xD)
    elif fo == 4:
        _copy(mem, off, 6, 0xB)
        _copy(mem, off, 7, 0xC)
    for i, d in enumerate(DEF_BASE):
        _copy(mem, dfn, i, d)
    if fd in (6, 0xA, 0xB, 9):
        _copy(mem, dfn, 2, 0xF)
        _copy(mem, dfn, 3, 0x1D)
        _copy(mem, dfn, 4, 0x10)
    if fd == 9:
        _copy(mem, dfn, 3, 0x14)
        _copy(mem, dfn, 0xA, 0x13)
    if fd in (7, 0xA, 8, 0xB):
        _copy(mem, dfn, 0, 0x1A)
        if fd in (8, 0xB):
            _copy(mem, dfn, 6, 0x1B)
    return None
