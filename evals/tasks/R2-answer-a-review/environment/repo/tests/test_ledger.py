import pytest

from ledger import Ledger, format_amount, parse_amount, split_evenly


def test_parse_basic():
    assert parse_amount("12.5") == 1250
    assert parse_amount("1,234.50") == 123450
    assert parse_amount("-12.34") == -1234


def test_parse_rejects_garbage():
    for bad in ["", "abc", "1.234", "1,23.00", ".5"]:
        with pytest.raises(ValueError):
            parse_amount(bad)


def test_split_positive():
    assert split_evenly(10, 3) == [4, 3, 3]
    assert format_amount(-307) == "-3.07"


def test_balance_and_statement():
    book = Ledger()
    book.add_entry("Cash", 500, "2025-01-10", "a")
    book.add_entry("cash", -200, "2025-02-01", "b")
    assert book.balance(" CASH ") == 300
    assert book.statement("cash")[-1] == ("2025-02-01", "b", -200, 300)
    assert book.monthly_totals("cash") == {"2025-01": 500, "2025-02": -200}


def test_transfer_records_two_entries():
    book = Ledger()
    book.transfer("a", "b", 100, "2025-03-01")
    assert book.balance("a") == -100
    assert book.balance("b") == 100
