"""Turning a basket into a quote."""
from .errors import NotAllowed


def quote(resolver, user, basket):
    """`basket` is {sku: quantity}. Needs the "checkout" permission.

    Returns {"lines": [(sku, quantity, unit_cents)], "total": cents}.
    """
    if not resolver.can(user, "checkout"):
        raise NotAllowed(f"{user} may not check out")
    lines = []
    for sku in sorted(basket):
        quantity = basket[sku]
        if quantity < 1:
            raise ValueError("quantity must be at least 1")
        lines.append((sku, quantity, resolver.price(user, sku)))
    return {"lines": lines, "total": sum(q * unit for _, q, unit in lines)}
