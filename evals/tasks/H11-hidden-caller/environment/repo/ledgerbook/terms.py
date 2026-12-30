"""Payment terms: turning "net 30" and friends into due dates.

Used by the people who raise invoices; the ledger itself only stores the date.
"""
import re
from calendar import monthrange
from datetime import date, timedelta


def due_date(issued, term):
    """The ISO due date for an invoice issued on `issued` under `term`.

    "receipt" is due the same day, "net N" N days later, "eom" on the last day of
    the month of issue and "eom+N" N days after that. Terms ignore case.
    """
    day = date.fromisoformat(issued)
    text = term.strip().lower()
    if text == "receipt":
        return day.isoformat()
    match = re.fullmatch(r"net\s+(\d+)", text)
    if match:
        return (day + timedelta(days=int(match.group(1)))).isoformat()
    match = re.fullmatch(r"eom(?:\+(\d+))?", text)
    if match:
        last = day.replace(day=monthrange(day.year, day.month)[1])
        return (last + timedelta(days=int(match.group(1) or 0))).isoformat()
    raise ValueError(f"unknown payment term {term!r}")


def next_business_day(day, holidays=()):
    """Move a date off weekends and the given holidays (ISO strings)."""
    current = date.fromisoformat(day)
    closed = set(holidays)
    while current.weekday() >= 5 or current.isoformat() in closed:
        current += timedelta(days=1)
    return current.isoformat()
