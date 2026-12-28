"""Removes temporary values left behind by jobs that died."""
from .errors import LeaseHeld, StaleLease

TEMP_PREFIX = "tmp-"


class Janitor:
    """Sweeps one resource at a time, under that resource's lease."""

    def __init__(self, manager, storage, name="janitor"):
        self.manager = manager
        self.storage = storage
        self.name = name

    def sweep(self, resource):
        """Delete temporary values; return the names removed."""
        try:
            lease = self.manager.acquire(resource, self.name)
        except LeaseHeld:
            return []
        removed = []
        for name in self.storage.names(resource):
            if not name.startswith(TEMP_PREFIX):
                continue
            try:
                if self.storage.delete(lease, name):
                    removed.append(name)
            except StaleLease:
                return removed
        self.manager.release(lease)
        return removed

    def sweep_all(self):
        return {r: self.sweep(r) for r in self.manager.resources()}
