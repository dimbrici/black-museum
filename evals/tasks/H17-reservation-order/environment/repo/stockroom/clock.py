"""Time sources. All times are numbers of seconds."""
import time


class SystemClock:
    def now(self):
        return time.time()


class ManualClock:
    """A clock that only moves when told to (tests, simulations)."""

    def __init__(self, start=0):
        self._now = start

    def now(self):
        return self._now

    def advance(self, seconds):
        self._now += seconds
        return self._now
