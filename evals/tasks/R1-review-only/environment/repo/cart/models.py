"""Cart data model. Money is always an int number of cents."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    sku: str
    unit_cents: int
    quantity: int

    @property
    def subtotal_cents(self):
        return self.unit_cents * self.quantity


class Cart:
    def __init__(self, tax_bps=0):
        if type(tax_bps) is not int or not 0 <= tax_bps <= 10000:
            raise ValueError("tax_bps must be an int between 0 and 10000")
        self.tax_bps = tax_bps
        self.coupon = None
        self._lines = {}

    def add_item(self, sku, unit_cents, quantity=1):
        sku = sku.strip().upper()
        if not sku:
            raise ValueError("sku must not be empty")
        if type(unit_cents) is not int or unit_cents < 0:
            raise ValueError("unit price must be a non-negative int of cents")
        if type(quantity) is not int or quantity == 0:
            raise ValueError("quantity must be a positive integer")
        old = self._lines.get(sku)
        if old is not None and old.unit_cents != unit_cents:
            raise ValueError("price mismatch for " + sku)
        merged = quantity + (old.quantity if old else 0)
        self._lines[sku] = Line(sku, unit_cents, merged)

    def remove_item(self, sku):
        self._lines.pop(sku.strip().upper(), None)

    def apply_coupon(self, kind, value):
        if kind not in ("percent", "fixed"):
            raise ValueError("unknown coupon kind")
        if type(value) is not int or value < 0:
            raise ValueError("coupon value must be a non-negative int")
        if kind == "percent" and value > 10000:
            raise ValueError("percent coupon is in basis points, at most 10000")
        self.coupon = (kind, value)

    def lines(self):
        return sorted(self._lines.values(), key=lambda line: line.sku)

    def subtotal_cents(self):
        return sum(line.subtotal_cents for line in self._lines.values())
