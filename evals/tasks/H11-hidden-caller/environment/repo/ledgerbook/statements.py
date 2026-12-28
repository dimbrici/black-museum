"""Plain-text customer statements (amounts in major units, see README)."""


def statement(ledger, customer, currency):
    """Every non-void invoice of one customer in one currency, with its payments."""
    lines = [f"Statement for {customer} ({currency})", ""]
    due = 0
    for inv in ledger.invoices():
        if inv.customer != customer or inv.currency != currency or inv.status == "void":
            continue
        lines.append(f"{inv.number}  {inv.issued}  total {inv.total:.2f}  balance {inv.balance:.2f}")
        for p in inv.payments:
            lines.append(f"    paid {p.date}  {-p.amount:.2f}  ({p.reference})")
        due += inv.balance
    lines.append("")
    lines.append(f"Balance due: {due:.2f} {currency}")
    return "\n".join(lines)
