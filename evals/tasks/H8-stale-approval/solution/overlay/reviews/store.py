"""Storage for change requests and the target branch they merge into."""
import copy

from .errors import InvalidState, NotFound
from .models import OPEN


class Store:
    """Keeps change requests. ``get`` hands out copies; ``save`` writes back."""

    def __init__(self):
        self._items = {}
        self._next_id = 1

    def new_id(self):
        cr_id = self._next_id
        self._next_id += 1
        return cr_id

    def add(self, cr):
        self._items[cr.id] = copy.deepcopy(cr)

    def get(self, cr_id):
        try:
            return copy.deepcopy(self._items[cr_id])
        except KeyError:
            raise NotFound(f"no change request {cr_id}") from None

    def save(self, cr, actor=None, action="update", now=0.0):
        """Persist ``cr``. Every modification goes through here."""
        if cr.id not in self._items:
            raise NotFound(f"no change request {cr.id}")
        old = self._items[cr.id]
        if old.state != OPEN:
            raise InvalidState(f"change request {cr.id} is {old.state}")
        if old.files != cr.files and action not in ("rebase", "hooks"):
            cr.contributors.add(actor)
        cr.history.append((now, actor, action))
        self._items[cr.id] = copy.deepcopy(cr)

    def ids(self, state=None):
        return sorted(i for i, cr in self._items.items()
                      if state is None or cr.state == state)


class TargetBranch:
    """The branch changes are merged into: a mapping of path to text."""

    def __init__(self, files=None):
        self._files = dict(files or {})
        self.commits = []

    def read(self, path):
        """Return the text of ``path`` or None when it does not exist."""
        return self._files.get(path)

    def snapshot(self):
        return dict(self._files)

    def commit(self, changes, message):
        """Apply ``{path: text-or-None}`` as one commit."""
        for path, text in changes.items():
            if text is None:
                self._files.pop(path, None)
            else:
                self._files[path] = text
        self.commits.append((message, dict(changes)))
