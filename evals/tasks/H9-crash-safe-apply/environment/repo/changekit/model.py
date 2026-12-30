"""Operations and change sets."""
from dataclasses import dataclass


class _Any:
    def __repr__(self):
        return "ANY"


ANY = _Any()
"""Default ``expect``: no requirement on the current content."""


@dataclass(frozen=True)
class Write:
    """Create or overwrite ``path``.

    ``expect`` is the content the file must have at that moment: a string,
    ``None`` for "must not exist", or ``ANY``.
    """
    path: str
    content: str
    expect: object = ANY


@dataclass(frozen=True)
class Delete:
    """Remove ``path``, which must be an existing file."""
    path: str
    expect: object = ANY


@dataclass(frozen=True)
class Rename:
    """Move file ``src`` (which must exist) to ``dst`` (which must not)."""
    src: str
    dst: str


@dataclass(frozen=True)
class Append:
    """Append ``text`` to the existing file ``path``."""
    path: str
    text: str


@dataclass(frozen=True)
class ChangeSet:
    id: str
    ops: tuple

    def __init__(self, id, ops):
        if not id or "\n" in id:
            raise ValueError("bad change set id")
        object.__setattr__(self, "id", id)
        object.__setattr__(self, "ops", tuple(ops))


def paths_of(op):
    if isinstance(op, Rename):
        return (op.src, op.dst)
    return (op.path,)
