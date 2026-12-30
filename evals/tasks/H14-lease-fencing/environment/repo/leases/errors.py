"""Exceptions raised by the package."""


class LeaseError(Exception):
    """Base class for lease problems."""


class LeaseHeld(LeaseError):
    """Somebody else holds a live lease on the resource."""

    def __init__(self, resource, holder):
        super().__init__(f"{resource!r} is held by {holder!r}")
        self.resource = resource
        self.holder = holder


class StaleLease(LeaseError):
    """The lease presented is no longer good: expired, released or superseded.

    Every refusal of an outdated holder, by the manager or by storage, raises
    this class, so callers have one thing to catch.
    """

    def __init__(self, resource, token):
        super().__init__(f"lease on {resource!r} with token {token} is stale")
        self.resource = resource
        self.token = token
