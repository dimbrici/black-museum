# shopaccess

Who may do what, and who pays what, for the trade shop. Everything lives in
memory and is assembled by `shopaccess.app.Shop`:

    shop = Shop(clock)                      # clock() -> int, seconds
    shop.directory.add_user("ann")
    shop.directory.add_group("staff")
    shop.directory.add_user_to_group("ann", "staff")
    shop.acl.grant("group:staff", "checkout")
    shop.catalog.add_category("tools")
    shop.catalog.add_product("saw", 2500, "tools")
    shop.resolver.price("ann", "saw")

Lookups are on every page render, so `Resolver` caches them. The nightly
directory sync and the back-office tools (`admin.py`) change the same data.
