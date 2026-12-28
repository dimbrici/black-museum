import pytest

from shopaccess import NotAllowed, Shop, UnknownName, checkout, sync
from shopaccess.promotions import Promotion


class Clock:
    now = 100

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def shop(clock):
    s = Shop(clock)
    d = s.directory
    for u in ("ann", "bob"):
        d.add_user(u)
    for g in ("staff", "buyers", "leads", "vip"):
        d.add_group(g)
    d.add_subgroup("staff", "buyers")
    d.add_user_to_group("ann", "buyers")
    d.add_user_to_group("bob", "staff")
    s.acl.grant("group:staff", "checkout")
    s.catalog.add_category("all")
    s.catalog.add_category("tools", "all")
    s.catalog.add_category("garden", "all")
    s.catalog.add_product("saw", 1000, "tools")
    s.catalog.add_product("hose", 500, "garden")
    s.promotions.add(Promotion("staff10", 10, 0, 10_000, group="staff"))
    return s


def see(shop, user="ann", sku="saw"):
    return shop.resolver.can(user, "checkout"), shop.resolver.price(user, sku)


def test_membership_removed(shop):
    assert see(shop) == (True, 900)
    shop.directory.remove_user_from_group("ann", "buyers")
    assert see(shop) == (False, 1000)


def test_nesting_changes(shop):
    assert see(shop) == (True, 900)
    shop.directory.remove_subgroup("staff", "buyers")
    assert see(shop) == (False, 1000)
    shop.directory.add_subgroup("leads", "buyers")
    shop.directory.add_subgroup("staff", "leads")
    assert see(shop) == (True, 900)


def test_group_deleted(shop):
    assert see(shop) == (True, 900)
    shop.directory.remove_group("buyers")
    assert see(shop) == (False, 1000)


def test_unnested_group_deleted(shop):
    shop.directory.add_user_to_group("ann", "vip")
    shop.acl.grant("group:vip", "preview")
    assert shop.resolver.can("ann", "preview")
    shop.directory.remove_group("vip")
    assert not shop.resolver.can("ann", "preview")


def test_nightly_sync(shop):
    assert see(shop) == (True, 900)
    assert see(shop, "bob") == (True, 900)
    sync.apply_snapshot(shop.directory, {"staff": ["ann"], "buyers": []})
    assert see(shop) == (True, 900)
    assert see(shop, "bob") == (False, 1000)
    sync.apply_snapshot(shop.directory, {"staff": []})
    assert see(shop) == (False, 1000)


def test_sync_makes_membership_permanent(shop, clock):
    shop.directory.add_user_to_group("bob", "staff", expires_at=200)
    assert see(shop, "bob") == (True, 900)
    sync.apply_snapshot(shop.directory, {"staff": ["bob"]})
    clock.now = 300
    assert see(shop, "bob") == (True, 900)


def test_active_flag_and_offboard(shop):
    assert see(shop) == (True, 900)
    shop.directory.set_active("ann", False)
    assert see(shop) == (False, 1000)
    shop.directory.set_active("ann", True)
    assert see(shop) == (True, 900)
    shop.admin.offboard("ann")
    assert see(shop) == (False, 1000)


def test_user_removed_and_recreated(shop):
    assert see(shop) == (True, 900)
    shop.directory.remove_user("ann")
    assert see(shop) == (False, 1000)
    shop.directory.add_user("ann")
    assert see(shop) == (False, 1000)
    shop.directory.add_user_to_group("ann", "staff")
    assert see(shop) == (True, 900)


def test_grant_deny_revoke(shop):
    assert shop.resolver.permissions("ann") == {"checkout"}
    shop.acl.grant("user:ann", "checkout", effect="deny")
    assert shop.resolver.permissions("ann") == set()
    shop.acl.revoke("user:ann", "checkout")
    shop.acl.revoke("group:staff", "checkout")
    assert shop.resolver.permissions("ann") == set()


def test_returned_set_is_a_copy(shop):
    shop.resolver.permissions("ann").add("admin")
    shop.resolver.permissions("ann").add("root")
    assert shop.resolver.permissions("ann") == {"checkout"}


def test_membership_and_grant_expiry(shop, clock):
    shop.directory.add_user_to_group("ann", "vip", expires_at=200)
    shop.acl.grant("group:vip", "preview")
    shop.acl.grant("user:ann", "export", expires_at=150)
    shop.promotions.add(Promotion("vip", 30, 0, 10_000, group="vip"))
    assert shop.resolver.permissions("ann") == {"checkout", "preview", "export"}
    assert shop.resolver.price("ann", "saw") == 700
    clock.now = 150
    assert shop.resolver.permissions("ann") == {"checkout", "preview"}
    clock.now = 200
    assert shop.resolver.permissions("ann") == {"checkout"}
    assert shop.resolver.price("ann", "saw") == 900


