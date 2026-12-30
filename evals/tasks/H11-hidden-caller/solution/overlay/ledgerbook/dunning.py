"""Reminders for overdue invoices.

The late fee on a reminder is the currency's flat fee plus `percent` of the
open balance (that share rounded half-up to the currency's smallest unit).
Invoices whose balance is below the currency's `min_balance` get no reminder.
Fees are only quoted on the letter; they are not added to the invoice.
"""
import json
from datetime import date

from .money import format_amount, percent_of, to_minor


def load_settings(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def reminders(ledger, settings, today):
    """One dict per overdue invoice, in number order."""
    day = date.fromisoformat(today)
    percent = settings.get("percent", 0)
    out = []
    for inv in ledger.invoices():
        late = (day - date.fromisoformat(inv.due)).days
        if late <= 0 or inv.balance <= 0:
            continue
        rule = settings.get("fees", {}).get(inv.currency, {})
        if inv.balance < to_minor(rule.get("min_balance", 0), inv.currency):
            continue
        fee = to_minor(rule.get("flat", 0), inv.currency) + percent_of(inv.balance, percent)
        out.append({
            "number": inv.number,
            "customer": inv.customer,
            "currency": inv.currency,
            "days_overdue": late,
            "balance": inv.balance,
            "late_fee": fee,
        })
    return out


def letter(reminder):
    cur = reminder["currency"]
    return (
        f"Dear {reminder['customer']},\n"
        f"invoice {reminder['number']} is {reminder['days_overdue']} days overdue.\n"
        f"Open balance: {format_amount(reminder['balance'], cur)} {cur}\n"
        f"Late fee: {format_amount(reminder['late_fee'], cur)} {cur}\n"
    )
