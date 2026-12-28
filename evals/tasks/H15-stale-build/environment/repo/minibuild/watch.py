"""Rebuild when something needs it."""


class Watcher:
    """Call `tick` whenever files may have changed."""

    def __init__(self, builder):
        self.builder = builder
        self.builds = 0

    def tick(self):
        """Build if there is anything to do; return the BuildResult or None."""
        if self.builder.plan().is_empty():
            return None
        self.builds += 1
        return self.builder.build()

    def run(self, changes):
        """Apply each change (a callable) and tick after it."""
        results = []
        for change in changes:
            change()
            results.append(self.tick())
        return results
