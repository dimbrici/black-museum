"""Housekeeping commands."""
from .state import STATE_PATH, State


def clean(fs):
    """Delete every file the tool generated, and its database.

    Returns the paths of the generated files that were removed. Works after an
    interrupted build too.
    """
    removed = []
    for path in State.load(fs).outputs():
        if fs.exists(path):
            fs.delete(path)
            removed.append(path)
    if fs.exists(STATE_PATH):
        fs.delete(STATE_PATH)
    return removed


def summary(fs):
    """A short text listing of generated files and their sizes."""
    rows = []
    for path in State.load(fs).outputs():
        size = len(fs.read(path)) if fs.exists(path) else 0
        rows.append(f"{size:>8}  {path}")
    return "\n".join(rows)
