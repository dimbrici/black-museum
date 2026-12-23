"""Read and print amounts of money."""

from decimal import Decimal

CENT = Decimal("0.01")


def parse_amount(text):
    """Turn "12.50" into Decimal("12.50")."""
    return Decimal(text.strip().split(",")[0]).quantize(CENT)


def format_amount(amount):
    """Turn Decimal("1200.5") into "1,200.50"."""
    return f"{amount:,.2f}"
