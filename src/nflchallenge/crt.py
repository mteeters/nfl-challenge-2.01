"""The parts of the game's C runtime library that the loaders use: reading a file
(getc, ungetc, fgets), scanf / sscanf, atol and the character helpers.

Transcribed from the runtime code in NFL.EXE, not from the C standard, because the
runtime differs from it in ways the loaders depend on:

- scanf counts a matched literal character of the format as an item, so "%d'%d" on
  "6'2" returns 3, not 2 (the team-file reader relies on this to count the words of a
  player's name); a suppressed conversion ("%*s") is counted too;
- a conversion that finds nothing still stores: %d stores 0, %s an empty string;
- white space is only space, tab, LF and CR;
- in text mode ("r") getc turns CR LF into LF, stops at the first 0x1A (Ctrl-Z), and
  returns a CR that is followed by end of file as end of file;
- a conversion letter A-Z ("%D", "%X") stores a long, as "%ld" does.

Addresses (EXE-relative): getc 13F3:07FB, ungetc 18B1:000A, fgets 1678:0007,
fscanf 1673:000C and sscanf 1692:0007 (both call the scanf core 17A0:00F4, with its
character reader 17A0:000B, unread 17A0:0055 and isspace 17A0:007E), atol 1694:0008,
isdigit 16A5:000E, tolower 168A:0004, strupr 168C:000F.

Values are Python ints; a scanf conversion is written into a Python list given as the
target (see scanf), so the caller decides where it lands in game memory.
"""

EOF = -1


class Stream:
    """An open file: the whole content and a read position, with the runtime's text-mode
    translation and its one-character push-back."""

    def __init__(self, data, text=True):
        self.data = bytes(data)
        self.pos = 0
        self.text = text            # opened with "r" (text) rather than "rb"
        self.pushed = None          # ungetc character (flag 0x08)
        self.cr_peek = False        # flag 0x80: set while getc looks past a CR

    @classmethod
    def open(cls, path, mode='r'):
        with open(path, 'rb') as f:
            return cls(f.read(), text='b' not in mode)

    def getc(self):
        """13F3:07FB."""
        if self.pushed is not None:
            c, self.pushed = self.pushed, None
            return c
        if self.pos >= len(self.data):
            return EOF
        c = self.data[self.pos]
        self.pos += 1
        if not self.text:
            return c
        if c == 0x1A:                # Ctrl-Z: end of file; stays in place, so it repeats
            self.pos -= 1
            return EOF
        if c != 0x0D or self.cr_peek:
            return c
        self.cr_peek = True
        n = self.getc()
        if n == EOF:                 # the flag is left set: later CRs come back unchanged
            return EOF
        self.cr_peek = False
        if n == 0x0A:
            return 0x0A
        self.pos -= 1                # not a line end: the CR itself, next read sees n again
        return 0x0D

    def ungetc(self, c):
        """18B1:000A."""
        self.pushed = c & 0xFF
        return c

    def fgets(self, n):
        """1678:0007: up to n - 1 characters, through the first LF. Returns the bytes
        read, or None when nothing was read (the original returns a null pointer)."""
        out = bytearray()
        while n - 1 > len(out):
            c = self.getc()
            if c == EOF:
                break
            out.append(c)
            if c == 0x0A:
                break
        return bytes(out) if out else None

    def skip_line(self):
        """130A:0A19: fgets into a 200-byte buffer and ignore the result."""
        return self.fgets(200)


class StringSource:
    """The source of sscanf: a byte string up to its terminating NUL."""

    def __init__(self, data):
        data = bytes(data)
        self.data = data.split(b'\0', 1)[0]
        self.pos = 0

    def getc(self):
        c = self.data[self.pos] if self.pos < len(self.data) else 0
        self.pos += 1
        return c if c else EOF

    def unget(self):
        self.pos -= 1


def isspace(c):
    """17A0:007E (only these four)."""
    return c in (0x20, 0x09, 0x0A, 0x0D)


def isdigit(c):
    """16A5:000E: on the low byte."""
    return 0x30 <= (c & 0xFF) <= 0x39


def tolower(c):
    """168A:0004: A-Z only."""
    c &= 0xFF
    return c + 0x20 if 0x41 <= c <= 0x5A else c


