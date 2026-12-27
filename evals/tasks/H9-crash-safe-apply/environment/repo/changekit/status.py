"""What is in the workspace."""


def walk(fs, top=""):
    """Yield every file path under ``top``, skipping the ``.ck`` directory."""
    for name in fs.listdir(top):
        path = f"{top}/{name}" if top else name
        if path == ".ck":
            continue
        if fs.is_dir(path):
            yield from walk(fs, path)
        else:
            yield path


def tree(fs):
    """``{path: content}`` for all user files."""
    return {path: fs.read(path) for path in walk(fs)}
