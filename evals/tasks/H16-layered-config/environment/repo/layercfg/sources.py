"""Where layers come from: JSON files and environment variables."""
import json
import os
from dataclasses import dataclass

from .errors import ParseError


@dataclass(frozen=True)
class File:
    """A config file. A missing optional file is skipped."""
    path: str
    required: bool = True


def as_file(item):
    return item if isinstance(item, File) else File(os.fspath(item))


def read_file(item):
    """The JSON object in ``item``, or None for a missing optional file."""
    try:
        with open(item.path, encoding="utf-8-sig") as handle:
            text = handle.read()
    except FileNotFoundError:
        if item.required:
            raise ParseError(f"{item.path}: file not found") from None
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise ParseError(f"{item.path}: {exc}") from None
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"{item.path}: line {exc.lineno}: {exc.msg}") from None
    if not isinstance(data, dict):
        raise ParseError(f"{item.path}: top level must be an object")
    return data


def env_entries(env, prefix, schema):
    """``(variable, layer)`` pairs for the variables that start with ``prefix``."""
    for name in sorted(env):
        if not name.startswith(prefix) or name == prefix:
            continue
        parts = name[len(prefix):].lower().split("__")
        key = ".".join(parts)
        layer = schema.parse_text(key, env[name])
        for part in reversed(parts):
            layer = {part: layer}
        yield name, layer