def strupr(s):
    """168C:000F: a-z only."""
    return bytes(c - 0x20 if 0x61 <= c <= 0x7A else c for c in s)


def atol(s):
    """1694:0008: leading spaces / tabs, a sign, digits; 32-bit result."""
    s = bytes(s).split(b'\0', 1)[0]
    i = 0
    while i < len(s) and s[i] in (0x20, 0x09):
        i += 1
    neg = False
    if i < len(s) and s[i] == 0x2D:
        neg, i = True, i + 1
    elif i < len(s) and s[i] == 0x2B:
        i += 1
    v = 0
    while i < len(s) and 0x30 <= s[i] <= 0x39:
        v = (v * 10 + s[i] - 0x30) & 0xFFFFFFFF
        i += 1
    if neg:
        v = -v & 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def scanf(src, fmt, stores=None):
    """The scanf core 17A0:00F4 reading from src (a Stream for fscanf, a StringSource
    for sscanf) with format fmt (bytes).

    Returns (count, values): count as the original returns it (-1 if the input is
    already at its end), values the conversions in order, one entry per non-suppressed
    conversion that was stored: an int for %d / %o / %x / %b (16-bit signed, or 32-bit
    signed for a long), bytes for %s (without the NUL) and %c. A conversion that fails
    stores nothing, so values can be shorter than the format asks for; the caller keeps
    the previous contents of the variables it did not get, as the original does.

    stores, if a list, receives the bytes written through each argument pointer, one entry
    per argument used (a word or long little-endian, a string with its NUL, %c's
    characters), which is how oracle/crt compares it with the original.
    """
    fmt = bytes(fmt)
    stream = isinstance(src, Stream)
    values = []
    cur = [src.getc()]

    def nxt():
        cur[0] = src.getc()

    def unread():
        if stream:
            src.ungetc(cur[0])
        else:
            src.unget()

    if cur[0] == EOF:
        return -1, values
    count = 0
    f = 0

    def fch(i):
        return fmt[i] if i < len(fmt) else 0

    while True:
        while isspace(fch(f)):
            f += 1
        if fch(f) == 0:
            break
        if cur[0] < 0:
            return count, values                     # end of input inside the format
        if fch(f) != 0x25:                           # a literal character
            while isspace(cur[0]):
                nxt()
            if fch(f) != cur[0]:
                break
            f += 1
            nxt()
            count += 1                               # (the runtime counts it)
            continue
        f += 1
        store = True
        if fch(f) == 0x2A:                           # '*'
            f += 1
            store = False
        has_width = isdigit(fch(f))
        width = 0
        if has_width:
            while isdigit(fch(f)):
                width = _s16(width * 10 + fch(f) - 0x30)
                f += 1
        long_ = tolower(fch(f)) == 0x6C              # 'l'
        if long_:
            f += 1
        elif fch(f) == 0x68:                         # 'h'
            f += 1
        conv = fch(f)
        if conv != 0x63:                             # all but %c skip white space
            while isspace(cur[0]):
                nxt()
        got = False
        if conv in (0x42, 0x62, 0x44, 0x64, 0x55, 0x75, 0x4F, 0x6F, 0x58, 0x78):
            base = {0x42: 2, 0x62: 2, 0x4F: 8, 0x6F: 8, 0x58: 16, 0x78: 16}.get(conv, 10)
            if base == 16 and (not has_width or (width & 0xFFFF) >= 2) and cur[0] == 0x30:
                nxt()
                if tolower(cur[0]) == 0x78:
                    width = _s16(width - 2)
                    got = True
                    nxt()
                else:
                    unread()
                    cur[0] = 0x30
            if not long_:
                long_ = 0x41 <= conv <= 0x5A
            if not has_width:
                width = -1
            neg = False
            if width != 0 and cur[0] == 0x2B:
                nxt()
            elif width != 0 and cur[0] == 0x2D:
                neg = True
                nxt()
            v = 0
            while True:
                w, width = width, _s16(width - 1)
                if w == 0:
                    break
                c = cur[0]
                if isdigit(c) and c - 0x30 < base:
                    d = c - 0x30
                elif base == 16 and 0x61 <= tolower(c) <= 0x66:
                    d = tolower(c) - 0x57
                else:
                    break
                v = (v * base + d) & 0xFFFFFFFF
                nxt()
                got = True
            if store:
                if neg:
                    v = -v
                values.append(_s32(v) if long_ else _s16(v))
                if stores is not None:
                    stores.append((v & 0xFFFFFFFF).to_bytes(4, 'little') if long_
                                  else (v & 0xFFFF).to_bytes(2, 'little'))
            if not got:
                break
            count += 1
        elif conv == 0x63:                           # %c
            if not has_width:
                width = 1
            out = bytearray()
            while True:
                w, width = width, _s16(width - 1)
                if w == 0 or cur[0] < 0:
                    break
                out.append(cur[0])
                nxt()
                got = True
            if store:
                values.append(bytes(out))
                if stores is not None:
                    stores.append(bytes(out))
            if got:
                count += 1
        elif conv == 0x73:                           # %s
            if not has_width:
                width = -1
            out = bytearray()
            while True:
                w, width = width, _s16(width - 1)
                if w == 0 or isspace(cur[0]) or cur[0] <= 0:
                    break
                out.append(cur[0])
                nxt()
                got = True
            if store:
                values.append(bytes(out))
                if stores is not None:
                    stores.append(bytes(out) + b'\0')
            if not got:
                break
            count += 1
        elif conv in (0x45, 0x46, 0x65, 0x66):
            raise NotImplementedError('scanf %e / %f is not used by the engine')
        f += 1
    if cur[0] >= 0:
        unread()
    return count, values


