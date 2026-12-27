"""Currencies and amounts.

Amounts are currently floats in major units.
"""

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


def round_money(value, currency):
    """Round an amount to the currency's decimals."""
    return round(value, exponent(currency))


def format_amount(value, currency):
    """The amount as text with the currency's decimals."""
    return f"{value:.{exponent(currency)}f}"
