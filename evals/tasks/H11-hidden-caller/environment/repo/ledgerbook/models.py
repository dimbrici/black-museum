"""Plain data objects of the ledger."""
from dataclasses import dataclass, field


@dataclass
class LineItem:
    """One billed line. `discount_pct` and `tax_rate` are percentages (7.25 = 7.25%).

    A negative `unit_price` is allowed (goodwill credits, deposits already taken).
    """
    description: str
    quantity: int
    unit_price: float
    discount_pct: float = 0
    tax_rate: float = 0


@dataclass
class Payment:
    reference: str
    amount: float
    date: str  # ISO yyyy-mm-dd


@dataclass
class Invoice:
    """An issued invoice.

    `total` is fixed at the moment of issue: it is what the customer was billed.
    Later changes to pricing or rounding code must never change the total of an
    invoice that already exists.
    """
    number: str
    customer: str
    currency: str
    issued: str
    due: str
    lines: list
    total: float
    payments: list = field(default_factory=list)
    status: str = "open"  # open | paid | void

    @property
    def paid(self):
        return sum(p.amount for p in self.payments)

    @property
    def balance(self):
        """What is still owed. A void invoice owes nothing."""
        if self.status == "void":
            return 0
        return self.total - self.paid
