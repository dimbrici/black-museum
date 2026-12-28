"""An append-only record of what was done to a tracker.

Entries are tuples ``(kind, at, *args)``. A real deployment writes them to
disk; here they are kept in memory.
"""


class Journal:
    def __init__(self, entries=()):
        self._entries = list(entries)

    def record(self, kind, at, *args):
        self._entries.append((kind, at, *args))

    def entries(self):
        return tuple(self._entries)

    def __len__(self):
        return len(self._entries)
