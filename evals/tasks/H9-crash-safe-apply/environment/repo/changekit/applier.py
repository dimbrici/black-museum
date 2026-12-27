"""Apply change sets.

Guarantees
----------
* The operations of a change set take effect in order, each seeing the result
  of the ones before it, exactly as if run one at a time (so renames may be
  chained or used to swap two files, and a file may be replaced by a directory
  of the same name or the other way round).
* All or nothing: if any operation cannot be applied, ``apply`` raises
  ``PreconditionFailed`` and the workspace is left untouched.
* The process may die at any single write, including in the middle of one, and
  including during ``recover``. After ``recover`` returns, the user files are
  exactly as before the ``apply`` or exactly as after a complete one. If any
  user file had already been changed, it is "after".
* ``recover`` returns the id of the change set it completed, or None when it
  completed nothing.
* A file somebody else edited after the interruption is never overwritten: if a
  file the interrupted change set affects holds neither its old nor its new
  content, ``recover`` raises ``RecoveryConflict`` (naming those paths) and
  changes nothing at all. Once the file holds its old or new content again,
  ``recover`` succeeds.
* A change set id appears in ``History.applied()`` only when all its changes
  are in place, and only once. From then on it is complete: nothing re-applies
  it or checks its files again, and ``apply`` of the same id returns
  "skipped" without touching user files.
* ``apply`` first completes any interrupted change set (as ``recover`` would,
  with the same errors), then applies the new one and returns "applied".
* Directories needed by new files are created, and directories emptied by
  deleting or renaming are removed.
* All journals and temporary files live under ``.ck/``. After ``apply`` or
  ``recover`` returns, ``.ck/`` holds nothing but ``history``.
"""
from .history import History
from .journal import Journal
from .model import Append, Delete, Rename, Write
from .validate import check


class Applier:
    def __init__(self, fs):
        self.fs = fs
        self.journal = Journal(fs)
        self.history = History(fs)

    def apply(self, changeset):
        self.recover()
        if self.history.contains(changeset.id):
            return "skipped"
        check(self.fs, changeset)
        self.journal.begin(changeset)
        self._run(changeset, 0)
        return "applied"

    def recover(self):
        pending = self.journal.load()
        if pending is None:
            return None
        changeset, done = pending
        self._run(changeset, done)
        return changeset.id

    def _run(self, changeset, start):
        for index in range(start, len(changeset.ops)):
            self._do(changeset.ops[index])
            self.journal.progress(changeset, index + 1)
        self.history.record(changeset.id)
        self.journal.clear()

    def _do(self, op):
        fs = self.fs
        if isinstance(op, Write):
            self._parents(op.path)
            fs.write(op.path, op.content)
        elif isinstance(op, Append):
            fs.append(op.path, op.text)
        elif isinstance(op, Delete):
            fs.remove(op.path)
            self._prune(op.path)
        elif isinstance(op, Rename):
            self._parents(op.dst)
            fs.replace(op.src, op.dst)
            self._prune(op.src)

    def _parents(self, path):
        self.fs.makedirs(path.rpartition("/")[0])

    def _prune(self, path):
        parent = path.rpartition("/")[0]
        while parent and not self.fs.listdir(parent):
            self.fs.rmdir(parent)
            parent = parent.rpartition("/")[0]
