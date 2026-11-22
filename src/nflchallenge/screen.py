"""Text output: the play window and the screen prints (root 0BFF, runtime 150F).

The port draws nothing. What it keeps is the text the game prints, in order, as the
oracle's message log records it (oracle/runner.py, EMU2_MSGLOG):

    hook 0  msg (0BFF:04C5): every string given to the play window, as passed
    hook 1  print_at (150F:0048): every string printed at a screen position

and the game state the printing keeps in the data segment: the play window's cursor
(DS:6735 column, DS:6737 row). The runtime's other screen routines (colour, cursor
position, single characters, window save / restore / clear) change only the screen and
the runtime's own bytes, and are no-ops here.

Text is bytes (code page 437), as in the original.

Each line also gets the game event it belongs to (Screen.labels, in step with log): the
text of the pop-up windows the play-by-play keeps ('penalty', 'injury', 'timeout',
'2min') and of the message line ('prompt'), as the oracle tells them apart by the
address that printed them (oracle/pbp.py EVENTS); None for everything else.
"""
from contextlib import contextmanager

from .rng import to_int16

MSG_COL, MSG_ROW = 0x6735, 0x6737
POPUP = 0x411C                  # a pop-up window is open (msg draws into it)


class Screen:
    """The printed text, as (hook, bytes) pairs in program order."""

    def __init__(self):
        self.log = []
        self.labels = []
        self.event = None

    def add(self, hook, text):
        self.log.append((hook, bytes(text)))
        self.labels.append(self.event if hook == 1 else None)

    def clear(self):
        self.log = []
        self.labels = []

    @contextmanager
    def window(self, label):
        """The prints inside are the text of a game event's window (see labels)."""
        outer = self.event
        self.event = label
        try:
            yield
        finally:
            self.event = outer

    def print_event(self, label, text, row, col):
        """print_at for a line of a game event's window (see labels)."""
        with self.window(label):
            self.print_at(text, row, col)

    # ---- runtime (150F and friends)
    def print_at(self, text, row, col):
        """150F:0048: print a string at row, col (logged as hook 1)."""
        self.add(1, text)

    def set_color(self, attr):
        """130A:0005 / 159C:000F: the text colour (screen only)."""

    def gotoxy(self, row, col):
        """1575:0005."""

    def putch(self, ch):
        """1593:000A / 157C:000F: one character at the cursor."""

    def clear_window(self, *args):
        """14F0:0006 (and the window save / restore routines)."""


def c_sprintf(fmt, *args):
    """The runtime's sprintf for the formats the game uses (%d %s %c with flags and
    widths): C semantics, which Python's % operator follows for these."""
    conv = []
    for a in args:
        conv.append(a.decode('latin-1') if isinstance(a, (bytes, bytearray)) else a)
    return (fmt.decode('latin-1') % tuple(conv)).encode('latin-1')


def itoa(n):
    """1620:000E: a signed int in decimal."""
    return str(to_int16(n)).encode('latin-1')


def msg(mem, screen, text):
    """0BFF:04C5: add text to the play window. A leading blank is dropped; a leading
    comma moves back one column; "/" starts a new line. A string that does not fit on the
    line starts a new one; past row 24 nothing is printed. Each string is followed by a
    blank."""
    screen.add(0, text)
    p = bytes(text)
    if p[:1] == b' ':
        p = p[1:]
    if p[:1] == b',':
        mem.set_w(MSG_COL, mem.sw(MSG_COL) - 1)
    if p[:1] == b'/':
        mem.set_w(MSG_COL, 0xF)
        mem.set_w(MSG_ROW, mem.sw(MSG_ROW) + 1)
        return
    n = len(p)
    if n == 0:
        return
    if n + mem.sw(MSG_COL) + 3 > 0x46:
        mem.set_w(MSG_COL, 0xF)
        mem.set_w(MSG_ROW, mem.sw(MSG_ROW) + 1)
    if mem.sw(MSG_ROW) > 0x18 or n + mem.sw(MSG_COL) + 3 > 0x46:
        return
    dr = dc = 0
    if mem.sw(POPUP) != 0:
        dc, dr = 0xF, 20
    screen.set_color(0xC)
    screen.print_at(p, mem.sw(MSG_ROW) - dr, mem.sw(MSG_COL) - dc)
    mem.set_w(MSG_COL, mem.sw(MSG_COL) + n)
    screen.print_at(mem.cstr(0x04FB), mem.sw(MSG_ROW) - dr, mem.sw(MSG_COL) - dc)
    mem.set_w(MSG_COL, mem.sw(MSG_COL) + 1)


def fmt_buffer(mem, fmt, *args):
    """0BFF:0472 / 049A: sprintf into the shared buffer (far pointer DS:411E) with the
    format at DS:4120 ... the format given; returns the text (also stored)."""
    out = c_sprintf(fmt, *args)
    mem.far_set_cstr(mem.ul(0x411E), out)
    return out
