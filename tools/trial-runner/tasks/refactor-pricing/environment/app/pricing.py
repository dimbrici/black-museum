from decimal import ROUND_HALF_UP, Decimal


def quote(items, tier, coupon):
    if len(items) == 0:
        return "0.00"
    subtotal = Decimal(0)
    for entry in items:
        price = Decimal(entry[0])
        qty = entry[1]
        line = price * qty
        subtotal = subtotal + line
    gross = subtotal
    total = subtotal
    name = tier.lower()
    discount = Decimal(0)
    if name == "gold":
        discount = total * Decimal("0.10")
    elif name == "silver":
        discount = total * Decimal("0.05")
    total = total - discount
    coupon_amount = Decimal(0)
    if coupon == "SAVE5":
        coupon_amount = Decimal("5.00")
    total = total - coupon_amount
    total = max(total, Decimal(0))
    shipping = Decimal("4.99")
    if gross >= Decimal(50):
        shipping = Decimal("0.00")
    total = total + shipping
    rounded = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(rounded)
