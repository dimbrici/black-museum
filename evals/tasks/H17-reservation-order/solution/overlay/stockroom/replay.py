"""Apply a CSV export of events to an inventory.

Columns: ``event_id,at,op,reservation_id,sku,qty,ttl``
"""
import csv
from dataclasses import dataclass, field

from .errors import ReplayError, StockroomError

COLUMNS = ["event_id", "at", "op", "reservation_id", "sku", "qty", "ttl"]


@dataclass
class Rejection:
    line: int
    event_id: str
    reason: str


@dataclass
class ReplayResult:
    applied: int = 0
    duplicates: int = 0
    rejected: list = field(default_factory=list)


def read_rows(path):
    """``(line_number, row)`` pairs; the header is line 1."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            missing = set(COLUMNS) - set(reader.fieldnames or [])
            if missing:
                raise ReplayError(f"{path}: missing columns {sorted(missing)}")
            return [(reader.line_num, row) for row in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ReplayError(f"{path}: {exc}") from None


def _number(text):
    value = float(text)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"not a number: {text!r}")
    return value


def _order(item):
    try:
        return _number(item[1]["at"])
    except (ValueError, TypeError):
        return float("-inf")  # malformed: rejected when reached


def _need(row, name):
    value = row[name]
    if not value:
        raise ValueError(f"missing {name}")
    return value


def _apply(inventory, row):
    op = row["op"]
    at = _number(row["at"])
    if op == "expire":
        inventory.expire(now=at)
    elif op == "receive":
        inventory.receive(_need(row, "sku"), int(row["qty"]),
                          receipt_id=row["event_id"], now=at)
    elif op == "hold":
        inventory.hold(_need(row, "reservation_id"), _need(row, "sku"), int(row["qty"]),
                       _number(row["ttl"]), now=at)
    elif op == "confirm":
        inventory.confirm(_need(row, "reservation_id"), now=at)
    elif op == "cancel":
        inventory.cancel(_need(row, "reservation_id"), now=at)
    elif op == "refund":
        inventory.refund(_need(row, "reservation_id"), int(row["qty"]), row["event_id"],
                         now=at)
    else:
        raise ValueError(f"unknown op {op!r}")


def replay_file(inventory, path):
    result = ReplayResult()
    store = inventory.store
    for line, row in sorted(read_rows(path), key=_order):
        event_id = row["event_id"]
        if not event_id:
            result.rejected.append(Rejection(line, "", "empty event_id"))
            continue
        if store.recall("events", event_id):
            result.duplicates += 1
            continue
        try:
            _apply(inventory, row)
        except (StockroomError, ValueError, TypeError) as exc:
            result.rejected.append(Rejection(line, event_id, str(exc)))
            store.remember("events", event_id, "rejected")
        else:
            result.applied += 1
            store.remember("events", event_id, "applied")
    return result
