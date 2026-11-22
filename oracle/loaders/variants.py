"""Edited and damaged data files for the loader checks (step 3.4).

Each variant changes one thing in a copy of the game folder. make_dumps.py runs the
original on it (a jobs line with a fifth column names the variant) and check_dumps.py
compares the Python loaders with it, including where the original gives up with an error.
The home team of the variant jobs is the Bills, so team-file variants edit BILLS.NFL
(league_long_short renames them: its job names the team BillsBillsBillsBills).

    VARIANTS[name] = (description, function(game_dir))

EXPECTED_DIFFERENCE lists the variants where the original's result depends on memory the
port cannot know (stack contents left by earlier calls), with the reason.
"""
import os
import re
import shutil


def _path(d, name):
    for f in os.listdir(d):
        if f.lower() == name.lower():
            return os.path.join(d, f)
    return os.path.join(d, name)


def _edit(name, fn):
    def apply(d):
        p = _path(d, name)
        data = open(p, 'rb').read()
        new = fn(data)
        assert new != data, 'variant changed nothing in %s' % name
        open(p, 'wb').write(new)
    return apply


def _sub(name, old, new, count=1):
    def fn(data):
        assert old in data, (name, old)
        return data.replace(old, new, count)
    return _edit(name, fn)


def _regex(name, pattern, repl, count=1):
    return _edit(name, lambda data: re.sub(pattern, repl, data, count=count))


def _delete(name):
    def apply(d):
        os.remove(_path(d, name))
    return apply


def _copy(name, new):
    def apply(d):
        shutil.copy(_path(d, name), os.path.join(d, new))
    return apply


def _also(*fns):
    def apply(d):
        for fn in fns:
            fn(d)
    return apply


BILLS = 'BILLS.NFL'
KIDD = b'   4   P    6\' 3"  201   1  4.8  50   50   50   50   89   John Kidd'

