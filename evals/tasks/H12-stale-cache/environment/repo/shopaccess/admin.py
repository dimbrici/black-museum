"""Back-office operations used by the staff console."""
from .errors import CycleError


class Admin:
    def __init__(self, directory, acl, catalog, promotions, resolver):
        self.directory = directory
        self.acl = acl
        self.catalog = catalog
        self.promotions = promotions
        self.resolver = resolver

    def offboard(self, user):
        """Deactivate a leaver and drop their personal grants."""
        self.directory.set_active(user, False)
        self.acl.revoke_all(f"user:{user}")
        self.resolver.invalidate(user)

    def merge_groups(self, source, target):
        """Move the direct users of `source` into `target`, then delete `source`.

        A user who is already in `target` keeps the membership that lasts longer.
        """
        theirs = self.directory.direct_members(target)
        for user, expires_at in self.directory.direct_members(source).items():
            if user in theirs:
                if theirs[user] is None:
                    continue
                if expires_at is not None:
                    expires_at = max(expires_at, theirs[user])
            self.directory.add_user_to_group(user, target, expires_at)
        self.directory.remove_group(source)

    def reprice_category(self, category, percent):
        """Raise (or with a negative `percent`, lower) list prices in a category tree."""
        changed = 0
        for product in self.catalog.products():
            if category in self.catalog.path(product.category):
                product.price = (product.price * (100 + percent) + 50) // 100
                changed += 1
        return changed

    def move_category(self, name, new_parent):
        if new_parent is not None and name in self.catalog.path(new_parent):
            raise CycleError(f"{new_parent} is inside {name}")
        self.catalog.category(name).parent = new_parent

    def reschedule_promotion(self, promo_id, starts_at, ends_at):
        promo = self.promotions.get(promo_id)
        promo.starts_at, promo.ends_at = starts_at, ends_at
