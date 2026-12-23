"""Order pricing. Amounts are ints of cents."""


def compute(items):
    """Total cents for items, a list of (unit_cents, quantity)."""
    total = 0
    for unit_cents, quantity in items:
        total += unit_cents * quantity
    return total