VARIANTS = {
    # CONFIG.NFL
    'config_missing': ('no CONFIG.NFL: defaults (drive b:)', _delete('CONFIG.NFL')),
    'config_short': ('CONFIG.NFL values line has only drive and colour',
                     _regex('CONFIG.NFL', rb'\n[^\r\n]*\r\n', b'\nc:  0\r\n')),
    'config_lf': ('CONFIG.NFL with LF line ends and tabs',
                  _edit('CONFIG.NFL', lambda d: d.replace(b'\r\n', b'\n').replace(b'      ', b'\t'))),
    'config_nothing': ('CONFIG.NFL with only its header line',
                       _regex('CONFIG.NFL', rb'\n.*', b'\n')),
    # league.nfl
    'league_long_name': ('a full team name longer than its 29-byte slot',
                         _sub('league.nfl', b'Buffalo Bills\r\n', b'The Mighty Buffalo Bills of Orchard Park NY\r\n')),
    'league_long_short': ('a short team name longer than its 14-byte slot (the game cuts it to\n'
                          '14 characters; DOS then opens BILLSBIL.NFL)',
                          _also(_sub('league.nfl', b'\r\nBills\r\n', b'\r\nBillsBillsBillsBills\r\n'),
                                _copy(BILLS, 'BILLSBIL.NFL'),
                                _copy(BILLS, 'BILLSBILLSBILL.NFL'))),   # emu2 does not cut names
    'league_lf': ('league.nfl with LF line ends', _edit('league.nfl', lambda d: d.replace(b'\r\n', b'\n'))),
    # team file
    'team_lf': ('team file with LF line ends', _edit(BILLS, lambda d: d.replace(b'\r\n', b'\n'))),
    'team_no_ctrlz': ('team file without its Ctrl-Z', _edit(BILLS, lambda d: d.rstrip(b'\x1a'))),
    'team_ctrlz_early': ('Ctrl-Z after the STARTERS line',
                         _sub(BILLS, b'STARTERS\r\n', b'STARTERS\r\n\x1a')),
    'team_players_45': ('header says 45 players (49 lines follow)', _sub(BILLS, b'Players: 49', b'Players: 45')),
    'team_players_60': ('header says 60 players', _sub(BILLS, b'Players: 49', b'Players: 60')),
    'team_players_none': ('no number in the header line', _sub(BILLS, b'Players: 49', b'Players:   ')),
    'team_header_digit': ('another digit in the header line', _sub(BILLS, b'Kick    Players', b'Kick2   Players')),
    'team_name_5_words': ('a player name of five words',
                          _sub(BILLS, KIDD, KIDD.replace(b'John Kidd', b'John Q Public Kidd Jr'))),
    'team_name_none': ('a player line without a name', _sub(BILLS, KIDD, KIDD.replace(b'   John Kidd', b''))),
    'team_short_line': ('a player line that stops after the weight',
                        _regex(BILLS, rb'(\n   10  QB   6\' 3"  192)[^\r\n]*', rb'\1')),
    'team_bad_height': ("a height without the ' and \" (second player: the fields after it keep\n"
                        "the first player's values)", _sub(BILLS, b'6\' 3"  192', b'6 3   192')),
    'team_bad_height_first': ("the same on the first player: the fields after it keep whatever the\n"
                              "stack held (EXPECTED_DIFFERENCE)", _sub(BILLS, b'6\' 3"  201', b'6 3   201')),
    'team_out_of_range': ('ratings, height, weight, years, speed out of range',
                          _sub(BILLS, KIDD, b'   4   P    9\'13"  501  40  9.8  10   150  50   50   89   John Kidd')),
    'team_speed_whole': ('a speed without its tenths ("5" for "5.0") on the second player: scanf\n'
                         'stops at the missing "."; the tenths, the five ratings and the name keep\n'
                         'the previous player\'s values (the name: none)',
                         _sub(BILLS, b'   3  5.0  77   50   50   80   50   Matt Kofler',
                              b'   3  5    77   50   50   80   50   Matt Kofler')),
    'team_speeds_whole': ('every speed of x.0 written as a whole number (the first player\'s is\n'
                          '4.8): each such player takes the ratings of the one above him',
                          _regex(BILLS, rb' (\d)\.0  ', rb' \1    ', count=0)),
    'team_speed_whole_first': ('the same on the first player: the fields after it keep whatever the\n'
                               'stack held (EXPECTED_DIFFERENCE)',
                               _sub(BILLS, b'   1  4.8  50', b'   1  4    50')),
    'team_bad_position': ('an unknown position code', _sub(BILLS, KIDD, KIDD.replace(b'   P    6', b'   XX   6'))),
    'team_lower_starters': ('"starters" in lower case', _sub(BILLS, b'STARTERS', b'starters')),
    'team_no_starters': ('no STARTERS line', _sub(BILLS, b'STARTERS\r\n', b'\r\n')),
    'team_unknown_label': ('an unknown depth label', _sub(BILLS, b'\r\nLG    51', b'\r\nZZ    51')),
    'team_missing_label': ('a depth line missing (FS)', _sub(BILLS, b'FS    21\r\n', b'')),
    'team_unknown_number': ('a depth line with a number no player has', _sub(BILLS, b'LT    72', b'LT    99')),
    'team_style_letters': ('coaching styles written as "Aggressive" / "x"',
                           _edit(BILLS, lambda d: d.replace(b'Balanced', b'Aggressive').replace(b'Conservative', b'x'))),
    'team_style_missing': ('no coaching-style lines',
                           _regex(BILLS, rb'Offense:.*', b'')),
    # PLS.NFL
    'pls_bad_category': ('a play-list category outside 0-23', _sub('PLS.NFL', b'46 6   47 7', b'46 30  47 7')),
    'pls_unknown_play': ('a play id that is not in the playbook', _sub('PLS.NFL', b'46 6   47 7', b'99 6   47 7')),
    'pls_old_date': ('revision date before 08/85: no strategy tables', _sub('PLS.NFL', b'04/03/86', b'01/01/85')),
    'pls_no_date': ('no revision date', _sub('PLS.NFL', b'Rev. Date:  04/03/86', b'Rev. Date:  none    ')),
    'pls_strategy_long': ('more strategy lines claimed than allowed', _sub('PLS.NFL', b'Offense: 45', b'Offense: 46')),
    # CURVES.NFL
    'curves_lf': ('CURVES.NFL with LF line ends', _edit('CURVES.NFL', lambda d: d.replace(b'\r\n', b'\n'))),
    'curves_bad_end': ('a curve without its 999 terminator', _sub('CURVES.NFL', b'999', b'998')),
    'curves_short_entry': ('a curve entry with one number', _sub('CURVES.NFL', b' 1             801', b' 1')),
    # binary files
    'plyb_truncated': ('PLYB.NFL cut off in the middle', _edit('PLYB.NFL', lambda d: d[:len(d) // 2])),
    'pbp_truncated': ('PBP.NFL cut off in the middle', _edit('PBP.NFL', lambda d: d[:len(d) // 2])),
    'menu_missing': ('menu screen file C missing', _delete('C')),
}


EXPECTED_DIFFERENCE = {
    'pbp_truncated': 'past the end of the file every record reads as a 0x42-byte record; more '
                     'than 52 of them overwrite the formation pointer table (DS:A23D), and the '
                     'original then compares formations through the overwritten pointers, into '
                     'heap memory the port does not have',
    'team_bad_height_first': 'the first player line stops early in scanf, and the original fills '
                             'the remaining fields from stack contents left by earlier calls',
    'team_speed_whole_first': 'the first player line stops early in scanf (no "." in the speed), '
                              'and the original fills the remaining fields from stack contents '
                              'left by earlier calls',
}
