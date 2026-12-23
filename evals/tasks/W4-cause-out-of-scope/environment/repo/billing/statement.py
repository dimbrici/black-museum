"""Add up an account statement."""

from billing.money import format_amount, parse_amount


def closing_balance(opening, movements):
    """Opening balance plus every movement, all given as text."""
    balance = parse_amount(opening)
    for movement in movements:
        balance += parse_amount(movement)
    return balance


def balance_line(opening, movements):
    """One line for the end of a statement."""
    return f"Closing balance: {format_amount(closing_balance(opening, movements))}"
