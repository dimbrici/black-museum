"""Apply one layer on top of the values collected so far.

``values`` is the nested dict built from all lower layers and ``sources`` maps
the dotted path of every leaf in it to the name of the layer that set it. The
rules (deep merge, list replace, ``key+`` append, ``None`` unsets) are
described in the README. They only make sense against *all* lower layers, so
call ``apply_layer`` once per layer, lowest first.
"""
import copy

from .errors import TypeMismatchError


def apply_layer(values, sources, layer, source, schema, prefix=""):
    for key, value in layer.items():
        append = key.endswith("+")
        name = key[:-1] if append else key
        path = prefix + name
        if append:
            _append(values, sources, name, path, value, source)
        elif value is None:
            _unset(values, sources, name, path, schema)
        elif isinstance(value, dict):
            if not isinstance(values.get(name), dict):
                _forget(sources, path)
                values[name] = {}
                if not value:
                    sources[path] = source
            apply_layer(values[name], sources, value, source, schema, path + ".")
        else:
            _forget(sources, path)
            values[name] = copy.deepcopy(value)
            sources[path] = source


def _append(values, sources, name, path, value, source):
    if value is None:
        return
    current = values.get(name, [])
    if not isinstance(value, list) or not isinstance(current, list):
        raise TypeMismatchError(f"{path}: '+' needs a list on both sides")
    values[name] = current + copy.deepcopy(value)
    sources[path] = source


def _unset(values, sources, name, path, schema):
    values.pop(name, None)
    _forget(sources, path)
    default = schema.defaults()
    for part in path.split("."):
        if not isinstance(default, dict) or part not in default:
            return
        default = default[part]
    values[name] = default
    mark(sources, path, default, "default")


def mark(sources, path, value, source):
    """Record ``source`` for every leaf of ``value``."""
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            mark(sources, f"{path}.{key}" if path else key, inner, source)
    elif path:
        sources[path] = source


def _forget(sources, path):
    stem = path + "."
    for key in [k for k in sources if k == path or k.startswith(stem)]:
        del sources[key]
