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
        stamp = (self.directory.user_versions.get(user), self.directory.nesting.get(), self.acl.version_of(user))
        return set(self._cached(self._permissions, user, stamp, lambda: self._compute_permissions(user)))

    def can(self, user, permission):
        return permission in self.permissions(user)

    def price(self, user, sku):
        """What `user` pays for one unit of `sku`, in cents."""
        product = self.catalog.product(sku)
        # the catalog and promotions are edited in place, so compare what they say
        stamp = (
            self.directory.user_versions.get(user), self.directory.nesting.get(),
            product.price, tuple(self.catalog.path(product.category)),
            tuple((p.percent, p.starts_at, p.ends_at, p.group, p.category) for p in self.promotions.all()),
        )
        return self._cached(self._prices, (user, sku), stamp, lambda: self._compute_price(user, sku))

    def invalidate(self, user=None):
        """Drop cached answers, for one user or for everybody."""
        if user is None:
            self._permissions.clear()
            self._prices.clear()
        else:
            self._permissions.pop(user, None)
            for key in [k for k in self._prices if k[0] == user]:
                del self._prices[key]

    def _cached(self, cache, key, stamp, compute):
        now = self.clock()
        entry = cache.get(key)
        if entry and entry[0] == stamp and now < entry[1]:
            return entry[2]
        value = compute()
        cache[key] = (stamp, self._next_boundary(now, cache is self._prices), value)
        return value

    def _next_boundary(self, now, pricing):
        times = self.directory.expiries()
        if pricing:
            times += [t for p in self.promotions.all() for t in (p.starts_at, p.ends_at)]
        else:
            times += [g.expires_at for g in self.acl.grants() if g.expires_at is not None]
        return min((t for t in times if t > now), default=float("inf"))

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
