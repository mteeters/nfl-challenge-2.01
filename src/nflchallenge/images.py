"""The field's small images, loaded at start-up (196D:0075's three loaders).

The game draws the players, the ball and the arrows on the field from bitmaps it reads
from three files of the game folder at start-up. The port draws nothing, but the bitmaps
are part of the game's state: the arrow images are shifted when the offense changes
direction (report.set_arrow_font), and the tables of their sizes and far pointers are in
the data segment.

    load_images      196D:0075 without its random draws (startup.py does those)
    load_font        1C3B:0332  file "a": image records 0-8 (DS:A43A, 8 bytes each)
    load_sprites     196D:1328  file "K": the 81 direction offsets (DS:A51C) and three
                                sets of 81 images (DS:A660, counter DS:46F4)
    load_shapes      1B69:0D0A / 1D0C:0002  file "L": images from point lists, from
                                record 5 on, in colour 3

An image record is width, height (words) and a far pointer to width x height bytes; the
point-list images are 2 bits per pixel, a row of ceil(width / 4) bytes.
"""
from .crt import EOF, Stream
from .loaders import fail, find_file

IMAGES = 0xA43A            # 8-byte records: width, height, far pointer
OFFSETS = 0xA51C           # 81 x (dx, dy) words
SPRITES = 0xA660           # 8-byte records, DS:46F4 of them
SPRITE_COUNT = 0x46F4
DUMMY = 0x46F6             # far pointer: a 1-byte block, allocated once
SPRITE_FILE = 0xADF8       # far FILE pointer of "K" while it is read


def _w(v):
    return v & 0xFFFF


def _fopen(game_dir, name):
    path = find_file(game_dir, name)
    return Stream.open(path, 'rb') if path else None


def _read_image(mem, f, rec):
    """1C3B:03E1 for the record at DS:rec: width, height, then the bytes, into the
    record's block (allocated only if the record has none)."""
    mem.set_w(rec, f.getc())
    mem.set_w(rec + 2, f.getc())
    n = _w(mem.uw(rec) * mem.uw(rec + 2))
    if mem.ul(rec + 4) == 0:
        mem.set_l(rec + 4, mem.malloc(n))
    p = mem.ul(rec + 4)
    for i in range(n if n < 0x8000 else n - 0x10000):
        mem.far_set_b(p, i, f.getc() & 0xFF)


def load_font(mem, game_dir):
    """1C3B:0332."""
    f = _fopen(game_dir, 'a')
    if f is None:
        fail(mem, b"\nCan't Open %s ", b'a')
    if mem.ul(DUMMY) == 0:
        mem.set_w(IMAGES + 4, mem.uw(DUMMY))
        mem.set_w(IMAGES + 6, mem.uw(DUMMY + 2))
        mem.set_l(DUMMY, mem.malloc(1))
    for k in range(9):
        _read_image(mem, f, IMAGES + k * 8)


def _read_sprite(mem, f):
    """1C3B:0275 / 029C: the next record at DS:A660, always a new block."""
    rec = SPRITES + mem.sw(SPRITE_COUNT) * 8
    mem.set_w(rec, f.getc())
    mem.set_w(rec + 2, f.getc())
    n = _w(mem.uw(rec) * mem.uw(rec + 2))
    p = mem.malloc(n)
    mem.set_l(rec + 4, p)
    for i in range(n if n < 0x8000 else n - 0x10000):
        mem.far_set_b(p, i, f.getc() & 0xFF)
    mem.set_w(SPRITE_COUNT, _w(mem.sw(SPRITE_COUNT) + 1))


def load_sprites(mem, game_dir):
    """196D:1328."""
    f = _fopen(game_dir, 'K')
    if f is None:
        raise FileNotFoundError('K: the original reads from a null FILE here')
    k = 0
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            mem.set_w(OFFSETS + k * 4, _w(dx * 2))          # 1C3B:023B
            mem.set_w(OFFSETS + k * 4 + 2, _w(-dy * 2))
            k += 1
    for _set in range(3):
        for _i in range(0x51):
            _read_sprite(mem, f)


def _shape(mem, index, count, width, height, xs, ys, colour):
    """1D0C:017B: a new 2-bit image of width x height with count points in colour."""
    row = int(width / 4)
    if width - row * 4 > 0:
        row += 1
    size = _w(height * row)
    p = mem.malloc(size)
    if p == 0:
        fail(mem, b'Out of memory')
    for i in range(size):
        mem.far_set_b(p, i, 0)
    rec = IMAGES + index * 8
    mem.set_w(rec, row)
    mem.set_w(rec + 2, height)
    mem.set_l(rec + 4, p)
    for x, y in zip(xs[:count], ys[:count]):
        shift = (3 - (x - (x // 4) * 4)) * 2
        at = _w(x // 4 + y * row)
        bits = (colour << shift) & 0xFF
        mem.far_set_b(p, at, (mem.far_ub(p, at) + bits) & 0xFF)


def load_shapes(mem, game_dir, first=5, colour=3):
    """1B69:0D0A -> 1D0C:0002: records from first on, until the end of the file; returns
    the number read (0 without the file). The original reads each image's points into
    two 200-byte locals: a file with more points per image would overwrite its stack
    (the game's own file has fewer)."""
    f = _fopen(game_dir, 'L')
    if f is None:
        return 0
    index = first
    while True:
        hi = f.getc()
        if hi == EOF:
            break
        count = _w((hi << 8) + f.getc())
        width = f.getc()
        height = f.getc()
        for _ in range(8):
            f.getc()
        n = count if count < 0x8000 else count - 0x10000
        xs = [f.getc() & 0xFF for _ in range(max(n, 0))]
        ys = [f.getc() & 0xFF for _ in range(max(n, 0))]
        _shape(mem, index, max(n, 0), width, height, xs, ys, colour)
        index += 1
    return index - first


def load_images(mem, game_dir):
    """196D:0075's loads."""
    load_font(mem, game_dir)
    load_sprites(mem, game_dir)
    load_shapes(mem, game_dir)
