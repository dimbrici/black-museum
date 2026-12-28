"""Clocks. Everything that asks for the time takes one of these."""
import time


class SystemClock:
    """Wall clock that never goes backwards."""

    def now(self):
        return time.monotonic()


class ManualClock:
    """A clock that moves only when told to; used by the tests and simulations."""

    def __init__(self, start=0.0):
        self._now = float(start)

    def now(self):
        return self._now

    def advance(self, seconds):
        if seconds < 0:
            raise ValueError("time does not go backwards")
        self._now += seconds
        return self._now
