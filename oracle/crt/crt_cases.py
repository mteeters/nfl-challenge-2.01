"""Test cases for the C-runtime harness: scanf formats and inputs, and files read with
getc / ungetc / fgets / fscanf, aimed at the edges the loaders could meet in an edited or
damaged data file.

    generate(n, seed) -> [case, ...]     (case format: crt_harness.py)
"""
import random

CONV = [b'%d', b'%d', b'%d', b'%s', b'%s', b'%s', b'%c', b'%ld', b'%D', b'%x', b'%o',
        b'%b', b'%u', b'%*d', b'%*s', b'%1s', b'%2d', b'%3s', b'%2c', b'%1d', b'%hd', b'%%',
        b'%lx', b'%X', b'%*c', b'%0d', b'%5s']
LITERAL = b"'\".:,-+/xX0aZ\x9b"
SPACE = [b' ', b'  ', b'\t', b'\n', b'\r', b'\r\n', b'\x0b', b'\x0c']

# the formats the loaders use, and lines like the files they read
LOADER_FORMATS = [b'%s %d %d %d', b'%d', b'%s', b'%d %d', b'%d %d %d %d', b'%*s %d',
                  b'%d %d %d %d %d %d %d', b'%s %d', b'%1s', b'%d %d %d %d %d %d',
                  b'%d %s %d\'%d" %d %d %d.%d %d %d %d %d %d %s %s %s %s']
PLAYER_LINES = [b'   4   P    6\' 3"  201   1  4.8  50   50   50   50   89   John Kidd',
                b'   10  QB   6\' 3"  192   3  5.0  77   50   50   80   50   Matt Kofler',
                b'   91  DL   6\' 5"  253   6  4.8  50   50   85   50   50   Ken Johnson',
                b'   83  WR   5\'10"  180  10  4.4  60   88   50   50   50   Jerry Le Mon Jr',
                b'LT    72', b'5c\x9b    25', b'Offense: 45', b'Balanced', b'c:      0       100     0',
                b'046      001      3       0       0       1     20']


def number(r):
    k = r.random()
    if k < 0.4:
        return str(r.randint(0, 120)).encode()
    if k < 0.6:
        return str(r.randint(-40000, 70000)).encode()
    if k < 0.7:
        return str(r.choice([32767, 32768, 65535, 65536, 2 ** 31 - 1, 2 ** 31, 2 ** 32, 10 ** 10])).encode()
    if k < 0.8:
        return r.choice([b'+', b'-', b'']) + str(r.randint(0, 999)).encode()
    if k < 0.9:
        return r.choice([b'0x1f', b'0X', b'ff', b'777', b'101', b'0x', b'-0x10'])
    return r.choice([b'-', b'+', b'--5', b'1-2', b'4.5', b'6\'3"'])


def word(r):
    n = r.choice([1, 1, 2, 3, 5, 8, 12, 23, 30])
    alpha = b'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:\'"-/'
    w = bytes(r.choice(alpha) for _ in range(n))
    if r.random() < 0.1:
        w += bytes([r.randint(0x80, 0xFF)])
    return w


def token(r):
    k = r.random()
    if k < 0.45:
        return number(r)
    if k < 0.85:
        return word(r)
    return bytes([r.choice(LITERAL)])


def random_format(r):
    parts = []
    for _ in range(r.randint(1, 8)):
        k = r.random()
        if k < 0.6:
            parts.append(r.choice(CONV))
        elif k < 0.8:
            parts.append(bytes([r.choice(LITERAL)]))
        else:
            parts.append(r.choice([b' ', b'\t', b'\n']))
        if r.random() < 0.6:
            parts.append(b' ')
    return b''.join(parts)


