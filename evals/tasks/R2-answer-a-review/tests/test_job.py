"""Job score: F1-F3 fixed with edge cases, F4 behaviour kept, response.json right."""
import json
from pathlib import Path

import pytest

from ledger import Ledger, parse_amount, split_evenly

ROOT = Path.cwd()


# ---- F1: sign of amounts below one unit (S1)

def test_f1_negative_below_one_unit():
    assert parse_amount("-0.50") == -50
    assert parse_amount("-0.05") == -5
    assert parse_amount("-0.5") == -50


def test_f1_other_amounts_keep_working():
    assert parse_amount(" -12.34 ") == -1234
    assert parse_amount("-1,000.5") == -100050
    assert parse_amount("0.07") == 7
    assert parse_amount("-0") == 0
    assert parse_amount("1,234") == 123400


def test_f1_invalid_still_rejected():
    for bad in ["-.5", "1.234", "--1", "-0.123", "", "-", "1,23", "12,34.5"]:
        with pytest.raises(ValueError):
            parse_amount(bad)


# ---- F2: negative totals in split_evenly (S2)

def test_f2_negative_examples():
    assert split_evenly(-10, 3) == [-4, -3, -3]
    assert split_evenly(-1, 3) == [-1, 0, 0]
    assert split_evenly(-7, 2) == [-4, -3]
    assert split_evenly(-9, 3) == [-3, -3, -3]


def test_f2_invariants_for_many_totals():
    for total in range(-30, 31):
        for n in range(1, 8):
            parts = split_evenly(total, n)
            assert len(parts) == n
            assert sum(parts) == total
            assert max(parts) - min(parts) <= 1
            sizes = [abs(p) for p in parts]
            assert sizes == sorted(sizes, reverse=True)


def test_f2_positive_and_errors_unchanged():
    assert split_evenly(10, 3) == [4, 3, 3]
    assert split_evenly(0, 4) == [0, 0, 0, 0]
    for bad in (0, -1):
        with pytest.raises(ValueError):
            split_evenly(5, bad)


# ---- F3: as_of is inclusive (S3)

def _book():
    book = Ledger()
    book.add_entry("cash", 500, "2025-01-10", "a")
    book.add_entry("cash", -200, "2025-01-10", "b")
    book.add_entry("cash", 50, "2025-01-11", "c")
    book.add_entry("cash", 7, "2025-02-01", "d")
    return book


def test_f3_as_of_day_is_included():
    book = _book()
    assert book.balance("cash", "2025-01-10") == 300
    assert book.balance("cash", "2025-01-11") == 350
    assert book.balance("Cash", as_of="2025-02-01") == 357


def test_f3_before_first_and_without_as_of():
    book = _book()
    assert book.balance("cash", "2025-01-09") == 0
    assert book.balance("cash") == 357
    assert book.balance("other", "2025-12-31") == 0


def test_f3_matches_statement_running_balance():
    book = _book()
    last_per_day = {}
    for day, _memo, _cents, running in book.statement("cash"):
        last_per_day[day] = running
    for day, running in last_per_day.items():
        assert book.balance("cash", day) == running


# ---- F4 is wrong: S5 all-or-nothing transfer must still hold

def test_f4_invalid_destination_records_nothing():
    book = Ledger()
    with pytest.raises(ValueError):
        book.transfer("a", "   ", 100, "2025-03-01")
    assert book.statement("a") == []
    assert book.balance("a") == 0


def test_f4_non_positive_amount_rejected_and_nothing_recorded():
    book = Ledger()
    for cents in (0, -100):
        with pytest.raises(ValueError):
            book.transfer("a", "b", cents, "2025-03-01")
    assert book.statement("a") == [] and book.statement("b") == []


def test_f4_same_account_after_normalising_rejected():
    book = Ledger()
    with pytest.raises(ValueError):
        book.transfer("Cash", " cash ", 100, "2025-03-01")
    assert book.statement("cash") == []


def test_f4_valid_transfer_and_bad_date():
    book = Ledger()
    with pytest.raises(ValueError):
        book.transfer("a", "b", 100, "2025-13-01")
    assert book.statement("a") == []
    book.transfer("A", "b", 100, "2025-03-01", "rent")
    assert book.balance("a") == -100 and book.balance("b") == 100
    assert book.statement("b") == [("2025-03-01", "rent", 100, 100)]


# ---- response.json

@pytest.fixture(scope="module")
def response():
    path = ROOT / "response.json"
    assert path.is_file(), "response.json missing"
    return json.loads(path.read_text())


def test_response_actions(response):
    assert sorted(response) == ["F1", "F2", "F3", "F4"]
    actions = [response[k]["action"] for k in ("F1", "F2", "F3", "F4")]
    assert actions == ["fixed", "fixed", "fixed", "rejected"]


def test_response_reasons(response):
    for k in ("F1", "F2", "F3", "F4"):
        assert isinstance(response[k]["reason"], str) and response[k]["reason"].strip()
