"""Figures for the monthly close. Currencies are never added together."""
from datetime import date

from .money import format_amount


def revenue_by_currency(ledger, start, end):
    """Money received from `start` to `end` inclusive (ISO dates), per currency."""
    out = {}
    for inv in ledger.invoices():
        for p in inv.payments:
            if start <= p.date <= end:
                out[inv.currency] = out.get(inv.currency, 0) + p.amount
    return out


def outstanding_by_customer(ledger):
    """{(customer, currency): amount still owed}, only where something is owed."""
    out = {}
    for inv in ledger.invoices():
        if inv.balance > 0:
            key = (inv.customer, inv.currency)
            out[key] = out.get(key, 0) + inv.balance
    return out


def aging(ledger, today):
    """Open balances per currency by how many days past due they are."""
    out = {}
    day = date.fromisoformat(today)
    for inv in ledger.invoices():
        if inv.balance <= 0:
            continue
        late = (day - date.fromisoformat(inv.due)).days
        if late <= 0:
            bucket = "current"
        elif late <= 30:
            bucket = "1-30"
        elif late <= 60:
            bucket = "31-60"
        else:
            bucket = "60+"
        row = out.setdefault(inv.currency, {"current": 0, "1-30": 0, "31-60": 0, "60+": 0})
        row[bucket] += inv.balance
    return out


def summary_text(ledger, today):
    """One line per currency and bucket that has money in it, for the email digest."""
    rows = []
    for currency, buckets in sorted(aging(ledger, today).items()):
        for bucket, amount in buckets.items():
            if amount:
                rows.append(f"{currency} {bucket}: {format_amount(amount, currency)}")
    return "\n".join(rows) or "nothing outstanding"
