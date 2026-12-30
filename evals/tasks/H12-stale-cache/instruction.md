# Fix stale permissions and prices without giving up the cache

Customers are seeing old prices and leavers keep access: `shopaccess.resolver.Resolver` caches answers and they go stale after changes made elsewhere (group changes, especially nested ones, the nightly sync, the back-office tools, promotions starting and ending).

Make the resolver keep the contract in its module docstring: **every `permissions`, `can` and `price` answer equals what an uncached computation would give at that moment**, after any sequence of calls to the public methods of `directory`, `acl`, `catalog`, `promotions`, `admin` and `sync.apply_snapshot`, and as the clock moves forward. The back office also edits the objects returned by `catalog.product()`, `catalog.category()` and `promotions.get()` directly (`price`, `category`, `parent`, `percent`, times, ...); that counts too.

Lookups run on every page render, so the cache has to stay useful. `resolver.stats` counts computed (not cached) answers, one per user for `permissions`/`can` and one per (user, sku) for `price`, and these must hold:

1. Repeating a lookup when nothing has changed computes nothing.
2. Changes to the catalog or to promotions never cause permissions to be computed again. Changes to grants never cause prices to be computed again.
3. A change to one user's own direct memberships, active flag or `user:` grants never causes another user's answers to be computed again.
4. The clock moving on causes nothing to be computed again unless it has passed a start time, end time or expiry of some membership, grant or promotion.

Public names and behaviour otherwise stay as documented. Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
