"""The journal of the change set being applied: ``.ck/journal``."""
import json

from .model import ANY, Append, ChangeSet, Delete, Rename, Write

PATH = ".ck/journal"
_KINDS = {"write": Write, "delete": Delete, "rename": Rename, "append": Append}


def encode_op(op):
    data = {"kind": type(op).__name__.lower()}
    for name in op.__dataclass_fields__:
        value = getattr(op, name)
        if value is not ANY:
            data[name] = value
    return data


def decode_op(data):
    data = dict(data)
    return _KINDS[data.pop("kind")](**data)


class Journal:
    def __init__(self, fs):
        self.fs = fs

    def begin(self, changeset):
        self.fs.makedirs(".ck")
        self._store(changeset, done=0)

    def progress(self, changeset, done):
        self._store(changeset, done)

    def _store(self, changeset, done):
        body = {"id": changeset.id, "done": done,
                "ops": [encode_op(o) for o in changeset.ops]}
        self.fs.write(PATH, json.dumps(body))

    def load(self):
        """Return ``(changeset, done)`` or None when nothing is pending."""
        text = self.fs.read(PATH)
        if text is None:
            return None
        body = json.loads(text)
        ops = [decode_op(o) for o in body["ops"]]
        return ChangeSet(body["id"], ops), body["done"]

    def clear(self):
        self.fs.remove(PATH)
