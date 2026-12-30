"""Granting, renewing and releasing leases.

All state is kept on the disk, so any number of `LeaseManager` instances (one
per service instance, or a new one after a restart) behave as one.

The rules:

* A lease is live while ``clock.now() < expires_at``; at `expires_at` it is over.
* At most one live lease exists per resource.
* Fencing tokens of a resource only ever go up (see `models.Lease`).
* A lease that is over, released or superseded never becomes good again.
"""
from .errors import LeaseHeld, StaleLease
from .models import Lease, check_resource_name


class LeaseManager:
    def __init__(self, disk, clock, ttl=30.0):
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        self.disk = disk
        self.clock = clock
        self.ttl = ttl
        self._tokens = {}

    def _load(self, resource):
        return self.disk.read(("lease", resource))

    def _last_token(self, resource):
        if resource not in self._tokens:
            self._tokens[resource] = self.disk.read(("token", resource), 0)
        return self._tokens[resource]

    def _lease(self, resource, record):
        return Lease(resource, record["holder"], record["token"], record["expires_at"])

    def acquire(self, resource, holder):
        """Grant `resource` to `holder` for `ttl` seconds and return the Lease.

        Raises LeaseHeld while another holder's lease is live. A holder that
        asks again while its own lease is live (for example because it did not
        see the first answer) gets that same lease back: same token, same
        expiry.
        """
        check_resource_name(resource)
        record = self._load(resource)
        now = self.clock.now()
        if record and record["holder"] != holder and record["expires_at"] > now:
            raise LeaseHeld(resource, record["holder"])
        token = self._last_token(resource) + 1
        record = {"holder": holder, "token": token, "expires_at": now + self.ttl}
        self.disk.write(("lease", resource), record)
        self.disk.write(("token", resource), token)
        self._tokens[resource] = token
        return self._lease(resource, record)

    def renew(self, lease):
        """Extend a live lease to now + ttl and return it with the new expiry.

        Raises StaleLease if the lease is over, released or superseded.
        """
        record = self._load(lease.resource)
        if not record or record["holder"] != lease.holder:
            raise StaleLease(lease.resource, lease.token)
        record["expires_at"] = self.clock.now() + self.ttl
        self.disk.write(("lease", lease.resource), record)
        return self._lease(lease.resource, record)

    def release(self, lease):
        """Give up a lease.

        Returns True if this call freed the resource. Releasing a lease that is
        over, already released or superseded does nothing and returns False.
        """
        record = self._load(lease.resource)
        if not record or record["holder"] != lease.holder:
            return False
        self.disk.delete(("lease", lease.resource))
        return True

    def current(self, resource):
        """The live Lease on `resource`, or None."""
        record = self._load(resource)
        if record is None:
            return None
        return self._lease(resource, record)

    def resources(self):
        """Every resource that has ever been leased, sorted."""
        return [key[1] for key in self.disk.keys(("token",))]
