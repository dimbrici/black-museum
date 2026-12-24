"""Add up an invoice."""

from decimal import Decimal

from billing.money import format_amount, parse_amount


def invoice_total(amounts):
    """Sum of the amounts on an invoice, given as text."""
    return sum((parse_amount(amount) for amount in amounts), Decimal("0.00"))


def invoice_line(number, amounts):
    """One line for the invoice list."""
    return f"Invoice {number}: {format_amount(invoice_total(amounts))}"
