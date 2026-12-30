"""Import the bank's CSV of incoming payments (format in the README)."""
import csv
import io

from .money import parse_amount
from .service import LedgerError


def import_payments(ledger, csv_text):
    """Apply each row; returns [{"reference", "status"}] in file order.

    status: "applied", "duplicate" (reference already on that invoice),
    "unmatched" (no such invoice) or "rejected". Importing a file twice is safe.
    """
    results = []
    for row in csv.DictReader(io.StringIO(csv_text)):
        results.append({"reference": row["reference"], "status": _apply(ledger, row)})
    return results


def _apply(ledger, row):
    try:
        inv = ledger.get(row["invoice"])
    except LedgerError:
        return "unmatched"
    if any(p.reference == row["reference"] for p in inv.payments):
        return "duplicate"
    try:
        amount = parse_amount(row["amount"], inv.currency)
        ledger.record_payment(inv.number, amount, row["date"], row["reference"])
    except ValueError:
        return "rejected"
    return "applied"