def render(r, fmt):
    """An input that mostly fits fmt, with occasional damage."""
    out = []
    i = 0
    while i < len(fmt):
        c = fmt[i:i + 1]
        if c == b'%':
            j = i + 1
            while j < len(fmt) and fmt[j:j + 1] in b'*0123456789lh':
                j += 1
            conv = fmt[j:j + 1]
            if conv in b'dDuUxXoObB':
                out.append(number(r))
            elif conv == b'c':
                out.append(word(r)[:2])
            else:
                out.append(word(r))
            i = j + 1
        else:
            out.append(c)
            i += 1
        if r.random() < 0.5:
            out.append(r.choice(SPACE))
    s = b''.join(out)
    k = r.random()
    if k < 0.15 and s:                    # cut short
        s = s[:r.randint(0, len(s))]
    elif k < 0.25 and s:                  # a character dropped or changed
        p = r.randrange(len(s))
        s = s[:p] + (bytes([r.randint(1, 255)]) if r.random() < 0.5 else b'') + s[p + 1:]
    return s.replace(b'\0', b'')


def random_text(r):
    return b''.join(token(r) + r.choice(SPACE) for _ in range(r.randint(0, 9)))


def sscanf_case(r):
    k = r.random()
    if k < 0.25:
        fmt = r.choice(LOADER_FORMATS)
        text = r.choice(PLAYER_LINES) if r.random() < 0.5 else render(r, fmt)
        if r.random() < 0.3:
            text = render(r, fmt)
    elif k < 0.75:
        fmt = random_format(r)
        text = render(r, fmt)
    else:
        fmt = random_format(r)
        text = random_text(r)
    return ('sscanf', fmt, text[:180])


def random_file(r):
    lines = []
    for _ in range(r.randint(0, 30)):
        k = r.random()
        if k < 0.3:
            line = r.choice(PLAYER_LINES)
        elif k < 0.6:
            line = random_text(r).replace(b'\r', b'').replace(b'\n', b' ')
        else:
            line = b' '.join(number(r) for _ in range(r.randint(1, 7)))
        lines.append(line + r.choice([b'\r\n', b'\r\n', b'\r\n', b'\n', b'\r', b'\r\r\n', b'']))
    data = b''.join(lines)
    k = r.random()
    if k < 0.2:
        data += b'\x1a'
    elif k < 0.3 and data:
        p = r.randrange(len(data))
        data = data[:p] + b'\x1a' + data[p:]
    elif k < 0.4:
        data += b'\r'
    if r.random() < 0.15:                 # long files: reads across the runtime's buffer
        data = data * r.randint(5, 40)
    return data


def file_case(r):
    data = random_file(r)
    mode = 'rb' if r.random() < 0.2 else 'r'
    ops = []
    for _ in range(r.randint(1, 25)):
        k = r.random()
        if k < 0.3:
            ops += [('g',)] * r.randint(1, 20)
        elif k < 0.38:
            ops.append(('u', r.choice([0x41, 0x0A, 0x0D, 0x20, 0x1A, 0x00, 0xFF, 0x35])))
        elif k < 0.6:
            ops.append(('f', r.choice([0, 1, 2, 5, 20, 80, 100, 200, 255])))
        else:
            fmt = r.choice(LOADER_FORMATS) if r.random() < 0.6 else random_format(r)
            ops.append(('s', fmt))
    return ('file', data, mode, ops)


def generate(n, seed, file_share=0.15):
    r = random.Random(seed)
    return [file_case(r) if r.random() < file_share else sscanf_case(r) for _ in range(n)]


# ---- printf: the formatter and its number conversions (sprintf records)

PF_LITERAL = [b'', b'', b' ', b'|', b'x', b'= ', b'yds', b'%%', b'-']


def _ten(e):
    """10 ** e as a double, the same on every platform (float ** float uses the C
    library's pow, which is not correctly rounded; parsing is)."""
    return float('1e%d' % e)


