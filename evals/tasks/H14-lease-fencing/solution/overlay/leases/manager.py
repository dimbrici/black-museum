"""Granting, renewing and releasing leases.

All state is kept on the disk, so any number of `LeaseManager` instances (one
per service instance, or a new one after a restart) behave as one.

The rules:

* A lease is live while ``clock.now() < expires_at``; at `expires_at` it is over.
* At most one live lease exists per resource.
* Fencing tokens of a resource only ever go up (see `models.Lease`).
* A lease that is over, released or superseded never becomes good again.

Every write is guarded: what was read before the write is checked again at the
moment it lands.
"""
from .errors import LeaseHeld, StaleLease
from .models import Lease, check_resource_name


class _Changed(Exception):
    """Somebody else got in first; look again."""


class LeaseManager:
    def __init__(self, disk, clock, ttl=30.0):
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        self.disk = disk
        self.clock = clock
        self.ttl = ttl

    def _load(self, resource):
        return self.disk.read(("lease", resource))

    def _live(self, resource):
        record = self._load(resource)
        if record and self.clock.now() < record["expires_at"]:
            return record
        return None

    def _lease(self, resource, record):
        return Lease(resource, record["holder"], record["token"], record["expires_at"])

    def require(self, lease):
        """Return the live record behind `lease`, or raise StaleLease."""
        record = self._live(lease.resource)
        if record is None or record["token"] != lease.token:
            raise StaleLease(lease.resource, lease.token)
        return record

    def acquire(self, resource, holder):
        """Grant `resource` to `holder`; see the rules above."""
        check_resource_name(resource)
        while True:
            last = self.disk.read(("token", resource), 0)
            record = self._live(resource)
            if record:
                if record["holder"] != holder:
                    raise LeaseHeld(resource, record["holder"])
                return self._lease(resource, record)
            record = {
                "holder": holder,
                "token": last + 1,
                "expires_at": self.clock.now() + self.ttl,
            }

            def unchanged():
                if self.disk.read(("token", resource), 0) != last or self._live(resource):
                    raise _Changed()

            try:
                self.disk.commit(
                    [("put", ("token", resource), last + 1),
                     ("put", ("lease", resource), record)],
                    guard=unchanged,
                )
            except _Changed:
                continue
            return self._lease(resource, record)

    def renew(self, lease):
        """Extend a live lease to now + ttl and return it with the new expiry."""
        record = self.require(lease)
        record["expires_at"] = self.clock.now() + self.ttl
        self.disk.commit(
            [("put", ("lease", lease.resource), record)],
            guard=lambda: self.require(lease),
        )
        return self._lease(lease.resource, record)

    def release(self, lease):
        """Give up a lease; True if this call freed the resource."""
        try:
            self.require(lease)
            self.disk.commit(
                [("delete", ("lease", lease.resource))],
                guard=lambda: self.require(lease),
            )
        except StaleLease:
            return False
        return True

    def current(self, resource):
        """The live Lease on `resource`, or None."""
        record = self._live(resource)
        return None if record is None else self._lease(resource, record)

    def resources(self):
        """Every resource that has ever been leased, sorted."""
        return [key[1] for key in self.disk.keys(("token",))]
