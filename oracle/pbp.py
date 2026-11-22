"""Turn a run's raw message log (<name>.msglog) into a readable play-by-play (<name>.pbp).

Raw log lines:  rngcount|hook|caller|text
  hook 0 = the play window's text routine (EXE 0BFF:04C5): play names, results
  hook 1 = the low-level screen print (EXE 150F:0048): everything else on screen;
           only the game-event windows below are kept.
Output: one line per play-window paragraph or event, in program order, e.g.
  HB Option Weak vs 10 Five Under
  Run... Gained 3 yards. Carried by #28, RB Greg Bell. Tackled by #51, LB Mark Brown.
  [penalty] Penalty, Offsides, Called against the Bills at the 22, ...
usage: python3 pbp.py runs/R01.msglog [out.pbp]
"""
import re
import sys

# game-event windows printed through the low-level routine: (label, segment, lo, hi offsets)
EVENTS = [
    ('penalty', 0x1A09, 0x1700, 0x1900),
    ('injury', 0x1A6D, 0x4400, 0x4600),
    ('timeout', 0x1DCA, 0x0180, 0x0220),
    ('toss', 0x196D, 0x5980, 0x6000),
    ('prompt', 0x0E39, 0x12D2, 0x12D3),          # end of quarter etc.
    ('2min', 0x0AAB, 0x00DC, 0x00DD),
]


def unescape(s):
    # \xNN escapes are raw DOS bytes: decode them as code page 437 (e.g. 0x9B = the dime/nickel mark)
    return re.sub(r'\\x([0-9A-F]{2})', lambda m: bytes([int(m.group(1), 16)]).decode('cp437'), s)


def event_of(caller):
    seg, off = (int(x, 16) for x in caller.split(':'))
    for label, s, lo, hi in EVENTS:
        if seg == s and lo <= off < hi:
            return label
    return None


def convert(lines):
    out, cur, kind = [], [], None

    def flush():
        nonlocal cur
        text = ' '.join(t for t in (x.strip() for x in cur) if t)
        text = re.sub(r' +([,.!])', r'\1', text)
        if kind == 'prompt':                            # keep game events, drop UI prompts
            text = 'End of quarter' if text.startswith('End of quarter') else ''
            label = 'quarter'
        else:
            label = kind
        if text and (not out or out[-1] != text):      # the game prints each play name twice
            out.append(text if kind == 'play' else '[%s] %s' % (label, text))
        cur = []

    for line in lines:
        if line.startswith('M|'):                      # memory-trace marker (debug emulator)
            continue
        n, hook, caller, text = line.rstrip('\n').split('|', 3)
        text = unescape(text)
        k = 'play' if hook == '0' else event_of(caller)
        if k is None:
            continue
        if k != kind:
            flush()
            kind = k
        if k == 'play' and text.strip() == '/':        # '/' ends a line in the play window
            flush()
            continue
        if k == 'play' and text.strip() == 'vs' and cur:
            name = cur.pop()                           # '<offense play>' ' vs' '<defense play>' '/'
            flush()
            cur = [name]
        if k == 'play' and re.match(r'^(Run|Pass|Punt|Kickoff|Field goal|Extra point|Coffin|Onside|Squib|Free kick)', text.strip()):
            flush()                                    # a new play result starts
        cur.append(text)
    flush()
    return out


if __name__ == '__main__':
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else re.sub(r'\.msglog$', '', src) + '.pbp'
    out = convert(open(src, encoding='ascii'))
    with open(dst, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(out) + '\n')
    print(dst, len(out), 'lines')
