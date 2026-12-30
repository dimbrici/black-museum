"""Reading batch files."""
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import Batch, Item

COLUMNS = ["id", "account", "amount", "email"]


class BatchError(ValueError):
    pass


def parse_cents(text):
    """"12.50" -> 1250. At most two decimals."""
    try:
        cents = Decimal(text.strip()) * 100
    except InvalidOperation:
        raise BatchError(f"bad amount {text!r}") from None
    if not cents.is_finite() or cents != cents.to_integral_value():
        raise BatchError(f"bad amount {text!r}")
    return int(cents)


def load_batch(path):
    path = Path(path)
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != COLUMNS:
            raise BatchError(f"expected columns {','.join(COLUMNS)}")
        items = [
            Item(row["id"].strip(), row["account"].strip(), parse_cents(row["amount"]), row["email"].strip())
            for row in reader
        ]
    return Batch(path.stem, items)
