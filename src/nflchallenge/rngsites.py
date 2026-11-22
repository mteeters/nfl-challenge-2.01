"""Where each random draw comes from, in the original's addresses.

The oracle's trace (<name>.rng) records, for every call of the generator (1553:0124),
the return address of the call and the one above it:

    index  wrapper-return  caller-return  state

The game draws through two wrappers, rand10000 (returns to 0A77:001E) and random_n
(130A:0285), and in a few places calls the generator directly. The *site* of a draw is
the caller's return address for a wrapper call, else the return address of the direct
call (oracle_site). Two games that make the same draws at the same sites have taken the
same path; the state alone cannot show that, because every draw advances the same
sequence.

In the port, each line that draws carries its site as a comment, `# RNG SEG:OFF` (a few
lines that stand for several call sites of the original carry `# RNG A/B`). A helper
that draws for several callers carries `# RNG caller`: the site is then on the line that
called it. python_site() finds the line of the port that made the draw being recorded and
returns its sites. tools/annotate_rng_sites.py writes the comments from games that match the
oracle draw for draw.
"""
import linecache
import os
import re
import sys

WRAPPERS = {'0A77:001E', '130A:0285'}      # rand10000, random_n
_SITE = re.compile(r'#\s*RNG\s+([0-9A-F]{4}:[0-9A-F]{4}(?:/[0-9A-F]{4}:[0-9A-F]{4})*)')
_CALLER = re.compile(r'#\s*RNG\s+caller\b')
_HERE = os.path.dirname(os.path.abspath(__file__))
_SKIP = {os.path.join(_HERE, 'rng.py'), os.path.join(_HERE, 'rngsites.py')}
_cache = {}


def oracle_site(wrapper, caller):
    """The site of one line of an oracle trace."""
    return caller if wrapper in WRAPPERS else wrapper


def python_site():
    """(file:line, set of sites from its # RNG comment, empty if none) of the port's line
    that is drawing: the innermost frame outside the generator, or further out past lines
    marked `# RNG caller`."""
    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_filename not in _SKIP:
            hit = _line(f.f_code.co_filename, f.f_lineno)
            if hit is not _PASS:
                return hit
        f = f.f_back
    return ('?', frozenset())


_PASS = object()


def _line(path, n):
    key = (path, n)
    hit = _cache.get(key)
    if hit is None:
        text = linecache.getline(path, n)
        if _CALLER.search(text):
            hit = _PASS
        else:
            m = _SITE.search(text)
            sites = frozenset(m.group(1).split('/')) if m else frozenset()
            hit = ('%s:%d' % (os.path.relpath(path, _HERE), n), sites)
        _cache[key] = hit
    return hit


class Recorder:
    """An on_draw hook for Rng that keeps (state, file:line, sites) per draw, and the
    number of text lines printed so far (when given a screen)."""

    def __init__(self, screen_of=None):
        self.draws = []
        self.screen_of = screen_of

    def __call__(self, state):
        where, sites = python_site()
        screen = self.screen_of() if self.screen_of else None
        n = len(screen.log) if screen is not None else 0
        self.draws.append((state, where, sites, n))

    @property
    def states(self):
        return [d[0] for d in self.draws]
