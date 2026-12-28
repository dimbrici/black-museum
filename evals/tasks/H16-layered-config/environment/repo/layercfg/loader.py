"""Collect the layers, merge them, validate the result."""
import os

from . import merge, migrate, sources as source_mod
from .config import Config
from .errors import MissingKeyError, ParseError, UnknownKeyError


class Loader:
    def __init__(self, schema, files=(), *, env=None, prefix="APP_", overrides=None,
                 strict=True):
        self.schema = schema
        self.files = tuple(source_mod.as_file(item) for item in files)
        self.env = env
        self.prefix = prefix
        self.overrides = overrides
        self.strict = strict

    def environment(self):
        return os.environ if self.env is None else self.env

    def layers(self):
        """Yield ``(source_name, layer)``, lowest first (defaults excluded)."""
        for item in self.files:
            data = source_mod.read_file(item)
            if data is None:
                continue
            yield f"file:{item.path}", self._upgrade(data, item.path)
        for name, layer in source_mod.env_entries(
                self.environment(), self.prefix, self.schema):
            yield f"env:{name}", layer
        if self.overrides:
            yield "override", migrate.upgrade(self.overrides)

    def _upgrade(self, data, path):
        try:
            return migrate.upgrade(data)
        except AttributeError:
            raise ParseError(f"{path}: cannot read renamed keys") from None

    def load(self):
        values = self.schema.defaults()
        found = {}
        merge.mark(found, "", values, "default")
        for name, layer in self.layers():
            merge.apply_layer(values, found, layer, name, self.schema)
        self._validate(values)
        return Config(values, found)

    def _validate(self, values, prefix=""):
        for key, value in values.items():
            path = prefix + key
            if self.strict and not self.schema.knows(path):
                raise UnknownKeyError(f"unknown setting: {path}")
            self.schema.check(path, value)
            if isinstance(value, dict) and self.schema.is_section(path):
                self._validate(value, path + ".")
        if not prefix:
            self._require(values)

    def _require(self, values):
        for key, field in self.schema.fields.items():
            if not field.required:
                continue
            node = values
            for part in key.split("."):
                if not isinstance(node, dict) or part not in node:
                    raise MissingKeyError(f"required setting missing: {key}")
                node = node[part]
