"""Small helpers for inclusive integer ranges such as page selections."""


def parse_range(text):
    """Parse "a-b" into (a, b) and "a" into (a, a). Both ends are inclusive.

    Raises ValueError when the start is greater than the end or the text is
    not made of integers.
    """
    text = text.strip()
    if "-" in text:
        left, right = text.split("-", 1)
        low, high = int(left), int(right)
    else:
        low = high = int(text)
    if low > high:
        raise ValueError(f"range start after end: {text}")
    return (low, high)


def merge_ranges(ranges):
    """Merge overlapping or touching (low, high) pairs into a sorted list.

    (1, 3) and (4, 6) touch, so they merge into (1, 6).
    """
    merged = []
    for low, high in sorted(ranges):
        if merged and low <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], high)
        else:
            merged.append((low, high))
    return merged


def expand(ranges):
    """Return every integer covered by the ranges, sorted, without repeats."""
    numbers = set()
    for low, high in ranges:
        numbers.update(range(low, high + 1))
    return sorted(numbers)


def contains(ranges, number):
    """True when number lies inside any of the (low, high) pairs."""
    return any(low <= number <= high for low, high in ranges)


def total_length(ranges):
    """Count the distinct integers covered by the ranges."""
    return len(expand(ranges))


def parse_many(text):
    """Parse "1-3,5,7-9" into a list of (low, high) pairs."""
    parts = [part for part in text.split(",") if part.strip()]
    return [parse_range(part) for part in parts]