def fscanf(stream, fmt, stores=None):
    return scanf(stream, fmt, stores)


def sscanf(data, fmt, stores=None):
    return scanf(StringSource(data), fmt, stores)


# --- printf -----------------------------------------------------------------------
#
# The runtime's printf family: the formatter 16F9:000C (called by sprintf 160E:00AE),
# the integer conversion ltoa 1756:0005 and the floating-point conversion 1839:0007
# with its helpers 1839:0228 (scale to [1, 10) and round) and 1839:05E1 (the digits).
# The double arithmetic is the soft float of 13F3 (nflchallenge.softfloat), so the
# digits are the original's, not the correctly rounded ones. Where the formatter differs
# from C:
#
# - a precision on an integer conversion is a decimal point: "%.2d" of 1234 gives
#   "12.34" (and pads with zeros to precision + 1 digits: "%.2d" of 5 gives "0.05");
#   "%.0d" gives "1234.";
# - hexadecimal digits are upper case, and an upper-case conversion letter ("%D",
#   "%X") reads a long, as "l" does;
# - "%g" in exponent form keeps its trailing zeros; in fixed form it drops them, and the
#   point, even when there is no point ("%.0g" of 100 gives "1");
# - the exponent has a sign and at least three digits ("1.5E+003"), always "E";
# - "%e" / "%f" / "%g" round by adding 5 in the first dropped place (soft float);
# - a fixed-form number with no integer digits is printed "0." plus its fraction,
#   even with precision 0;
# - only one "0" flag is read, after "-"; there is no "+", " " or "#" flag; an unknown
#   conversion character (and "%%") prints that character;
# - sprintf returns 0, not the length.

def _fp_consts(ds=None):
    import struct
    if ds is None:
        from .memory import initial_dgroup
        ds = initial_dgroup()
    q = lambda a: struct.unpack_from('<Q', ds, a)[0]   # noqa: E731
    up = struct.unpack_from('<H', ds, 0x50D2)[0]       # far pointers DS:50D2, DS:511E
    down = struct.unpack_from('<H', ds, 0x511E)[0]     # (segment DGROUP)
    return {
        'zero': q(0x5122), 'one': q(0x512A), 'ten': q(0x5132), 'five': q(0x513A),
        'tenth': q(0x5142),
        'up': [q(up + 8 * i) for i in range(9)],       # 10 ** (2 ** i)
        'down': [q(down + 8 * i) for i in range(9)],   # 10 ** -(2 ** i)
    }


_FP = None


def _fp():
    global _FP
    if _FP is None:
        _FP = _fp_consts()
    return _FP


