"""Accept the old names of renamed settings.

``upgrade`` rewrites one layer (the top level of a file, or the overrides) to
the current names before it is merged. When a layer has both the old and the
new name, the new one wins.
"""
import copy

RENAMED = {
    "database": "db",
    "db.hostname": "db.host",
    "plugin_list": "plugins",
    "log_level": "log.level",
}


def upgrade(layer):
    result = copy.deepcopy(layer)
    for old, new in RENAMED.items():
        for suffix in ("", "+"):
            found, value = _take(result, old + suffix)
            if found:
                _put(result, new + suffix, value)
    return result


def _take(tree, path):
    *parents, leaf = path.split(".")
    node = tree
    for part in parents:
        node = node.get(part)
        if not isinstance(node, dict):
            return False, None
    if leaf not in node:
        return False, None
    return True, node.pop(leaf)


def _put(tree, path, value):
    *parents, leaf = path.split(".")
    node = tree
    for part in parents:
        child = node.get(part)
        if child is None:
            child = node[part] = {}
        elif not isinstance(child, dict):
            return
        node = child
    if leaf not in node:
        node[leaf] = value
    elif isinstance(node[leaf], dict) and isinstance(value, dict):
        node[leaf] = {**value, **node[leaf]}
