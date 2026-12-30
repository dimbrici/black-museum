"""Keep loaded configs until one of their inputs changes."""
import os


def _stamp(path):
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return None
    return info.st_mtime_ns, info.st_size


def fingerprint(loader):
    """Everything that decides what ``loader.load()`` returns."""
    env = loader.environment()
    return (
        id(loader.schema),
        tuple((item.path, item.required, _stamp(item.path)) for item in loader.files),
        loader.prefix,
        tuple(sorted((k, v) for k, v in env.items() if k.startswith(loader.prefix))),
        repr(loader.overrides),
        loader.strict,
        loader.selected_profile(),
    )


class ConfigCache:
    def __init__(self):
        self._entries = {}
        self.hits = 0
        self.misses = 0

    def load(self, loader):
        key = fingerprint(loader)
        if key in self._entries:
            self.hits += 1
        else:
            self.misses += 1
            self._entries[key] = loader.load()
        return self._entries[key]

    def clear(self):
        self._entries.clear()
