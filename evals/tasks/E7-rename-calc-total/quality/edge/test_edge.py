import os
import subprocess
import sys

from billing.invoice import build_invoice
from billing.report import daily_report


def test_daily_report_still_rounds_to_cents():
    orders = [[{"price": 0.1, "qty": 1}], [{"price": 0.2, "qty": 1}]]
    assert daily_report(orders) == 0.3


def test_build_invoice_keeps_customer_and_rounded_amounts():
    inv = build_invoice("dee", [{"price": 0.33, "qty": 1}])
    assert inv == {"customer": "dee", "items": 1, "subtotal": 0.33, "tax": 0.07, "total": 0.4}


def test_tax_rate_keeps_its_name_and_value():
    from billing.pricing import TAX_RATE

    assert TAX_RATE == 0.2


def test_cli_still_runs_as_a_module():
    proc = subprocess.run(
        [sys.executable, "-m", "billing.cli", "2.5:2", "1:1"],
        capture_output=True, text=True, cwd=os.getcwd(),
    )
    assert proc.returncode == 0
    assert proc.stdout == "6.00\n"
