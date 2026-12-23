"""Money helpers. Amounts are ints of cents."""
import re

_AMOUNT = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?")


def parse_amount(text):
    """Parse text such as '12.5', '-3.07' or '1,234.50' into cents."""
    s = text.strip()
    if not _AMOUNT.fullmatch(s):
        raise ValueError(f"not an amount: {text!r}")
    sign = -1 if s.startswith("-") else 1
    whole, _, frac = s.lstrip("-").replace(",", "").partition(".")
    cents = int(whole) * 100
    if frac:
        cents += int(frac.ljust(2, "0"))
    return sign * cents


def format_amount(cents):
    """Cents to text with two decimals, e.g. -307 -> '-3.07'."""
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}{whole}.{frac:02d}"


def split_evenly(total_cents, n):
    """Split total_cents into n parts that add up to the total.

    The parts differ by at most one cent. Leftover cents go one each to
    the first parts.
    """
    if type(n) is not int or n < 1:
        raise ValueError("n must be a positive int")
    sign = -1 if total_cents < 0 else 1
    base, extra = divmod(abs(total_cents), n)
    return [sign * (base + (1 if i < extra else 0)) for i in range(n)]
