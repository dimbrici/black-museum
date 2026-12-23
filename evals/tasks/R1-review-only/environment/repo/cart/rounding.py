"""Integer rounding helpers. Everything here works on ints only."""


def div_half_even(numerator, denominator):
    """numerator / denominator rounded to the nearest int, ties to even.

    Both arguments must be ints, numerator >= 0, denominator > 0.
    """
    quotient, remainder = divmod(numerator, denominator)
    twice = remainder * 2
    if twice > denominator or (twice == denominator and quotient % 2 == 1):
        quotient += 1
    return quotient


def div_half_up(numerator, denominator):
    """numerator / denominator rounded to the nearest int, ties upwards."""
    return (numerator * 2 + denominator) // (denominator * 2)
