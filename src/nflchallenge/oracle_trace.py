"""Reading the oracle's output files (used by the tests of every port step).

A .rng trace has one line per call of rand() (1553:0124):

    <index> <return address> <caller of the wrapper> <state before the call>

The return address is inside rand10000 (0A77:001E) or random_n (130A:0285) when the draw
came through a wrapper; the third column is then the game's call site. For a direct
rand() call both columns are the call site. Lines starting with '#' are comments.
"""
from dataclasses import dataclass
from pathlib import Path

WRAPPERS = {'0A77:001E': 'rand10000', '130A:0285': 'random_n'}


@dataclass(frozen=True)
class Draw:
    index: int
    ret: str          # return address of rand()
    caller: str       # caller of the wrapper (or of rand)
    state: int        # generator state before the call

    @property
    def kind(self) -> str:
        return WRAPPERS.get(self.ret, 'rand')

    @property
    def site(self) -> str:
        """The game's call site: the wrapper's caller, or rand's return address."""
        return self.caller if self.ret in WRAPPERS else self.ret


def read_trace(path) -> list:
    out = []
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        p = line.split()
        out.append(Draw(int(p[0]), p[1], p[2], int(p[3])))
    return out


def read_jobs(path) -> dict:
    """Jobs file -> {name: (seed, home, visitor)}."""
    jobs = {}
    for line in Path(path).read_text().splitlines():
        line = line.split('#')[0].strip()
        if line:
            name, seed, home, visitor = line.split()
            jobs[name] = (int(seed), home, visitor)
    return jobs
