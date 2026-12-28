"""Currencies and amounts.

Amounts are ints in minor units.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

#: Number of decimals of each supported currency.
EXPONENTS = {"USD": 2, "EUR": 2, "GBP": 2, "JPY": 0, "KWD": 3}


class UnknownCurrency(ValueError):
    pass


def exponent(currency):
    """Decimals used by `currency`; raises UnknownCurrency."""
    try:
        return EXPONENTS[currency]
    except KeyError:
        raise UnknownCurrency(currency) from None


def round_half_up(value):
    """A Decimal to the nearest int, halves away from zero."""
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(minor, percent):
    return round_half_up(Decimal(minor) * Decimal(str(percent)) / 100)


def to_minor(value, currency):
    return round_half_up(Decimal(str(value)).scaleb(exponent(currency)))


def parse_amount(text, currency):
    places = exponent(currency)
    match = re.fullmatch(r"\s*-?[0-9]+(?:\.([0-9]+))?\s*", text)
    if not match or len(match.group(1) or "") > places:
        raise ValueError(f"bad {currency} amount {text!r}")
    return to_minor(text.strip(), currency)


def format_amount(minor, currency):
    places = exponent(currency)
    return f"{Decimal(minor).scaleb(-places):.{places}f}"
