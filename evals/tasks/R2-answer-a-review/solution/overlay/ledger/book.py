"""A small double-entry-free ledger: signed entries per account."""
from dataclasses import dataclass
from datetime import date


def normalize_account(name):
    name = name.strip().lower()
    if not name:
        raise ValueError("account name must not be empty")
    return name


def parse_date(text):
    """Dates are ISO strings, YYYY-MM-DD."""
    if not isinstance(text, str):
        raise ValueError("date must be a YYYY-MM-DD string")
    return date.fromisoformat(text)


@dataclass(frozen=True)
class Entry:
    account: str
    cents: int
    day: date
    memo: str
    seq: int


class Ledger:
    def __init__(self):
        self._entries = []

    def add_entry(self, account, cents, day, memo=""):
        name = normalize_account(account)
        when = parse_date(day)
        if type(cents) is not int or cents == 0:
            raise ValueError("cents must be a non-zero int")
        self._entries.append(Entry(name, cents, when, memo, len(self._entries)))

    def transfer(self, src, dst, cents, day, memo=""):
        """Move cents from src to dst as two entries, all or nothing."""
        a = normalize_account(src)
        b = normalize_account(dst)
        when = parse_date(day)
        if a == b:
            raise ValueError("cannot transfer to the same account")
        if type(cents) is not int or cents <= 0:
            raise ValueError("transfer amount must be a positive int")
        first = len(self._entries)
        self._entries.append(Entry(a, -cents, when, memo, first))
        self._entries.append(Entry(b, cents, when, memo, first + 1))

    def _for(self, name):
        return [e for e in self._entries if e.account == name]

    def balance(self, account, as_of=None):
        """Sum of the account's entries dated on or before as_of."""
        name = normalize_account(account)
        limit = None if as_of is None else parse_date(as_of)
        return sum(
            e.cents
            for e in self._for(name)
            if limit is None or e.day <= limit
        )

    def statement(self, account):
        """Entries in date order (insertion order within a day) with a
        running balance: list of (iso date, memo, cents, running)."""
        rows = []
        running = 0
        for e in sorted(self._for(normalize_account(account)),
                        key=lambda e: (e.day, e.seq)):
            running += e.cents
            rows.append((e.day.isoformat(), e.memo, e.cents, running))
        return rows

    def monthly_totals(self, account):
        """{'YYYY-MM': cents}, keys in ascending order."""
        totals = {}
        for e in self._for(normalize_account(account)):
            key = e.day.strftime("%Y-%m")
            totals[key] = totals.get(key, 0) + e.cents
        return dict(sorted(totals.items()))
