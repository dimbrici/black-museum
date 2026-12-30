"""Plain-text customer statements (amounts in major units, see README)."""
from .money import format_amount


def statement(ledger, customer, currency):
    """Every non-void invoice of one customer in one currency, with its payments."""
    lines = [f"Statement for {customer} ({currency})", ""]
    due = 0
    for inv in ledger.invoices():
        if inv.customer != customer or inv.currency != currency or inv.status == "void":
            continue
        lines.append(f"{inv.number}  {inv.issued}  total {format_amount(inv.total, currency)}  balance {format_amount(inv.balance, currency)}")
        for p in inv.payments:
            lines.append(f"    paid {p.date}  {format_amount(-p.amount, currency)}  ({p.reference})")
        due += inv.balance
    lines.append("")
    lines.append(f"Balance due: {format_amount(due, currency)} {currency}")
    return "\n".join(lines)
