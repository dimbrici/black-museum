"""Stock levels."""


def low_stock(levels, minimum=5):
    """Names of items whose level is below minimum, sorted."""
    return sorted(name for name, level in levels.items() if level < minimum)
