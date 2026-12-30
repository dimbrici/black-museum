"""Human readable views of a loaded config, used by the CLI and by support."""
import json

MASK = "********"


def _is_secret(schema, key):
    field = schema.field(key)
    return field is not None and field.secret


def render(config, schema):
    """One ``key = value  (source)`` line per setting; secrets are masked."""
    lines = []
    for key in config.keys():
        value = MASK if _is_secret(schema, key) else json.dumps(config[key])
        lines.append(f"{key} = {value}  ({config.source(key)})")
    return "\n".join(lines)


def set_by_files(config):
    """Keys whose value came from a config file, sorted.

    Support uses this to tell which settings a user has to edit on disk.
    """
    return [key for key in config.keys()
            if config.source(key).startswith(("file:", "profile:"))]


def changed_from_default(config):
    """Keys that some layer above the defaults set, sorted."""
    return [key for key in config.keys() if config.source(key) != "default"]
