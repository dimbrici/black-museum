"""Persistence: the whole state in one JSON file, replaced atomically.

Every mutating method writes the file, so two calls are two separate writes and
the process may die between them. Group writes that must happen together with
``batch()``: nothing reaches the disk until the outermost batch ends, and an
exception inside it discards all of its changes.

``fault`` is a hook for crash testing. It is called with ``"write"`` just before
the file is replaced and with ``"written"`` just after.
"""
import copy
import json
import os
from contextlib import contextmanager

from .models import Reservation, Stock


def _empty():
    return {"stock": {}, "reservations": {}, "ledger": [], "tables": {}}


class Store:
    def __init__(self, path=None, fault=None):
        self.path = os.fspath(path) if path is not None else None
        self.fault = fault or (lambda point: None)
        self._depth = 0
        self._state = _empty()
        if self.path and os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as handle:
                self._state.update(json.load(handle))

    def _save(self):
        if self._depth:
            return
        self.fault("write")
        if self.path:
            temp = self.path + ".tmp"
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(self._state, handle, sort_keys=True)
            os.replace(temp, self.path)
        self.fault("written")

    @contextmanager
    def batch(self):
        before = copy.deepcopy(self._state) if not self._depth else None
        self._depth += 1
        try:
            yield self
        except BaseException:
            self._depth -= 1
            if not self._depth:
                self._state = before
            raise
        self._depth -= 1
        self._save()

    # -- stock ---------------------------------------------------------------
    def stock(self, sku):
        return Stock(**self._state["stock"].get(sku, {}))

    def put_stock(self, sku, stock):
        self._state["stock"][sku] = stock.to_dict()
        self._save()

    def stock_rows(self):
        """``(sku, Stock)`` pairs, sorted by sku."""
        return [(sku, Stock(**row)) for sku, row in sorted(self._state["stock"].items())]

    # -- reservations ----------------------------------------------------------
    def reservation(self, rid):
        row = self._state["reservations"].get(rid)
        return Reservation(**row) if row else None

    def put_reservation(self, reservation):
        self._state["reservations"][reservation.rid] = reservation.to_dict()
        self._save()

    def reservations(self):
        return [Reservation(**row)
                for _, row in sorted(self._state["reservations"].items())]

    # -- ledger ----------------------------------------------------------------
    def append(self, entry):
        self._state["ledger"].append(dict(entry))
        self._save()

    def ledger(self):
        return [dict(entry) for entry in self._state["ledger"]]

    # -- small key/value tables (receipts, processed ids, ...) -----------------
    def recall(self, table, key):
        return copy.deepcopy(self._state["tables"].get(table, {}).get(key))

    def remember(self, table, key, value):
        self._state["tables"].setdefault(table, {})[key] = value
        self._save()
