"""Keeping a lease alive during long work."""


class Heartbeat:
    """Renews a lease once less than `margin` of its ttl is left.

    Call `tick` between steps of a long job and use the lease it returns.
    """

    def __init__(self, manager, margin=0.5):
        if not 0 < margin <= 1:
            raise ValueError("margin must be in (0, 1]")
        self.manager = manager
        self.margin = margin
        self.renewals = 0

    def due(self, lease):
        remaining = lease.expires_at - self.manager.clock.now()
        return remaining <= self.manager.ttl * self.margin

    def tick(self, lease):
        """Return a lease that is good to work with, or raise StaleLease."""
        if not self.due(lease):
            return lease
        renewed = self.manager.renew(lease)
        self.renewals += 1
        return renewed
