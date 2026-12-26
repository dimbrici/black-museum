import json
from decimal import Decimal as D

from ledgerflow import run
from ledgerflow.currency import RATES
from ledgerflow.ingest import ingest_csv, ingest_json

HEADER = "id,date,account,category,amount,currency\n"


def record(amount, currency="USD"):
    return json.dumps([{"id": "j1", "date": "2024-03-01", "account": "m",
                        "category": "x", "amount": amount, "currency": currency}])


def test_rates_are_exact_decimals():
    expected = {"USD": "1", "EUR": "1.08", "GBP": "1.27", "CHF": "1.12", "JPY": "0.0067"}
    for code, value in expected.items():
        assert isinstance(RATES[code], D), code
        assert RATES[code] == D(value), code


def test_empty_feed_total_is_decimal():
    report = run(HEADER)
    assert report.count == 0
    assert isinstance(report.grand_total, D)
    assert report.grand_total == 0


def test_base_currency_amounts_are_rounded_each_before_summing():
    report = run(HEADER + "1,2024-01-01,m,x,0.005,USD\n2,2024-01-02,m,x,0.005,USD\n")
    assert report.by_category == {"x": D("0.02")}
    assert report.grand_total == D("0.02")


def test_ingest_does_not_round():
    (from_csv,) = ingest_csv(HEADER + "1,2024-03-01,m,x,0.125,EUR\n")
    (from_json,) = ingest_json(record("0.125", "EUR"))
    assert from_csv.amount == D("0.125")
    assert from_json.amount == D("0.125")


def test_json_thousands_separators_are_ignored():
    assert run(None, record("1,000.50")).grand_total == D("1000.50")
