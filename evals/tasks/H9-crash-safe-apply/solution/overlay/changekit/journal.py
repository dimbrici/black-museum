"""The journal of the change set being applied: ``.ck/journal``.

It holds, for each affected path, the content before and after, and it is put
in place atomically: its appearance is the commit point.
"""
import json

from .model import ANY, Append, Delete, Rename, Write

PATH = ".ck/journal"
TMP = ".ck/journal.tmp"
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

    def begin(self, changeset_id, changes):
        self.fs.makedirs(".ck")
        self.fs.write(TMP, json.dumps({"id": changeset_id, "changes": changes}))
        self.fs.replace(TMP, PATH)

    def load(self):
        """Return ``(id, {path: [before, after]})`` or None."""
        text = self.fs.read(PATH)
        if text is None:
            return None
        body = json.loads(text)
        return body["id"], body["changes"]

    def clear(self):
        self.fs.remove(PATH)
