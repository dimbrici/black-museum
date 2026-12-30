"""Effective permissions and prices.

Contract: every answer is the one an uncached computation would give at the
moment of the call, whatever was changed since the last call and however it was
changed (through these classes, the back-office tools or the sync).

Permissions: an inactive or unknown user has none. Otherwise the user has a
permission if some unexpired grant to them or to a group they belong to allows
it and none of those denies it.

Price: the list price less the best running promotion that applies, rounded
half-up to a cent. An inactive or unknown user only gets promotions that are not
limited to a group.
"""


class Resolver:
    def __init__(self, directory, acl, catalog, promotions, clock):
        self.directory = directory
        self.acl = acl
        self.catalog = catalog
        self.promotions = promotions
        self.clock = clock
        #: how many answers were computed rather than served from the cache
        self.stats = {"permissions": 0, "prices": 0}
        self._permissions = {}
        self._prices = {}

    def permissions(self, user):
        """A new set of the user's effective permissions."""
        if user not in self._permissions:
            self._permissions[user] = self._compute_permissions(user)
        return self._permissions[user]

    def can(self, user, permission):
        return permission in self.permissions(user)

    def price(self, user, sku):
        """What `user` pays for one unit of `sku`, in cents."""
        key = (user, sku)
        if key not in self._prices:
            self._prices[key] = self._compute_price(user, sku)
        return self._prices[key]

    def invalidate(self, user=None):
        """Drop cached answers, for one user or for everybody."""
        if user is None:
            self._permissions.clear()
            self._prices.clear()
        else:
            self._permissions.pop(user, None)

    def _groups(self, user, now):
        if not self.directory.is_active(user):
            return set()
        return self.directory.groups_of(user, now)

    def _compute_permissions(self, user):
        self.stats["permissions"] += 1
        if not self.directory.is_active(user):
            return set()
        now = self.clock()
        subjects = {f"user:{user}"} | {f"group:{g}" for g in self._groups(user, now)}
        allowed, denied = set(), set()
        for grant in self.acl.grants():
            if grant.subject not in subjects:
                continue
            if grant.expires_at is not None and now >= grant.expires_at:
                continue
            (allowed if grant.effect == "allow" else denied).add(grant.permission)
        return allowed - denied

    def _compute_price(self, user, sku):
        self.stats["prices"] += 1
        product = self.catalog.product(sku)
        now = self.clock()
        groups = self._groups(user, now)
        categories = set(self.catalog.path(product.category))
        best = 0
        for promo in self.promotions.all():
            if not promo.starts_at <= now < promo.ends_at:
                continue
            if promo.group is not None and promo.group not in groups:
                continue
            if promo.category is not None and promo.category not in categories:
                continue
            best = max(best, promo.percent)
        return (product.price * (100 - best) + 50) // 100
