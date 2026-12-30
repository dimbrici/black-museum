"""Schema: which keys exist, their types and defaults.

Keys are dotted paths (``db.port``). A field of type ``dict`` is open: any keys
below it are allowed (useful for labels and the like).
"""
import copy
from dataclasses import dataclass

from .errors import TypeMismatchError

_NO_DEFAULT = object()
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Field:
    type: type
    default: object = _NO_DEFAULT
    required: bool = False
    secret: bool = False
    help: str = ""

    @property
    def has_default(self):
        return self.default is not _NO_DEFAULT


class Schema:
    def __init__(self, fields):
        self.fields = dict(fields)

    def field(self, key):
        return self.fields.get(key)

    def is_section(self, key):
        """True when declared keys live below ``key``."""
        stem = key + "."
        return any(name.startswith(stem) for name in self.fields)

    def is_open(self, key):
        """True when ``key`` is, or is inside, a ``dict`` field."""
        parts = key.split(".")
        for end in range(1, len(parts) + 1):
            field = self.fields.get(".".join(parts[:end]))
            if field is not None and field.type is dict:
                return True
        return False

    def knows(self, key):
        return key in self.fields or self.is_section(key) or self.is_open(key)

    def defaults(self):
        """A fresh nested dict holding every declared default."""
        tree = {}
        for key, field in self.fields.items():
            if not field.has_default:
                continue
            *parents, leaf = key.split(".")
            node = tree
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = copy.deepcopy(field.default)
        return tree

    def check(self, key, value):
        """Raise TypeMismatchError unless ``value`` fits the field at ``key``."""
        field = self.fields.get(key)
        if field is None or value is None:
            return
        wanted = field.type
        ok = isinstance(value, wanted)
        if wanted in (int, float) and isinstance(value, bool):
            ok = False
        if wanted is float and type(value) is int:
            ok = True
        if not ok:
            raise TypeMismatchError(
                f"{key}: expected {wanted.__name__}, got {type(value).__name__}")

    def parse_text(self, key, text):
        """Convert the text of an environment variable to the declared type."""
        field = self.fields.get(key)
        if field is None or field.type is str:
            return text
        if field.type is bool:
            lowered = text.strip().lower()
            if lowered in _TRUE:
                return True
            if lowered in _FALSE:
                return False
            raise TypeMismatchError(f"{key}: not a boolean: {text!r}")
        if field.type in (int, float):
            try:
                return field.type(text)
            except ValueError:
                raise TypeMismatchError(f"{key}: not a number: {text!r}") from None
        if field.type is list:
            return [part.strip() for part in text.split(",") if part.strip()]
        raise TypeMismatchError(f"{key}: cannot be set from the environment")