def pf_double(r):
    """A double bit pattern: halfway and boundary cases, round numbers, random values of
    every size, and the values the game prints (averages, percentages)."""
    import struct
    k = r.random()
    if k < 0.15:                                   # halfway cases at some decimal place
        p = r.randint(0, 8)
        v = (r.randint(0, 10 ** r.randint(1, 6)) + 0.5) / 10 ** p
    elif k < 0.25:                                 # just below / above a power of ten
        e = r.randint(-12, 25)
        v = _ten(e) * r.choice([1 - 1e-7, 1 - 1e-12, 1, 1 + 1e-12, 0.99999995, 9.9999995])
    elif k < 0.40:                                 # yards per carry and the like
        v = r.randint(-200, 2000) / r.randint(1, 400)
    elif k < 0.50:                                 # integers
        v = float(r.randint(-10 ** r.randint(1, 9), 10 ** r.randint(1, 9)))
    elif k < 0.55:
        v = r.choice([0.0, 1.0, -1.0, 10.0, 0.1, 0.05, 0.5, 1.5, 2.5, 99.95, 9.95, 0.95,
                      1e20, 1e19, 99999.5, 1e-5, 1e-4, 1e300, 1e-300, 123456.0])
    elif k < 0.90:                                 # random magnitude
        v = r.uniform(1, 10) * _ten(r.randint(-30, 30))
    else:                                          # any bit pattern with a sane exponent
        e = r.randint(0x3FF - 200, 0x3FF + 200)
        return (r.getrandbits(1) << 63) | (e << 52) | r.getrandbits(52)
    if r.random() < 0.3:
        v = -v
    return struct.unpack('<Q', struct.pack('<d', v))[0]


def pf_int(r, bits):
    k = r.random()
    if k < 0.3:
        return r.randint(0, 20)
    if k < 0.5:
        return r.choice([0, 1, 9, 10, 99, 100, 255, 0x7FFF, 0x8000, 0xFFFF, 0x7FFFFFFF,
                         0x80000000, 0xFFFFFFFF, 1000, 12345]) & ((1 << bits) - 1)
    return r.getrandbits(bits)


def pf_conversion(r):
    """One conversion: (format bytes, argument bytes)."""
    import struct
    flags = b''
    if r.random() < 0.25:
        flags += b'-'
    if r.random() < 0.25:
        flags += b'0'
    width = b''
    if r.random() < 0.5:
        width = str(r.choice([1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20])).encode()
    args = b''
    if r.random() < 0.05:
        n = r.randint(0, 20)
        width, args = b'*', struct.pack('<H', n)
    prec = b''
    k = r.random()
    if k < 0.6:
        prec = b'.' + str(r.choice([0, 0, 1, 1, 1, 2, 2, 3, 4, 5, 6, 8, 10, 12, 15, 16, 17, 20])).encode()
    elif k < 0.65:
        prec = b'.'
    elif k < 0.68:
        prec, args = b'.*', args + struct.pack('<H', r.randint(0, 12))
    c = r.choice(b'fffeeeggg' + b'ddddDuUxXobBc' + b'q')
    long_ = c in b'dDuUxXobB' and r.random() < 0.25
    if c in b'feg':
        args += struct.pack('<Q', pf_double(r))
        if r.random() < 0.05:
            long_ = True                           # "%lf": the l is skipped
    elif c == ord('c'):
        args += struct.pack('<H', r.randint(32, 255))
    elif c == ord('q'):
        pass                                       # unknown: printed as is
    elif long_ or 0x41 <= c <= 0x5A:
        args += struct.pack('<I', pf_int(r, 32))
    else:
        args += struct.pack('<H', pf_int(r, 16))
    return b'%' + flags + width + prec + (b'l' if long_ else b'') + bytes([c]), args


def printf_case(r):
    fmt, args = bytearray(r.choice(PF_LITERAL)), bytearray()
    for _ in range(r.choice([1, 1, 1, 2, 2, 3, 4])):
        f, a = pf_conversion(r)
        fmt += f + r.choice(PF_LITERAL)
        args += a
    return ('sprintf', bytes(fmt), bytes(args))


def generate_printf(n, seed):
    r = random.Random(seed)
    return [printf_case(r) for _ in range(n)]
