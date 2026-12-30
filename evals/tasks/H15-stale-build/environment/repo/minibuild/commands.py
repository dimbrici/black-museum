"""The built-in commands.

A command takes `sources`, a list of (path, text) pairs with includes already
expanded, and the rule's arguments, and returns the output text. It depends on
nothing else.
"""
from .errors import BuildError


def concat(sources, args):
    """Join the inputs. `sep` goes between them; `banner` adds their names."""
    pieces = []
    for path, text in sources:
        if args.get("banner"):
            text = f"== {path} ==\n{text}"
        pieces.append(text)
    return args.get("sep", "").join(pieces)


def page(sources, args):
    """A titled page."""
    title = args.get("title", "Untitled")
    return f"# {title}\n\n{concat(sources, args)}"


def upper(sources, args):
    return concat(sources, args).upper()


def count(sources, args):
    """One line per input with its number of lines, then the total."""
    lines = [(path, len(text.splitlines())) for path, text in sources]
    rows = [f"{n} {path}" for path, n in lines]
    rows.append(f"{sum(n for _, n in lines)} total")
    return "\n".join(rows) + "\n"


def check(sources, args):
    """Pass the text through, refusing inputs that contain the marker."""
    marker = args.get("marker", "FIXME")
    for path, text in sources:
        if marker in text:
            raise BuildError(f"{path}: found {marker}")
    return concat(sources, args)


COMMANDS = {
    "check": check,
    "concat": concat,
    "count": count,
    "page": page,
    "upper": upper,
}
