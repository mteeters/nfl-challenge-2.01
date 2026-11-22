"""The state one simulated game runs on: the data segment, the random-number generator,
the virtual clock and the printed text."""
from .gametime import DSClock
from .screen import Screen


class Engine:
    """mem: nflchallenge.memory.Memory; rng: nflchallenge.rng.Rng; clock: DSClock on mem;
    screen: the text printed so far."""

    def __init__(self, mem, rng, clock=None, screen=None):
        self.mem = mem
        self.rng = rng
        self.clock = clock if clock is not None else DSClock.from_memory(mem)
        self.screen = screen if screen is not None else Screen()
