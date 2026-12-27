"""The loaded result."""
import copy

from .errors import MissingKeyError

_MISSING = object()


class Config:
    """Read-only view of merged settings.

    ``source(key)`` names the layer that set a value: ``"default"``,
    ``"file:<path>"``, ``"profile:<name>:<path>"``,
    ``"env:<VARIABLE>"`` or ``"override"``. For an appended
    list it is the highest layer that appended.
    """

    def __init__(self, values, sources):
        self._values = values
        self._sources = sources

    def _find(self, key):
        node = self._values
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return _MISSING
            node = node[part]
        return node

    def get(self, key, default=None):
        value = self._find(key)
        return default if value is _MISSING else copy.deepcopy(value)

    def __getitem__(self, key):
        value = self._find(key)
        if value is _MISSING:
            raise MissingKeyError(f"no value for {key}")
        return copy.deepcopy(value)

    def __contains__(self, key):
        return self._find(key) is not _MISSING

    def keys(self):
        """Dotted paths of all leaf values, sorted."""
        return sorted(self._sources)

    def source(self, key):
        try:
            return self._sources[key]
        except KeyError:
            raise MissingKeyError(f"no value for {key}") from None

    def section(self, key):
        value = self.get(key, {})
        return value if isinstance(value, dict) else {}

    def as_dict(self):
        return copy.deepcopy(self._values)
