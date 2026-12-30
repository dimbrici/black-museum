from shopaccess import Shop


def test_permission_and_price():
    shop = Shop(lambda: 0)
    shop.directory.add_user("ann")
    shop.directory.add_group("staff")
    shop.directory.add_user_to_group("ann", "staff")
    shop.acl.grant("group:staff", "checkout")
    shop.catalog.add_category("tools")
    shop.catalog.add_product("saw", 2500, "tools")
    assert shop.resolver.can("ann", "checkout")
    assert shop.resolver.price("ann", "saw") == 2500
