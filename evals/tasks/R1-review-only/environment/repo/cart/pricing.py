"""Price a cart: coupon, tax, shipping, receipt."""
from .rounding import div_half_even, div_half_up

FREE_SHIPPING_CENTS = 5000
SHIPPING_CENTS = 599


def discount_cents(subtotal, coupon):
    """Discount for a subtotal, never more than the subtotal."""
    if coupon is None:
        return 0
    kind, value = coupon
    if kind == "percent":
        whole, rest = divmod(subtotal * value, 10000)
        raw = whole + (1 if rest > 5000 or (rest == 5000 and whole & 1) else 0)
    else:
        raw = value
    return min(raw, subtotal)


def discounted_subtotal(subtotal, discount):
    # discount is already capped, the clamp keeps callers with a raw
    # discount from going below zero
    return max(0, subtotal - discount)


def tax_cents(taxable, bps):
    """Tax on the whole discounted subtotal, rounded to whole cents."""
    return div_half_up(taxable * bps, 10000)


def quote(cart):
    """All amounts for the cart, in cents."""
    subtotal = cart.subtotal_cents()
    discount = discount_cents(subtotal, cart.coupon)
    taxable = discounted_subtotal(subtotal, discount)
    tax = tax_cents(taxable, cart.tax_bps)
    # flat shipping, free for big carts, none for an empty cart; not taxed
    shipping = 0 if subtotal == 0 or subtotal >= FREE_SHIPPING_CENTS else SHIPPING_CENTS
    return {
        "subtotal": subtotal,
        "discount": discount,
        "taxable": taxable,
        "tax": tax,
        "shipping": shipping,
        "total": taxable + tax + shipping,
    }


def format_cents(cents):
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}{whole}.{frac:02d}"


def receipt(cart):
    """Receipt text, one line per sku in sku order, then the totals."""
    q = quote(cart)
    out = []
    for line in cart.lines():
        out.append(
            f"{line.sku} x{line.quantity} @ {format_cents(line.unit_cents)}"
            f" = {format_cents(line.subtotal_cents)}"
        )
    out.append("subtotal " + format_cents(q["subtotal"]))
    if q["discount"]:
        out.append("discount -" + format_cents(q["discount"]))
    out.append("tax " + format_cents(q["tax"]))
    out.append("shipping " + format_cents(q["shipping"]))
    out.append("total " + format_cents(q["total"]))
    return "\n".join(out)
