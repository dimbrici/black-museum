"""An in-memory filesystem with fault injection.

Paths are '/'-separated and relative. Directories exist implicitly. Each
`write` and `delete` is atomic; a process can die between any two of them.
"""
import fnmatch


class SimulatedCrash(Exception):
    """The process died; the change that raised this was not made."""


class MemoryFS:
    def __init__(self, files=None):
        self._files = dict(files or {})
        self._changes_left = None

    def read(self, path):
        try:
            return self._files[path]
        except KeyError:
            raise FileNotFoundError(path) from None

    def exists(self, path):
        return path in self._files

    def files(self):
        """Every file path, sorted."""
        return sorted(self._files)

    def write(self, path, text):
        self._change()
        self._files[path] = text

    def delete(self, path):
        """Remove a file; removing a missing file does nothing."""
        self._change()
        self._files.pop(path, None)

    def crash_after(self, changes):
        """Let `changes` more writes or deletes succeed, then fail."""
        self._changes_left = changes

    def restart(self):
        """Stop failing, as a restarted process would."""
        self._changes_left = None

    def _change(self):
        if self._changes_left is None:
            return
        if self._changes_left <= 0:
            raise SimulatedCrash("process died")
        self._changes_left -= 1


def match(path, pattern):
    """Glob match where '*' and '?' never cross a '/'."""
    parts, pats = path.split("/"), pattern.split("/")
    if len(parts) != len(pats):
        return False
    return all(fnmatch.fnmatchcase(p, q) for p, q in zip(parts, pats))


def dirname(path):
    return path.rpartition("/")[0]


def join(directory, name):
    return f"{directory}/{name}" if directory else name


def stem(path):
    name = path.rpartition("/")[2]
    head, dot, _ = name.rpartition(".")
    return head if dot and head else name