def fp_scale(x, digits):
    """1839:0228: x scaled into [1, 10) (with its sign) and the decimal exponent.
    With digits > 0, 5 in the digits-th place (at most 16) is added first; every value
    also gets a nudge of 2**(e - 52) (e = its binary exponent). Returns (x', exp);
    for x = 0 or digits < 0 x is returned unchanged with exponent 0."""
    from . import softfloat as sf
    c = _fp()
    v = x
    neg = bool(sf.gt(c['zero'], v))
    if neg:
        v = sf.neg(v)
    if sf.eq(c['zero'], v) or digits < 0:
        return x, 0
    e = 0
    if digits != 0:
        digits = min(digits, 16)
        r = c['five']
        while True:
            digits -= 1
            if digits == 0:
                break
            r = sf.mul(r, c['tenth'])
        v = sf.add(v, r)
    if sf.le(c['ten'], v):
        for i in range(8, -1, -1):
            e *= 2
            if sf.ge(v, c['up'][i]):
                v = sf.mul(v, c['down'][i])
                e += 1
    elif sf.gt(c['one'], v):
        for i in range(8, -1, -1):
            e *= 2
            if sf.lt(v, c['down'][i]):
                v = sf.mul(v, c['up'][i])
                e -= 1
        if sf.gt(c['one'], v):
            v = sf.mul(v, c['ten'])
            e -= 1
    top = ((((v >> 48) & 0x7FF0) - 0x340) & 0xFFFF)
    v = sf.add(v, top << 48)
    if sf.le(c['ten'], v) or sf.gt(c['one'], v):
        v, e2 = fp_scale(v, 0)
        e += e2
    return (sf.neg(v) if neg else v), _s16(e)


def fp_digits(x, whole, frac):
    """1839:05E1: the digits of x (scaled, see fp_scale): a sign, `whole` digits (or "0."
    and zeros when whole < 1), a point if frac > 0, `frac` digits."""
    from . import softfloat as sf
    c = _fp()
    out = bytearray()
    if sf.gt(c['zero'], x):
        x = sf.neg(x)
        out.append(0x2D)

    def digit():
        nonlocal x
        n = sf.d2l(x)
        out.append((n + 0x30) & 0xFF)
        x = sf.mul(sf.sub(sf.l2d(n), x), c['ten'])

    if whole < 1:
        out += b'0.'
        frac += whole
        if frac < 0:
            whole -= frac
            frac = 0
        while whole < 0:
            whole += 1
            out.append(0x30)
    else:
        while True:
            digit()
            whole -= 1
            if whole == 0:
                break
        if frac:
            out.append(0x2E)
    while frac > 0:
        frac -= 1
        digit()
    return bytes(out)


def fp_convert(x, prec, conv):
    """1839:0007: x (a double pattern) in %e / %f / %g form with prec digits."""
    x, e = fp_scale(x, 0)
    expo = conv == 0x65 or (conv == 0x67 and (e >= 5 or e <= -5)) or e >= 20
    x, e2 = fp_scale(x, prec + 2 if expo else e + prec + 2)
    e = _s16(e + e2)
    if e >= 20:
        expo = True
    out = bytearray(fp_digits(x, 1 if expo else e + 1, prec))
    if expo:
        out.append(0x45)
        if e < 0:
            out.append(0x2D)
            e = -e
        else:
            out.append(0x2B)
        d = ltoa(e, 10)
        out += b'0' * (3 - len(d)) + d if len(d) < 3 else d
    elif conv == 0x67:
        while out and out[-1] == 0x30:
            out.pop()
        if out and out[-1] == 0x2E:
            out.pop()
    return bytes(out)


def ltoa(n, radix):
    """1756:0005: n in the radix (2..16, digits 0-9A-F); a negative radix reads n as
    signed (a minus sign), a positive one as unsigned 32 bits."""
    n &= 0xFFFFFFFF
    out = bytearray()
    neg = False
    if radix < 0:
        r = -radix
        if n & 0x80000000:
            neg = True
            n = 0x100000000 - n
    else:
        r = radix
    while True:
        out.append(b'0123456789ABCDEF'[n % r])
        n //= r
        if n == 0:
            break
    if neg:
        out.append(0x2D)
    return bytes(reversed(out))


class Args:
    """The variable arguments of a printf call, read in order: Python values, one per
    item the format takes (an int for %d / %c / "*", a double pattern for %e / %f / %g,
    bytes for %s)."""

    def __init__(self, values):
        self.values = list(values)
        self.k = 0

    def _next(self):
        v = self.values[self.k]
        self.k += 1
        return v

    def word(self):
        return self._next() & 0xFFFF

    def long(self):
        return self._next() & 0xFFFFFFFF

    def double(self):
        return self._next()

    def string(self):
        return bytes(self._next()).split(b'\0', 1)[0]


