"""`@include` handling."""
from .errors import IncludeError
from .fs import dirname, join

DIRECTIVE = "@include "


def resolve(fs, name, including, include_dirs):
    """The file that `@include name` in `including` refers to."""
    for directory in (dirname(including), *include_dirs):
        candidate = join(directory, name)
        if fs.exists(candidate):
            return candidate
    raise IncludeError(f"{including}: cannot find {name}")


def expand(fs, path, include_dirs, used=None, stack=()):
    """Return the text of `path` with includes replaced.

    If `used` is a list, the path of every included file is appended to it.
    """
    if path in stack:
        raise IncludeError(" -> ".join((*stack, path)) + ": include cycle")
    out = []
    for line in fs.read(path).splitlines(keepends=True):
        if not line.startswith(DIRECTIVE):
            out.append(line)
            continue
        name = line[len(DIRECTIVE):].strip()
        found = resolve(fs, name, path, include_dirs)
        if used is not None:
            used.append(found)
        text = expand(fs, found, include_dirs, used, (*stack, path))
        if text and not text.endswith("\n"):
            text += "\n"
        out.append(text)
    return "".join(out)
