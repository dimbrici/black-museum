"""Order reports built on the pricing module."""
from .pricing import compute


def order_total(order):
    """order is {"lines": [{"price": cents, "qty": n}, ...]}."""
    return compute([(line["price"], line["qty"]) for line in order["lines"]])


def summary(orders):
    totals = [order_total(order) for order in orders]
    return {"count": len(totals), "revenue": sum(totals)}
