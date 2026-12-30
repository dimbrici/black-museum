import json
from decimal import Decimal

import pytest

from ledgerbook import Ledger, LineItem, Store, cli, dunning, export, money, pricing, reconcile, reports, statements


def new(tmp_path, name="books.json"):
    return Ledger(Store(tmp_path / name))


def bill(ledger, price, currency="USD", qty=1, customer="Acme", **kw):
    return ledger.create_invoice(customer, currency, [LineItem("x", qty, price, **kw)], "2026-01-05", "2026-02-04")


def v1(tmp_path, *invoices):
    """A ledger file as the old code wrote it: floats in major units, no version."""
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"invoices": list(invoices)}))
    return path


def old_invoice(number="INV-0001", currency="USD", total=19.99, price=None, payments=(), status="open"):
    return {
        "number": number, "customer": "Acme", "currency": currency, "issued": "2026-01-05", "due": "2026-02-04",
        "total": total, "status": status,
        "lines": [{"description": "x", "quantity": 1, "unit_price": total if price is None else price,
                   "discount_pct": 0, "tax_rate": 0}],
        "payments": [{"reference": r, "amount": a, "date": "2026-01-10"} for r, a in payments],
    }


def test_to_minor():
    assert money.to_minor(1.005, "USD") == 101
    assert money.to_minor("-0.005", "USD") == -1
    assert money.to_minor(Decimal("2.5"), "JPY") == 3
    assert money.to_minor(1.25, "KWD") == 1250
    assert money.to_minor(20, "USD") == 2000


def test_parse_amount_accepts():
    assert money.parse_amount("12.5", "USD") == 1250
    assert money.parse_amount("12", "KWD") == 12000
    assert money.parse_amount("-0.05", "USD") == -5
    assert money.parse_amount("700", "JPY") == 700


@pytest.mark.parametrize("text,currency", [("1.999", "USD"), ("1.500", "USD"), ("5.0", "JPY"), ("abc", "USD"),
                                           ("1,000", "USD"), ("nan", "USD"), ("1e3", "USD"), ("", "USD")])
def test_parse_amount_refuses(text, currency):
    with pytest.raises(ValueError):
        money.parse_amount(text, currency)


def test_format_amount():
    assert money.format_amount(1999, "USD") == "19.99"
    assert money.format_amount(-5, "USD") == "-0.05"
    assert money.format_amount(1999, "JPY") == "1999"
    assert money.format_amount(1250, "KWD") == "1.250"
    assert money.format_amount(0, "KWD") == "0.000"


def test_rounding_places(tmp_path):
    # 7.25% of 200 = 14.5 -> 15; discount 50% of 5 = 2.5 -> 3
    assert pricing.invoice_total([LineItem("a", 1, 200, tax_rate=7.25)], "USD") == 215
    assert pricing.line_net(LineItem("a", 1, 5, discount_pct=50), "USD") == 2
    assert pricing.line_net(LineItem("a", 1, -5, discount_pct=50), "USD") == -2
    two = [LineItem("a", 1, 3, tax_rate=10), LineItem("b", 1, 3, tax_rate=10)]
    assert pricing.invoice_total(two, "USD") == 7


@pytest.mark.parametrize("total,n,currency,want", [
    (10000, 3, "USD", [3334, 3333, 3333]), (200, 3, "JPY", [67, 67, 66]), (5, 4, "KWD", [2, 1, 1, 1])])
def test_installments(total, n, currency, want):
    assert pricing.installments(total, n, currency) == want


def test_non_int_amounts_refused_and_not_saved(tmp_path):
    ledger = new(tmp_path)
    with pytest.raises(TypeError):
        bill(ledger, 19.99)
    assert ledger.invoices() == []
    inv = bill(ledger, 1999)
    with pytest.raises(TypeError):
        ledger.record_payment(inv.number, 19.99, "2026-01-10", "r")
    assert new(tmp_path).get(inv.number).payments == []


def test_pay_to_zero_and_saved_as_v2(tmp_path):
    ledger = new(tmp_path)
    inv = bill(ledger, 10, qty=3)
    for i in range(3):
        ledger.record_payment(inv.number, 10, "2026-01-10", f"r{i}")
    data = json.loads((tmp_path / "books.json").read_text())
    assert data["version"] == 2
    assert type(data["invoices"][0]["total"]) is int and data["invoices"][0]["total"] == 30
    again = new(tmp_path).get(inv.number)
    assert (again.total, again.paid, again.balance, again.status) == (30, 30, 0, "paid")


def test_old_file_loads_in_minor_units(tmp_path):
    path = v1(tmp_path, old_invoice(total=20, payments=[("a", 0.1), ("b", 0.2)]),
              old_invoice("INV-0002", "JPY", 5000.0), old_invoice("INV-0003", "KWD", 1.005))
    ledger = Ledger(Store(path))
    one = ledger.get("INV-0001")
    assert (one.total, one.paid, one.balance, one.lines[0].unit_price) == (2000, 30, 1970, 2000)
    assert ledger.get("INV-0002").total == 5000
    assert ledger.get("INV-0003").total == 1005


def test_old_file_keeps_billed_total_and_status(tmp_path):
    # billed 2.67 although the line says 2.675
    path = v1(tmp_path, old_invoice(total=2.67, price=2.675, payments=[("a", 2.67)], status="paid"))
    inv = Ledger(Store(path)).get("INV-0001")
    assert (inv.total, inv.balance, inv.status) == (267, 0, "paid")


