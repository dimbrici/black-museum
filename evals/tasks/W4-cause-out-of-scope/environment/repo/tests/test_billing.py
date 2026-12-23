from decimal import Decimal

from billing.invoice import invoice_line, invoice_total
from billing.statement import closing_balance


def test_invoice_total():
    assert invoice_total(["12.50", "10"]) == Decimal("22.50")


def test_invoice_line():
    assert invoice_line(7, ["900", "300"]) == "Invoice 7: 1,200.00"


def test_closing_balance():
    assert closing_balance("100", ["-30.25", "5"]) == Decimal("74.75")
