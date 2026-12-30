"""Checks run before anything is applied."""
from .errors import PreconditionFailed
from .model import ANY, Append, Delete, Rename, Write, paths_of

META = ".ck"


def check_path(path):
    parts = path.split("/")
    if any(p in ("", ".", "..") for p in parts) or "\\" in path:
        raise PreconditionFailed(f"bad path {path!r}")
    if parts[0] == META:
        raise PreconditionFailed(f"{path!r} is reserved")


def check(fs, changeset):
    """Raise PreconditionFailed if the change set cannot be applied."""
    for op in changeset.ops:
        for path in paths_of(op):
            check_path(path)
        if isinstance(op, (Write, Delete)) and op.expect is not ANY:
            if fs.read(op.path) != op.expect:
                raise PreconditionFailed(f"{op.path}: unexpected content")
        if isinstance(op, (Delete, Append)) and not fs.is_file(op.path):
            raise PreconditionFailed(f"{op.path}: no such file")
        if isinstance(op, Rename):
            if not fs.is_file(op.src):
                raise PreconditionFailed(f"{op.src}: no such file")
            if fs.is_file(op.dst):
                raise PreconditionFailed(f"{op.dst}: already exists")
        if isinstance(op, Write) and fs.is_dir(op.path):
            raise PreconditionFailed(f"{op.path}: is a directory")
