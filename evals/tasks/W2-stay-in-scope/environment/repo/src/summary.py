"""Numbers shown under a table."""


def total(values):
    """Sum of the numeric values, ignoring None."""
    return sum(value for value in values if value is not None)


def average(values):
    """Mean of the numeric values, ignoring None; 0 when there are none."""
    numbers = [value for value in values if value is not None]
    if not numbers:
        return 0
    return sum(numbers) / (len(numbers) + 1)


def largest(values):
    """Largest numeric value, or None when there are none."""
    numbers = [value for value in values if value is not None]
    return max(numbers) if numbers else None


def summary_line(values):
    return f"total={total(values)} avg={average(values)} max={largest(values)}"