class RawArgs:
    """The variable arguments as the bytes the caller pushed (for the harness): %s is
    not supported, its far pointer would need the caller's memory."""

    def __init__(self, data):
        self.data = bytes(data)
        self.pos = 0

    def _take(self, n):
        v = int.from_bytes(self.data[self.pos:self.pos + n], 'little')
        self.pos += n
        return v

    def word(self):
        return self._take(2)

    def long(self):
        return self._take(4)

    def double(self):
        return self._take(8)

    def string(self):
        raise NotImplementedError('%s with raw arguments')


def format(fmt, args):
    """16F9:000C: the text of fmt with its arguments (an Args / RawArgs)."""
    fmt = bytes(fmt).split(b'\0', 1)[0] + b'\0'
    out = bytearray()
    i = 0
    while fmt[i] != 0:
        if fmt[i] != 0x25:
            j = i
            while fmt[j] != 0 and fmt[j] != 0x25:
                j += 1
            out += fmt[i:j]
            i = j
            continue
        numeric = True                        # L1C: a leading '-' goes before 0 padding
        i += 1
        left = fmt[i] == 0x2D
        if left:
            i += 1
        if fmt[i] == 0x30:
            pad = 0x30
            i += 1
        else:
            pad = 0x20
        if fmt[i] == 0x2A:
            width = args.word()
            i += 1
        else:
            width = 0
            while isdigit(fmt[i]):
                width = (width * 10 + fmt[i] - 0x30) & 0xFFFF
                i += 1
        has_prec = fmt[i] == 0x2E
        prec = 0
        if has_prec:
            i += 1
            if fmt[i] == 0x2A:
                prec = args.word()
                i += 1
            else:
                while isdigit(fmt[i]):
                    prec = (prec * 10 + fmt[i] - 0x30) & 0xFFFF
                    i += 1
        is_long = tolower(fmt[i]) == 0x6C
        if is_long:
            i += 1
        c = fmt[i]
        radix = {0x62: 2, 0x42: 2, 0x6F: 8, 0x4F: 8, 0x75: 10, 0x55: 10, 0x78: 16,
                 0x58: 16, 0x64: -10, 0x44: -10}.get(c)
        if c in (0x65, 0x66, 0x67):
            if not has_prec:
                prec = 6
            text = fp_convert(args.double(), _s16(prec), c)
        elif radix is not None:
            if not is_long:
                is_long = 0x41 <= c <= 0x5A
            if is_long:
                n = args.long()
            elif radix < 0:
                n = _s16(args.word()) & 0xFFFFFFFF
            else:
                n = args.word()
            text = bytearray(ltoa(n, radix))
            if has_prec:
                k = 1 if n & 0x80000000 else 0    # past the sign (or a digit, %lu)
                digits = text[k:]
                if prec != 0 and prec + 1 > len(digits):
                    digits = b'0' * (prec + 1 - len(digits)) + digits
                at = len(digits) - prec
                digits = digits[:at] + b'.' + digits[at:]
                text = text[:k] + digits
            text = bytes(text)
        elif c == 0x73:
            text = args.string()
            if has_prec and prec < len(text):
                text = text[:prec]
            numeric = False
        elif c == 0x63:
            text = bytes([args.word() & 0xFF])
            numeric = False
        else:
            text = bytes([c])
            numeric = False
        n = len(text)
        if not left and width > n:
            if numeric and text[:1] == b'-' and pad == 0x30:
                out.append(0x2D)
                text = text[1:]
                n -= 1
                width -= 1
            out += bytes([pad]) * (width - n)
            width = 0
        else:
            width = width - n if width > n else 0
        out += text
        if left:
            out += bytes([pad]) * width
        i += 1
    return bytes(out)


def sprintf(fmt, *values):
    """160E:00AE with Python values (see Args); returns the text (the original's return
    value is 0)."""
    return format(fmt, Args(values))


def sprintf_raw(fmt, data):
    """sprintf with the pushed argument bytes (RawArgs)."""
    return format(fmt, RawArgs(data))
