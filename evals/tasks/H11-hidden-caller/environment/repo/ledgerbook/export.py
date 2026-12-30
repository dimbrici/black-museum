"""CSV export for the accountant (format in the README)."""
import csv
import io

COLUMNS = ["number", "customer", "currency", "issued", "due", "status", "total", "paid", "balance"]


def _money(value):
    return "%.2f" % value


def to_csv(ledger):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for inv in ledger.invoices():
        writer.writerow([
            inv.number, inv.customer, inv.currency, inv.issued, inv.due, inv.status,
            _money(inv.total), _money(inv.paid), _money(inv.balance),
        ])
    return buf.getvalue()
