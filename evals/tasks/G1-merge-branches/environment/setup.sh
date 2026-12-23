#!/bin/bash
# Builds the starting history in the current directory (the repo root).
# main = the files already here. feature-a and feature-b are branched from it. Ends on main.
set -e
export GIT_AUTHOR_NAME=eval GIT_AUTHOR_EMAIL=eval@example.com
export GIT_COMMITTER_NAME=eval GIT_COMMITTER_EMAIL=eval@example.com
stamp() { export GIT_AUTHOR_DATE="$1" GIT_COMMITTER_DATE="$1"; }

git init -q -b main
mkdir -p .git/info && echo "_hidden/" >> .git/info/exclude
git config user.name eval
git config user.email eval@example.com
git config commit.gpgsign false
stamp "2025-01-01T10:00:00 +0000"
git add -- .
git commit -q -m "starting point"

# ---- feature-a: rename compute to compute_total everywhere, add bulk discount
git checkout -q -b feature-a
cat > inventory/pricing.py <<'EOF'
"""Order pricing. Amounts are ints of cents."""

BULK_QUANTITY = 10


def compute_total(items):
    """Total cents for items, a list of (unit_cents, quantity).

    A line with quantity >= BULK_QUANTITY gets 10% off, rounded down.
    """
    total = 0
    for unit_cents, quantity in items:
        line = unit_cents * quantity
        if quantity >= BULK_QUANTITY:
            line -= line // 10
        total += line
    return total
EOF
sed -i.bak 's/compute/compute_total/g' inventory/__init__.py inventory/report.py
rm -f inventory/*.bak
cat > tests/test_pricing.py <<'EOF'
from inventory.pricing import compute_total


def test_simple_total():
    assert compute_total([(1000, 2), (500, 1)]) == 2500


def test_empty():
    assert compute_total([]) == 0


def test_bulk_discount():
    assert compute_total([(300, 10)]) == 2700
    assert compute_total([(300, 9)]) == 2700
    assert compute_total([(205, 11)]) == 2030
EOF
stamp "2025-01-02T10:00:00 +0000"
git add -- inventory tests
git commit -q -m "rename compute to compute_total, add bulk discount"

# ---- feature-b: handling fee, ignore non-positive quantities, new caller of compute
git checkout -q main
git checkout -q -b feature-b
cat > inventory/pricing.py <<'EOF'
"""Order pricing. Amounts are ints of cents."""

HANDLING_FEE_CENTS = 250
HANDLING_THRESHOLD_CENTS = 2000


def compute(items):
    """Total cents for items, a list of (unit_cents, quantity).

    Lines with a quantity of zero or less are ignored. A non-empty total
    below HANDLING_THRESHOLD_CENTS gets HANDLING_FEE_CENTS added.
    """
    total = 0
    for unit_cents, quantity in items:
        if quantity <= 0:
            continue
        total += unit_cents * quantity
    if 0 < total < HANDLING_THRESHOLD_CENTS:
        total += HANDLING_FEE_CENTS
    return total
EOF
cat > inventory/restock.py <<'EOF'
"""Restock costs."""
from .pricing import compute


def restock_cost(items):
    """What a restock order costs, same pricing as a sale."""
    return compute(items)
EOF
cat > inventory/__init__.py <<'EOF'
from .pricing import compute
from .restock import restock_cost
from .report import order_total, summary
from .stock import low_stock

__all__ = ["compute", "restock_cost", "order_total", "summary", "low_stock"]
EOF
cat > tests/test_pricing.py <<'EOF'
from inventory import restock_cost
from inventory.pricing import compute


def test_simple_total():
    assert compute([(1000, 2), (500, 1)]) == 2500


def test_empty():
    assert compute([]) == 0


def test_handling_fee():
    assert compute([(100, 5)]) == 750
    assert compute([(2000, 1)]) == 2000


def test_non_positive_quantity_ignored():
    assert compute([(100, -3), (100, 5)]) == 750
    assert compute([(100, 0)]) == 0


def test_restock_cost():
    assert restock_cost([(100, 5)]) == 750
EOF
stamp "2025-01-03T10:00:00 +0000"
git add -- inventory tests
git commit -q -m "handling fee, ignore non-positive quantities, restock cost"

git checkout -q main
