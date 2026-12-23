"""workpool: a small thread pool with future-like handles.

See README.md for the exact behaviour.
"""
from .errors import PoolClosed
from .handle import Handle
from .pool import Pool

__all__ = ["Pool", "Handle", "PoolClosed"]
