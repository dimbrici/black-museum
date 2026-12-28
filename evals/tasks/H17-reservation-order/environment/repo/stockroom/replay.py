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


def _apply(inventory, row):
    op = row["op"]
    at = float(row["at"])
    rid = row["reservation_id"]
    if op == "receive":
        inventory.receive(row["sku"], int(row["qty"]), now=at)
    elif op == "hold":
        inventory.hold(rid, row["sku"], int(row["qty"]), float(row["ttl"]), now=at)
    elif op == "confirm":
        inventory.confirm(rid, now=at)
    elif op == "cancel":
        inventory.cancel(rid, now=at)
    else:
        raise ValueError(f"unknown op {op!r}")


def replay_file(inventory, path):
    result = ReplayResult()
    for line, row in read_rows(path):
        try:
            _apply(inventory, row)
        except (StockroomError, ValueError, TypeError) as exc:
            result.rejected.append(Rejection(line, row["event_id"], str(exc)))
        else:
            result.applied += 1
    return result
