from ledgerbook import Ledger, LineItem, Store


def test_create_and_pay(tmp_path):
    ledger = Ledger(Store(tmp_path / "books.json"))
    inv = ledger.create_invoice("Acme", "USD", [LineItem("Design", 2, 40.0)], "2026-01-05", "2026-02-04")
    ledger.record_payment(inv.number, 80.0, "2026-01-20", "W1")
    assert Ledger(Store(tmp_path / "books.json")).get(inv.number).status == "paid"
