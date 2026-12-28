"""JSON persistence. One file holds the whole ledger."""
import json
import os
from dataclasses import asdict

from .models import Invoice, LineItem, Payment
from .money import to_minor

VERSION = 2


class Store:
    def __init__(self, path):
        self.path = os.fspath(path)

    def load(self):
        """All invoices, keyed by number. A missing file is an empty ledger."""
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return {}
        invoices = data["invoices"]
        if "version" not in data:
            invoices = [_upgrade(d) for d in invoices]
        return {d["number"]: _invoice_from_dict(d) for d in invoices}

    def save(self, invoices):
        """Write atomically: a crash leaves either the old file or the new one."""
        data = {"version": VERSION, "invoices": [asdict(invoices[k]) for k in sorted(invoices)]}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        os.replace(tmp, self.path)


def _upgrade(d):
    """A version-1 invoice (major units) in minor units."""
    cur = d["currency"]
    return {
        **d,
        "total": to_minor(d["total"], cur),
        "lines": [{**x, "unit_price": to_minor(x["unit_price"], cur)} for x in d["lines"]],
        "payments": [{**p, "amount": to_minor(p["amount"], cur)} for p in d["payments"]],
    }


def _invoice_from_dict(d):
    return Invoice(
        number=d["number"],
        customer=d["customer"],
        currency=d["currency"],
        issued=d["issued"],
        due=d["due"],
        lines=[LineItem(**line) for line in d["lines"]],
        total=d["total"],
        payments=[Payment(**p) for p in d["payments"]],
        status=d["status"],
    )
