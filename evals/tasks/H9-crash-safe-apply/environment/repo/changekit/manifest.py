"""Read a change set from its JSON manifest."""
import json

from .journal import decode_op
from .model import ChangeSet


def loads(text):
    data = json.loads(text)
    try:
        return ChangeSet(data["id"], [decode_op(o) for o in data["ops"]])
    except (KeyError, TypeError) as exc:
        raise ValueError(f"bad manifest: {exc}") from None
