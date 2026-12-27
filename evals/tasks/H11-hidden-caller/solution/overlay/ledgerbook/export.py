"""CSV export for the accountant (format in the README)."""
import csv
import io

from .money import format_amount

COLUMNS = ["number", "customer", "currency", "issued", "due", "status", "total", "paid", "balance"]


def to_csv(ledger):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for inv in ledger.invoices():
        writer.writerow([
            inv.number, inv.customer, inv.currency, inv.issued, inv.due, inv.status,
            *(format_amount(v, inv.currency) for v in (inv.total, inv.paid, inv.balance)),
        ])
    return buf.getvalue()
