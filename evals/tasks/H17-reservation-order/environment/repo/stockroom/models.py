"""Plain records stored by the inventory."""
from dataclasses import asdict, dataclass

HELD = "held"
CONFIRMED = "confirmed"
CANCELLED = "cancelled"


@dataclass
class Stock:
    available: int = 0
    held: int = 0
    sold: int = 0
    received: int = 0

    def balanced(self):
        return self.available + self.held + self.sold == self.received

    def to_dict(self):
        return asdict(self)


@dataclass
class Reservation:
    rid: str
    sku: str
    qty: int
    ttl: float
    status: str
    created_at: float
    expires_at: float

    def to_dict(self):
        return asdict(self)
