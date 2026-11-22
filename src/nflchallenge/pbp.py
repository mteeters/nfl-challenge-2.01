"""The play-by-play: the readable text of a game, made from what the game printed.

The original writes no play-by-play file; the oracle makes one from the game's printed
text (oracle/pbp.py, the .pbp files of the reference runs). This module makes the same
lines from the port's Screen: the play window's text (hook 0) in paragraphs, and the
game events' windows (penalty, injury, timeout, two-minute warning) and "End of quarter"
from the message line, by the labels Screen gives their prints.

    lines(screen) -> [str]          the .pbp lines, as oracle/pbp.py writes them
"""
import re

PLAY_START = re.compile(r'^(Run|Pass|Punt|Kickoff|Field goal|Extra point|Coffin|Onside|Squib|Free kick)')


def _text(raw):
    return raw.decode('cp437')


def convert(entries):
    """entries: (hook, label, text bytes) in program order -> the .pbp lines."""
    out, cur, kind = [], [], None

    def flush():
        nonlocal cur
        text = ' '.join(t for t in (x.strip() for x in cur) if t)
        text = re.sub(r' +([,.!])', r'\1', text)
        if kind == 'prompt':                        # keep "End of quarter", drop the rest
            text = 'End of quarter' if text.startswith('End of quarter') else ''
            label = 'quarter'
        else:
            label = kind
        if text and (not out or out[-1] != text):  # each play name is printed twice
            out.append(text if kind == 'play' else '[%s] %s' % (label, text))
        cur = []

    for hook, label, raw in entries:
        text = _text(raw)
        k = 'play' if hook == 0 else label
        if k is None:
            continue
        if k != kind:
            flush()
            kind = k
        if k == 'play' and text.strip() == '/':    # "/" ends a line of the play window
            flush()
            continue
        if k == 'play' and text.strip() == 'vs' and cur:
            name = cur.pop()                       # "<offense play>" "vs" "<defense play>"
            flush()
            cur = [name]
        if k == 'play' and PLAY_START.match(text.strip()):
            flush()                                # a play's result starts
        cur.append(text)
    flush()
    return out


def lines(screen):
    """The play-by-play of what screen holds."""
    return convert((h, lab, t) for (h, t), lab in zip(screen.log, screen.labels))
