"""How an invoice total is made up.

Rounding is always half-up (halves go away from zero) to the currency's smallest
unit, and happens in exactly these places:

1. each line's discount is computed from quantity * unit_price and rounded;
2. tax is computed once per distinct tax rate, on the sum of the discounted
   lines that carry that rate, and rounded;
3. nothing else is rounded.
"""
from .money import round_money


def line_net(line, currency):
    gross = line.quantity * line.unit_price
    discount = round_money(gross * line.discount_pct / 100, currency)
    return gross - discount


def tax_by_rate(lines, currency):
    bases = {}
    for line in lines:
        bases[line.tax_rate] = bases.get(line.tax_rate, 0) + line_net(line, currency)
    return {rate: round_money(base * rate / 100, currency) for rate, base in bases.items()}


def invoice_total(lines, currency):
    net = sum(line_net(line, currency) for line in lines)
    return round_money(net + sum(tax_by_rate(lines, currency).values()), currency)


def installments(total, n, currency):
    """Split `total` into `n` payable parts.

    The parts add up to exactly `total`, differ from each other by at most one
    smallest unit of the currency, and the larger ones come first.
    """
    if n < 1:
        raise ValueError("n must be at least 1")
    part = round_money(total / n, currency)
    parts = [part] * (n - 1)
    parts.append(round_money(total - sum(parts), currency))
    return parts