def test_promotion_window(shop, clock):
    shop.promotions.add(Promotion("flash", 50, 200, 300))
    assert shop.resolver.price("ann", "saw") == 900
    clock.now = 200
    assert shop.resolver.price("ann", "saw") == 500
    clock.now = 300
    assert shop.resolver.price("ann", "saw") == 900


def test_promotion_edits(shop):
    assert see(shop)[1] == 900
    shop.promotions.get("staff10").percent = 20
    assert see(shop)[1] == 800
    shop.admin.reschedule_promotion("staff10", 500, 600)
    assert see(shop)[1] == 1000
    shop.promotions.get("staff10").starts_at = 0
    assert see(shop)[1] == 800
    shop.promotions.get("staff10").group = "vip"
    assert see(shop)[1] == 1000
    shop.promotions.get("staff10").group = None
    assert see(shop)[1] == 800
    shop.promotions.remove("staff10")
    assert see(shop)[1] == 1000


def test_catalog_edits(shop):
    shop.promotions.add(Promotion("garden", 50, 0, 10_000, category="garden"))
    assert see(shop)[1] == 900
    shop.catalog.set_price("saw", 2000)
    assert see(shop)[1] == 1800
    shop.admin.reprice_category("all", 10)
    assert see(shop)[1] == 1980
    shop.catalog.product("saw").price = 1000
    assert see(shop)[1] == 900
    shop.admin.move_category("tools", "garden")
    assert see(shop)[1] == 500
    shop.catalog.category("tools").parent = "all"
    assert see(shop)[1] == 900
    shop.catalog.product("saw").category = "garden"
    assert see(shop)[1] == 500
    shop.catalog.add_product("saw", 40, "tools")
    assert see(shop)[1] == 36


def test_merge_groups(shop, clock):
    shop.directory.add_user_to_group("ann", "vip", expires_at=200)
    shop.acl.grant("group:leads", "preview")
    assert not shop.resolver.can("ann", "preview")
    shop.admin.merge_groups("vip", "leads")
    assert shop.resolver.can("ann", "preview")
    clock.now = 200
    assert not shop.resolver.can("ann", "preview")


def test_checkout_after_changes(shop):
    assert checkout.quote(shop.resolver, "ann", {"saw": 2})["total"] == 1800
    shop.catalog.set_price("saw", 100)
    assert checkout.quote(shop.resolver, "ann", {"saw": 2})["total"] == 180
    shop.directory.remove_subgroup("staff", "buyers")
    with pytest.raises(NotAllowed):
        checkout.quote(shop.resolver, "ann", {"saw": 2})


def warm(shop):
    for u in ("ann", "bob"):
        shop.resolver.permissions(u)
        shop.resolver.price(u, "saw")
        shop.resolver.price(u, "hose")
    return dict(shop.resolver.stats)


def delta(shop, before):
    after = warm(shop)
    return after["permissions"] - before["permissions"], after["prices"] - before["prices"]


def test_repeat_computes_nothing(shop):
    assert delta(shop, warm(shop)) == (0, 0)


def test_catalog_and_promotions_keep_permissions(shop):
    before = warm(shop)
    shop.catalog.set_price("saw", 1)
    shop.admin.move_category("tools", "garden")
    shop.promotions.add(Promotion("p", 5, 0, 500))
    shop.admin.reschedule_promotion("p", 0, 600)
    assert delta(shop, before)[0] == 0


def test_grants_keep_prices(shop):
    before = warm(shop)
    shop.acl.grant("group:staff", "refund")
    shop.acl.grant("user:ann", "export", expires_at=900)
    shop.acl.revoke("group:staff", "checkout")
    assert delta(shop, before)[1] == 0


@pytest.mark.parametrize("change", [
    lambda s: s.directory.add_user_to_group("ann", "vip"),
    lambda s: s.directory.remove_user_from_group("ann", "buyers"),
    lambda s: s.directory.set_active("ann", False),
    lambda s: s.acl.grant("user:ann", "export"),
    lambda s: s.admin.offboard("ann"),
    lambda s: sync.apply_snapshot(s.directory, {"buyers": [], "staff": ["bob"]}),
], ids=["join", "leave", "deactivate", "grant", "offboard", "sync"])
def test_one_users_change_keeps_the_others(shop, change):
    warm(shop)
    change(shop)
    before = dict(shop.resolver.stats)
    shop.resolver.permissions("bob")
    shop.resolver.price("bob", "saw")
    shop.resolver.price("bob", "hose")
    assert shop.resolver.stats == before


def test_clock_without_boundary_computes_nothing(shop, clock):
    shop.directory.add_user_to_group("ann", "vip", expires_at=5000)
    shop.promotions.add(Promotion("later", 5, 4000, 6000))
    before = warm(shop)
    clock.now = 3999
    assert delta(shop, before) == (0, 0)


def test_unknown_product(shop):
    with pytest.raises(UnknownName):
        shop.resolver.price("ann", "nope")
