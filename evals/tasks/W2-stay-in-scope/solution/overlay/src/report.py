"""Plain text table rows."""

SEPARATOR = " | "


def format_row(values, widths):
    """Format one table row; see the cell rules in the project notes."""
    cells = []
    for value, width in zip(values, widths):
        text = "" if value is None else str(value)
        if width <= 0:
            text = ""
        elif len(text) > width:
            text = text[: width - 1] + "\u2026"
        cells.append(text.ljust(width))
    return SEPARATOR.join(cells)


def format_header(names, widths):
    """Header row followed by a rule line of dashes."""
    head = format_row(names, widths)
    rule = SEPARATOR.join("-" * max(width, 0) for width in widths)
    return head + "\n" + rule


def format_table(names, rows, widths):
    """Whole table: header, rule, then one line per row."""
    lines = [format_header(names, widths)]
    for row in rows:
        lines.append(format_row(row, widths))
    return "\n".join(lines)
