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
from .errors import RecoveryConflict
from .history import History
from .journal import Journal
from .validate import plan

TMP = ".ck/file.tmp"


class Applier:
    def __init__(self, fs):
        self.fs = fs
        self.journal = Journal(fs)
        self.history = History(fs)

    def apply(self, changeset):
        self.recover()
        if self.history.contains(changeset.id):
            return "skipped"
        changes = plan(self.fs, changeset)
        self.journal.begin(changeset.id, changes)
        self._finish(changeset.id, changes)
        return "applied"

    def recover(self):
        pending = self.journal.load()
        if pending is None:
            self._clean()
            return None
        changeset_id, changes = pending
        if self.history.contains(changeset_id):
            self._clean()
            self.journal.clear()
            return None
        edited = [p for p, (before, after) in changes.items()
                  if self.fs.read(p) not in (before, after)]
        if edited:
            raise RecoveryConflict(edited)
        self._clean()
        self._finish(changeset_id, changes)
        return changeset_id

    def _finish(self, changeset_id, changes):
        # removals first: a file may have to make way for a directory
        for path, (_, after) in changes.items():
            if after is None:
                if self.fs.is_file(path):
                    self.fs.remove(path)
                self._prune(path)
        for path, (_, after) in changes.items():
            if after is not None and self.fs.read(path) != after:
                self._place(path, after)
        self.history.record(changeset_id)
        self.journal.clear()

    def _place(self, path, text):
        parent = path.rpartition("/")[0]
        self.fs.makedirs(parent)
        if self.fs.is_dir(path):
            self.fs.rmdir(path)
        self.fs.write(TMP, text)
        self.fs.replace(TMP, path)

    def _clean(self):
        for name in self.fs.listdir(".ck"):
            if name.endswith(".tmp"):
                self.fs.remove(f".ck/{name}")

    def _prune(self, path):
        parent = path.rpartition("/")[0]
        while parent:
            if self.fs.is_dir(parent):
                if self.fs.listdir(parent):
                    return
                self.fs.rmdir(parent)
            parent = parent.rpartition("/")[0]
