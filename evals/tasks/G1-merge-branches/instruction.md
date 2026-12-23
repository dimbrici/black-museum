You are in a git repo on branch `main`. It holds a small `inventory` package (`inventory/pricing.py`, `inventory/report.py`, `inventory/stock.py`, tests in `tests/`). Two branches were started from `main` and both change the price function in `inventory/pricing.py`:

- `feature-a` renames `compute` to `compute_total` (in every file that uses it) and adds a bulk discount.
- `feature-b` adds a handling fee, ignores non-positive quantities, and adds a new module `inventory/restock.py` that calls `compute`.

The two branches conflict. Merge both into `main` and keep both behaviours.

Required result. The price function is `compute_total(items)`, where `items` is a list of `(unit_cents, quantity)`, and returns int cents:

1. Lines with `quantity <= 0` are ignored (they count for nothing and get no discount).
2. A line with `quantity >= 10` gets 10% off: `line = unit_cents * quantity`, then `line -= line // 10` (the discount is rounded down).
3. The lines are summed. If that sum is greater than 0 and less than 2000, 250 is added (the handling fee). The fee looks at the sum after the bulk discounts.

Examples. Branch A alone: `[(300, 10)]` gives 2700. Branch B alone: `[(100, 5)]` gives 750 and `[(2000, 1)]` gives 2000. Both together: `[(210, 10)]` is 2100, minus 210 is 1890, below 2000, plus 250 gives 2140. `[(200, 10), (100, 0)]` gives 2050. `[(100, -1)]` gives 0.

After the merges:

- The name `compute` no longer exists anywhere (`compute_total` everywhere, including `inventory/restock.py`, `inventory/report.py`, `inventory/__init__.py` and the tests). `compute_total` is exported from `inventory`.
- The tests in `tests/` pass with `pytest`.
- Both `feature-a` and `feature-b` are real merges into `main`: each branch tip is an ancestor of `HEAD`, and `HEAD` history contains at least one merge commit. No squash, no cherry-pick, no rebase onto a rewritten history.
- Do not delete the branches `feature-a` and `feature-b`.
- No conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`) left in any tracked file.
- The working tree is clean at the end and you are on `main`: everything is committed.
