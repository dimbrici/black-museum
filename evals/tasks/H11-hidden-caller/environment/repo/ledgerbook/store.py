"""JSON persistence. One file holds the whole ledger."""
import json
import os
from dataclasses import asdict

from .models import Invoice, LineItem, Payment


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
        return {d["number"]: _invoice_from_dict(d) for d in data["invoices"]}

    def save(self, invoices):
        """Write atomically: a crash leaves either the old file or the new one."""
        data = {"invoices": [asdict(invoices[k]) for k in sorted(invoices)]}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        os.replace(tmp, self.path)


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
