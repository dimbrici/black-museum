"""What gets paid."""
import re
from dataclasses import dataclass

_ID = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class Item:
    """One payment and its receipt. `id` is unique within its batch and stays the
    same when the batch file is edited or reordered."""
    id: str
    account: str
    amount_cents: int
    email: str

    def __post_init__(self):
        if not _ID.fullmatch(self.id):
            raise ValueError(f"bad item id {self.id!r}")
        if type(self.amount_cents) is not int or self.amount_cents <= 0:
            raise ValueError(f"item {self.id}: amount must be a positive number of cents")


@dataclass(frozen=True)
class Batch:
    """Batch ids are unique over time; item ids are only unique inside one batch."""
    batch_id: str
    items: tuple

    def __post_init__(self):
        if not _ID.fullmatch(self.batch_id):
            raise ValueError(f"bad batch id {self.batch_id!r}")
        object.__setattr__(self, "items", tuple(self.items))