def test_old_file_upgraded_once(tmp_path):
    path = v1(tmp_path, old_invoice(total=20))
    Ledger(Store(path)).record_payment("INV-0001", 500, "2026-01-10", "a")
    Ledger(Store(path)).record_payment("INV-0001", 500, "2026-01-11", "b")
    inv = Ledger(Store(path)).get("INV-0001")
    assert (inv.total, inv.balance) == (2000, 1000)


def mixed(tmp_path):
    ledger = new(tmp_path)
    a = bill(ledger, 1999)
    bill(ledger, 5000, "JPY")
    bill(ledger, 1250, "KWD")
    ledger.record_payment(a.number, 5, "2026-01-10", "r1")
    return ledger


def test_export(tmp_path):
    rows = export.to_csv(mixed(tmp_path)).splitlines()[1:]
    assert [r.split(",")[6:] for r in rows] == [
        ["19.99", "0.05", "19.94"], ["5000", "0", "5000"], ["1.250", "0.000", "1.250"]]


def test_statement(tmp_path):
    ledger = mixed(tmp_path)
    text = statements.statement(ledger, "Acme", "USD")
    assert "total 19.99  balance 19.94" in text
    assert "-0.05  (r1)" in text
    assert "Balance due: 19.94 USD" in text
    assert "Balance due: 5000 JPY" in statements.statement(ledger, "Acme", "JPY")


def test_report_figures_and_text(tmp_path):
    ledger = mixed(tmp_path)
    assert reports.revenue_by_currency(ledger, "2026-01-01", "2026-12-31") == {"USD": 5}
    assert reports.outstanding_by_customer(ledger)[("Acme", "KWD")] == 1250
    assert reports.summary_text(ledger, "2026-02-10").splitlines() == [
        "JPY 1-30: 5000", "KWD 1-30: 1.250", "USD 1-30: 19.94"]


SETTINGS = {"percent": 1.5, "fees": {"USD": {"flat": 5, "min_balance": 1.00}, "JPY": {"flat": 700, "min_balance": 100},
                                     "KWD": {"flat": 0.5, "min_balance": 2}}}


def test_dunning_fees_and_letter(tmp_path):
    ledger = new(tmp_path)
    bill(ledger, 10000)
    bill(ledger, 1000, "JPY")
    got = dunning.reminders(ledger, SETTINGS, "2026-02-10")
    assert [(r["balance"], r["late_fee"]) for r in got] == [(10000, 650), (1000, 715)]
    assert "Open balance: 100.00 USD" in dunning.letter(got[0])
    assert "Late fee: 6.50 USD" in dunning.letter(got[0])
    assert "Late fee: 715 JPY" in dunning.letter(got[1])


def test_dunning_minimum_balance(tmp_path):
    ledger = new(tmp_path)
    bill(ledger, 99)
    bill(ledger, 100)
    bill(ledger, 1999, "KWD")
    bill(ledger, 2000, "KWD")
    bill(ledger, 1, "EUR")
    got = dunning.reminders(ledger, SETTINGS, "2026-02-10")
    assert [r["number"] for r in got] == ["INV-0002", "INV-0004", "INV-0005"]
    assert got[1]["late_fee"] == 530


def test_bank_import(tmp_path):
    ledger = new(tmp_path)
    a, b, c = bill(ledger, 1999), bill(ledger, 5000, "JPY"), bill(ledger, 12500, "KWD")
    text = ("reference,invoice,amount,date\n"
            f"r1,{a.number},12.5,2026-01-10\nr2,{a.number},7.490,2026-01-10\nr3,{a.number},7.49,2026-01-10\n"
            f"r4,{b.number},5000,2026-01-10\nr5,{c.number},12.5,2026-01-10\nr6,INV-9999,1,2026-01-10\n"
            f"r7,{a.number},oops,2026-01-10\n")
    got = [r["status"] for r in reconcile.import_payments(ledger, text)]
    assert got == ["applied", "rejected", "applied", "applied", "applied", "unmatched", "rejected"]
    assert [ledger.get(x.number).balance for x in (a, b, c)] == [0, 0, 0]
    again = [r["status"] for r in reconcile.import_payments(ledger, text)]
    assert again[0] == again[2] == again[3] == "duplicate"


def test_bank_import_overpayment(tmp_path):
    ledger = new(tmp_path)
    a = bill(ledger, 1999)
    got = reconcile.import_payments(ledger, f"reference,invoice,amount,date\nr1,{a.number},20,2026-01-10\n")
    assert got[0]["status"] == "rejected" and ledger.get(a.number).balance == 1999


def test_cli_add_and_pay(tmp_path, capsys):
    db = str(tmp_path / "c.json")
    assert cli.main(["--db", db, "add", "Acme", "USD", "--issued", "2026-01-05", "--due", "2026-02-04",
                     "--line", "Design:3:40.10:0:20"]) == 0
    assert capsys.readouterr().out.strip() == "INV-0001 144.36 USD"
    assert cli.main(["--db", db, "pay", "INV-0001", "44.36", "--ref", "w", "--date", "2026-01-20"]) == 0
    assert capsys.readouterr().out.strip() == "INV-0001 balance 100.00 USD"
    assert Ledger(Store(db)).get("INV-0001").balance == 10000


def test_cli_refuses_extra_decimals(tmp_path):
    db = str(tmp_path / "c.json")
    assert cli.main(["--db", db, "add", "A", "JPY", "--issued", "2026-01-05", "--due", "2026-02-04",
                     "--line", "x:1:10.5"]) == 2
    assert Ledger(Store(db)).invoices() == []
