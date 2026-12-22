"""Turn ranges back into text."""

from .ranges import merge_ranges


def format_range(pair):
    low, high = pair
    return str(low) if low == high else f"{low}-{high}"


def format_ranges(ranges):
    """Format ranges as "1-3,5,7-9" after merging them."""
    return ",".join(format_range(pair) for pair in merge_ranges(ranges))


def describe(ranges):
    """One line summary used in logs."""
    merged = merge_ranges(ranges)
    count = sum(high - low + 1 for low, high in merged)
    return f"{len(merged)} range(s), {count} number(s): {format_ranges(merged)}"
