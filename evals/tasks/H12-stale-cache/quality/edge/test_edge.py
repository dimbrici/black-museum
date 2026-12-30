from shopaccess import Shop, audit
from shopaccess.promotions import Promotion


def make():
    box = [0]
    s = Shop(lambda: box[0])
    s.directory.add_user("ann")
    for g in ("a", "b", "c"):
        s.directory.add_group(g)
    s.catalog.add_category("x")
    s.catalog.add_product("p", 999, "x")
    return s, box


def test_grant_to_user_added_later():
    s, _ = make()
    assert audit.holders(s, "k") == []
    s.acl.grant("user:zed", "k")
    assert not s.resolver.can("zed", "k")
    s.directory.add_user("zed")
    assert s.resolver.can("zed", "k")


def test_offboard_then_reactivate():
    s, _ = make()
    s.acl.grant("user:ann", "k")
    assert s.resolver.can("ann", "k")
    s.admin.offboard("ann")
    s.directory.set_active("ann", True)
    assert not s.resolver.can("ann", "k")


def test_removed_group_in_chain():
    s, _ = make()
    s.directory.add_subgroup("a", "b")
    s.directory.add_subgroup("b", "c")
    s.directory.add_user_to_group("ann", "c")
    s.acl.grant("group:a", "k")
    assert s.resolver.can("ann", "k")
    s.directory.remove_group("b")
    assert not s.resolver.can("ann", "k")


def test_expiry_replaced_and_rounding():
    s, box = make()
    s.directory.add_user_to_group("ann", "a", expires_at=10)
    s.promotions.add(Promotion("h", 50, 0, 100, group="a"))
    assert s.resolver.price("ann", "p") == 500
    s.directory.add_user_to_group("ann", "a", expires_at=30)
    box[0] = 20
    assert s.resolver.price("ann", "p") == 500
    box[0] = 30
    assert s.resolver.price("ann", "p") == 999
