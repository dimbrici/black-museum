"""Human-readable preview of a change set."""
from .model import Append, Delete, Rename, Write


def describe(op):
    if isinstance(op, Write):
        return f"write  {op.path} ({len(op.content)} chars)"
    if isinstance(op, Delete):
        return f"delete {op.path}"
    if isinstance(op, Rename):
        return f"rename {op.src} -> {op.dst}"
    if isinstance(op, Append):
        return f"append {op.path} (+{len(op.text)} chars)"
    raise TypeError(op)


def preview(changeset):
    lines = [f"change set {changeset.id}: {len(changeset.ops)} operation(s)"]
    lines += ["  " + describe(op) for op in changeset.ops]
    return "\n".join(lines)
