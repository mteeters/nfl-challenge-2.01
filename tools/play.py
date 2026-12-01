"""Play a session in Python from nothing: the game files, a seed and two teams.

    python3 tools/play.py Bills Dolphins                  (home team first; seed 12345)
    python3 tools/play.py Bills Dolphins --seed 999 --games 2 --stats STATS.LOG
    python3 tools/play.py Bills Dolphins --all            every text line, not only the
                                                          play-by-play

The session is the oracle's: NFL.EXE /l with Color 0, both teams coached by the computer,
the home team defending to the right; the seed is what SEED.NFL holds for NFL_DET.EXE.
Everything is Python (nflchallenge.startup): the start-up, the coin toss, every snap,
STATS.LOG and the way to the next game. The game folder is game/ or $NFL_GAME.

--stats FILE writes the session's STATS.LOG (default: not written).
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from nflchallenge import game, loaders, pbp, startup, statslog  # noqa: E402
from nflchallenge.report import NotPorted  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('home')
    ap.add_argument('visitor')
    ap.add_argument('--seed', type=int, default=12345)
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--stats')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--game-dir', default=os.environ.get('NFL_GAME', os.path.join(ROOT, 'game')))
    a = ap.parse_args()

    if not os.path.isdir(a.game_dir):
        sys.exit("No game folder at %s.\nPut your NFL Challenge 2.01 folder there (as game/ in this "
                 "repository), set NFL_GAME to it, or give --game-dir PATH." % a.game_dir)
    s = startup.Session(a.game_dir, a.seed, a.home, a.visitor, color=0)
    e, mem = s.e, s.e.mem
    done = [0]
    names = {}

    def score():
        return '%s %d, %s %d' % (names['v'], mem.sw(game.SCORE2), names['h'], mem.sw(game.SCORE1))

    def show():
        new = list(zip(e.screen.log[done[0]:], e.screen.labels[done[0]:]))
        done[0] = len(e.screen.log)
        if a.all:
            for (h, t), lab in new:
                print('  [%d%s] %s' % (h, ' ' + lab if lab else '', t.decode('cp437')))
        else:
            for line in pbp.convert((h, lab, t) for (h, t), lab in new):
                print('  ' + line)

    def checkpoint(where):
        show()
        q = mem.sw(game.QUARTER)
        if where == 'quarter':
            print('\n== %s ==' % ('Overtime' if q == 5 else 'Quarter %d' % q))
        elif where == 'quarter_end':
            print('-- end of %s: %s' % ('overtime' if q == 5 else 'quarter %d' % q, score()))
    e.checkpoint = checkpoint

    end = ''
    try:
        s.start()
        names['h'] = mem.cstr(0x83CF).decode('latin-1')
        names['v'] = mem.cstr(0x8400).decode('latin-1')
        while s.more() and s.games < a.games:
            print('\nGame %d: %s at %s, seed %d' % (s.games + 1, names['v'], names['h'], a.seed))
            show()                                       # the coin toss
            s.play(last=s.games + 1 == a.games)
            print('\nFinal: %s' % score())
    except statslog.ProgramExit as x:
        end = 'The original stops here: %s (exit code %d, issue #3).' % (x, x.code)
    except NotPorted as x:
        end = 'Not ported: %s' % x
    except loaders.UnknownTeam as err:
        sys.exit("No team named %r in %s.\nIts teams: %s" % (
            a.home if a.home.lower() not in [n.lower() for n in err.names] else a.visitor,
            a.game_dir, ', '.join(err.names)))
    except loaders.LoadError as err:
        sys.exit("Can't read the game files in %s: %s\nIs this the NFL Challenge 2.01 folder "
                 "(NFL.EXE, CONFIG.NFL, CURVES.NFL and the team files)?" % (a.game_dir, err))
    if end:
        print('\n' + end)
    if a.stats:
        log = bytes(e.files.get(b'STATS.LOG', b''))
        open(a.stats, 'wb').write(log)
        print('STATS.LOG written to %s (%d bytes)' % (a.stats, len(log)))
    print('generator state %08X, %d clock reads' % (e.rng.state, e.clock.reads))


if __name__ == '__main__':
    main()
