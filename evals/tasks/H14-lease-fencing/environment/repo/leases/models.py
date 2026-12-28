"""Plain data types."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Lease:
    """A grant of `resource` to `holder`.

    `token` is the fencing token: for one resource every new grant gets a token
    strictly greater than every token granted before it, for as long as the disk
    lives. Renewing keeps the token. `expires_at` is when this grant ran out at
    the time the object was made; a later renewal moves the real expiry, and
    every Lease object carrying the current token stays good until then.
    """

    resource: str
    holder: str
    token: int
    expires_at: float


def check_resource_name(resource):
    """Resource names are non-empty strings without '/'."""
    if not isinstance(resource, str) or not resource or "/" in resource:
        raise ValueError(f"bad resource name: {resource!r}")
    return resource
