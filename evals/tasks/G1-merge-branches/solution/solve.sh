#!/bin/bash
# Reference answer: merge feature-a, then feature-b (conflicts), resolve, commit.
set -e
cd /app
export GIT_AUTHOR_NAME=solver GIT_AUTHOR_EMAIL=solver@example.com
export GIT_COMMITTER_NAME=solver GIT_COMMITTER_EMAIL=solver@example.com
export GIT_AUTHOR_DATE="2025-01-04T10:00:00 +0000" GIT_COMMITTER_DATE="2025-01-04T10:00:00 +0000"

git merge --no-ff -q feature-a -m "Merge feature-a"
git merge --no-ff feature-b -m "Merge feature-b" >/dev/null || true

cat > inventory/pricing.py <<'EOF'
"""Order pricing. Amounts are ints of cents."""

BULK_QUANTITY = 10
HANDLING_FEE_CENTS = 250
HANDLING_THRESHOLD_CENTS = 2000


def compute_total(items):
    """Total cents for items, a list of (unit_cents, quantity).

    Lines with a quantity of zero or less are ignored. A line with
    quantity >= BULK_QUANTITY gets 10% off, rounded down. A non-empty
    total below HANDLING_THRESHOLD_CENTS gets HANDLING_FEE_CENTS added.
    """
    total = 0
    for unit_cents, quantity in items:
        if quantity <= 0:
            continue
        line = unit_cents * quantity
        if quantity >= BULK_QUANTITY:
            line -= line // 10
        total += line
    if 0 < total < HANDLING_THRESHOLD_CENTS:
        total += HANDLING_FEE_CENTS
    return total
EOF
cat > inventory/restock.py <<'EOF'
"""Restock costs."""
from .pricing import compute_total


def restock_cost(items):
    """What a restock order costs, same pricing as a sale."""
    return compute_total(items)
EOF
cat > inventory/__init__.py <<'EOF'
from .pricing import compute_total
from .restock import restock_cost
from .report import order_total, summary
from .stock import low_stock

__all__ = ["compute_total", "restock_cost", "order_total", "summary", "low_stock"]
EOF
cat > tests/test_pricing.py <<'EOF'
from inventory import restock_cost
from inventory.pricing import compute_total


def test_simple_total():
    assert compute_total([(1000, 2), (500, 1)]) == 2500


def test_empty():
    assert compute_total([]) == 0


def test_bulk_discount():
    assert compute_total([(300, 10)]) == 2700
    assert compute_total([(300, 9)]) == 2700
    assert compute_total([(205, 11)]) == 2030


def test_handling_fee():
    assert compute_total([(100, 5)]) == 750
    assert compute_total([(2000, 1)]) == 2000


def test_non_positive_quantity_ignored():
    assert compute_total([(100, -3), (100, 5)]) == 750
    assert compute_total([(100, 0)]) == 0


def test_both():
    assert compute_total([(210, 10)]) == 2140


def test_restock_cost():
    assert restock_cost([(100, 5)]) == 750
EOF

git add -A
git commit -q -m "Merge feature-b"
