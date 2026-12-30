"""The only door to the disk.

Paths are relative, ``/``-separated, and resolved under ``root``.

Every primitive change calls ``fault(op, path)`` first. If the hook raises, the
"process" is dead: the change does not happen, and every later change through
this object raises too (so ``except``/``finally`` clean-up cannot run, just as
after a real crash). A fresh ``FileSystem`` on the same root plays the part of
the restarted process.

``write`` and ``append`` are NOT atomic: the hook is called again when half of
the text is on disk, so a crash can leave a torn file. ``replace`` (rename,
overwriting the destination), ``remove``, ``mkdir`` and ``rmdir`` are atomic.
"""
import os

from .errors import ChangeError


class Dead(ChangeError):
    """A change was attempted after the simulated crash."""


class FileSystem:
    def __init__(self, root, fault=None):
        self.root = os.fspath(root)
        self.fault = fault
        self._dead = False

    def _abs(self, path):
        return os.path.join(self.root, *path.split("/")) if path else self.root

    def _point(self, op, path):
        if self._dead:
            raise Dead(f"{op} {path} after crash")
        if self.fault is not None:
            try:
                self.fault(op, path)
            except BaseException:
                self._dead = True
                raise

    # -- reading ---------------------------------------------------------

    def read(self, path):
        """The text of file ``path``; None if there is no such file."""
        try:
            with open(self._abs(path), encoding="utf-8", newline="") as fh:
                return fh.read()
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            return None

    def is_file(self, path):
        return os.path.isfile(self._abs(path))

    def is_dir(self, path):
        return os.path.isdir(self._abs(path))

    def listdir(self, path=""):
        try:
            return sorted(os.listdir(self._abs(path)))
        except (FileNotFoundError, NotADirectoryError):
            return []

    # -- changing --------------------------------------------------------

    def _put(self, op, path, text, mode):
        self._point(op, path)
        half = len(text) // 2
        with open(self._abs(path), mode, encoding="utf-8", newline="") as fh:
            fh.write(text[:half])
            fh.flush()
            self._point(op, path)
            fh.write(text[half:])

    def write(self, path, text):
        self._put("write", path, text, "w")

    def append(self, path, text):
        self._put("append", path, text, "a")

    def replace(self, src, dst):
        self._point("replace", dst)
        os.replace(self._abs(src), self._abs(dst))

    def remove(self, path):
        self._point("remove", path)
        os.remove(self._abs(path))

    def mkdir(self, path):
        self._point("mkdir", path)
        os.mkdir(self._abs(path))

    def rmdir(self, path):
        self._point("rmdir", path)
        os.rmdir(self._abs(path))

    def makedirs(self, path):
        """Create ``path`` and its missing parents."""
        done = ""
        for part in filter(None, path.split("/")):
            done = f"{done}/{part}" if done else part
            if not self.is_dir(done):
                self.mkdir(done)
