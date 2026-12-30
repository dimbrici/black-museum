"""Retrying calls to the outside world."""
from .gateway import GatewayTimeout, GatewayUnavailable

TRANSIENT = (GatewayUnavailable, GatewayTimeout)


def backoff(attempt, base=1.0, cap=30.0):
    """Seconds to wait after failed attempt number `attempt` (1, 2, ...)."""
    return min(cap, base * 2 ** (attempt - 1))


def call_with_retries(call, attempts, sleep):
    """Run `call(attempt)` until it works, for at most `attempts` tries.

    Only transient errors are retried; the last one is raised.
    """
    for attempt in range(1, attempts + 1):
        try:
            return call(attempt)
        except TRANSIENT:
            if attempt == attempts:
                raise
            sleep(backoff(attempt))
