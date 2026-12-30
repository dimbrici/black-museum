import json

from ledgerbook import Ledger, LineItem, Store, dunning, money, pricing, reports, statements


def new(tmp_path):
    return Ledger(Store(tmp_path / "b.json"))


def bill(ledger, price, currency="USD"):
    return ledger.create_invoice("A", currency, [LineItem("x", 1, price)], "2026-01-05", "2026-02-04")


def test_large_and_negative():
    assert money.format_amount(123456789, "USD") == "1234567.89"
    assert money.format_amount(-1250, "KWD") == "-1.250"
    assert money.to_minor(-2.675, "USD") == -268


def test_tax_per_rate():
    lines = [LineItem("a", 1, 5, tax_rate=10), LineItem("b", 1, 5, tax_rate=20)]
    assert pricing.tax_by_rate(lines, "USD") == {10: 1, 20: 1}


def test_old_lines_and_payments_upgraded(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"invoices": [{
        "number": "INV-0001", "customer": "A", "currency": "KWD", "issued": "2026-01-05", "due": "2026-02-04",
        "total": 3, "status": "open", "payments": [{"reference": "r", "amount": 1, "date": "2026-01-06"}],
        "lines": [{"description": "x", "quantity": 3, "unit_price": 1, "discount_pct": 0, "tax_rate": 0}]}]}))
    inv = Ledger(Store(p)).get("INV-0001")
    assert (inv.lines[0].unit_price, inv.payments[0].amount, inv.balance) == (1000, 1000, 2000)


def test_statement_multiple(tmp_path):
    ledger = new(tmp_path)
    bill(ledger, 5)
    bill(ledger, 100)
    assert "Balance due: 1.05 USD" in statements.statement(ledger, "A", "USD")
    assert reports.aging(ledger, "2026-01-01")["USD"]["current"] == 105


def test_dunning_percent_half_up(tmp_path):
    ledger = new(tmp_path)
    bill(ledger, 100)
    got = dunning.reminders(ledger, {"percent": 0.5}, "2026-03-01")
    assert got[0]["late_fee"] == 1


def test_statement_yen_payment(tmp_path):
    ledger = new(tmp_path)
    inv = bill(ledger, 500, "JPY")
    ledger.record_payment(inv.number, 200, "2026-01-10", "r")
    assert "-200  (r)" in statements.statement(ledger, "A", "JPY")
