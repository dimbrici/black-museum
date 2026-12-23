"""Exceptions raised by workpool."""


class PoolClosed(RuntimeError):
    """Raised by Pool.submit (and Pool.map) once the pool has been shut down."""
