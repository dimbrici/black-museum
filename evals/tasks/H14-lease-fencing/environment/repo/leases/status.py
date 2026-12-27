"""A small text dashboard of who holds what."""


def describe(manager, resource):
    lease = manager.current(resource)
    if lease is None:
        return f"{resource}: free"
    remaining = lease.expires_at - manager.clock.now()
    return f"{resource}: {lease.holder} (token {lease.token}, {remaining:.0f}s left)"


def report(manager, storage=None):
    """One line per known resource, with the number of stored values if asked."""
    lines = []
    for resource in manager.resources():
        line = describe(manager, resource)
        if storage is not None:
            line += f", {len(storage.names(resource))} values"
        lines.append(line)
    return "\n".join(lines)


def busy(manager):
    """Resources with a live lease."""
    return [r for r in manager.resources() if manager.current(r) is not None]
