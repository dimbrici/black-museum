"""Change counters. A number is never reused, even for a re-created name."""
import itertools

_ticks = itertools.count(1)


class Versions:
    def __init__(self):
        self._at = {}

    def bump(self, key=None):
        self._at[key] = next(_ticks)

    def get(self, key=None):
        return self._at.get(key, 0)
