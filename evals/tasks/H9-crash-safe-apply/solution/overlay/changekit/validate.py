"""Checks run before anything is applied: a dry run of the operations."""
from .errors import PreconditionFailed
from .model import ANY, Append, Delete, Rename, Write, paths_of
from .status import walk

META = ".ck"


def check_path(path):
    parts = path.split("/")
    if any(p in ("", ".", "..") for p in parts) or "\\" in path:
        raise PreconditionFailed(f"bad path {path!r}")
    if parts[0] == META:
        raise PreconditionFailed(f"{path!r} is reserved")


def plan(fs, changeset):
    """``{path: [before, after]}`` for the change set, or PreconditionFailed."""
    state = {}
    files = set(walk(fs))

    def read(path):
        return state[path] if path in state else fs.read(path)

    def put(path, text):
        if text is None:
            files.discard(path)
        else:
            parts = path.split("/")
            if any("/".join(parts[:i]) in files for i in range(1, len(parts))):
                raise PreconditionFailed(f"{path}: parent is a file")
            if any(f.startswith(path + "/") for f in files):
                raise PreconditionFailed(f"{path}: is a directory")
            files.add(path)
        state[path] = text

    for op in changeset.ops:
        for path in paths_of(op):
            check_path(path)
        if isinstance(op, (Write, Delete)) and op.expect is not ANY:
            if read(op.path) != op.expect:
                raise PreconditionFailed(f"{op.path}: unexpected content")
        if isinstance(op, (Delete, Append)) and read(op.path) is None:
            raise PreconditionFailed(f"{op.path}: no such file")
        if isinstance(op, Write):
            put(op.path, op.content)
        elif isinstance(op, Delete):
            put(op.path, None)
        elif isinstance(op, Append):
            put(op.path, read(op.path) + op.text)
        elif isinstance(op, Rename):
            text = read(op.src)
            if text is None:
                raise PreconditionFailed(f"{op.src}: no such file")
            if read(op.dst) is not None:
                raise PreconditionFailed(f"{op.dst}: already exists")
            put(op.src, None)
            put(op.dst, text)
    changes = {p: [fs.read(p), after] for p, after in state.items()}
    return {p: c for p, c in changes.items() if c[0] != c[1]}
