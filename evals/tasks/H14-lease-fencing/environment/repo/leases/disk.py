"""A small durable key-value store shared by all service instances.

Keys are tuples of strings. Each `commit` is atomic: all of its operations
happen or none do. Nothing is atomic across two commits.
"""
import copy


class SimulatedCrash(Exception):
    """The process died; the commit that raised this was not applied."""


class Disk:
    def __init__(self):
        self._data = {}
        self._commits_left = None
        #: Called at the start of every commit; stands for the time a write takes
        #: to reach the disk, during which anything else may happen.
        self.delay = lambda: None

    # -- reading -----------------------------------------------------------

    def read(self, key, default=None):
        """Return a copy of the value stored under `key`."""
        if key not in self._data:
            return default
        return copy.deepcopy(self._data[key])

    def keys(self, prefix=()):
        """All keys that start with `prefix`, sorted."""
        size = len(prefix)
        return sorted(k for k in self._data if k[:size] == tuple(prefix))

    # -- writing -----------------------------------------------------------

    def commit(self, ops, guard=None):
        """Apply `ops` atomically.

        `ops` is a list of ("put", key, value) and ("delete", key) tuples.

        `guard`, if given, is called with no arguments atomically with the
        write: after any delay in reaching the disk and immediately before the
        operations are applied. If it raises, nothing is written and the
        exception reaches the caller. A check made before calling `commit` can
        be out of date by the time the write lands; a check made in the guard
        cannot. A guard must only read.
        """
        self.delay()
        if self._commits_left is not None:
            if self._commits_left <= 0:
                raise SimulatedCrash("process died before the commit")
        if guard is not None:
            guard()
        if self._commits_left is not None:
            self._commits_left -= 1
        for op in ops:
            if op[0] == "put":
                self._data[op[1]] = copy.deepcopy(op[2])
            elif op[0] == "delete":
                self._data.pop(op[1], None)
            else:
                raise ValueError(f"unknown operation: {op[0]!r}")

    def write(self, key, value):
        self.commit([("put", key, value)])

    def delete(self, key):
        self.commit([("delete", key)])

    # -- fault injection ---------------------------------------------------

    def crash_after(self, commits):
        """Let `commits` more commits succeed, then fail every later one."""
        self._commits_left = commits

    def restart(self):
        """Stop failing, as a restarted process would."""
        self._commits_left = None
