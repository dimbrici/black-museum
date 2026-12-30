"""Collect the generated files into a release folder."""
from .state import digest

MANIFEST = "MANIFEST"


def package(fs, builder, dest="dist"):
    """Copy every generated file to `dest` and write a manifest.

    `dest` belongs to the packager: files from an earlier release that are not
    part of this one are removed. Returns the list of packaged paths.
    """
    wanted = builder.outputs()
    lines = []
    for path in wanted:
        text = fs.read(path)
        fs.write(f"{dest}/{path}", text)
        lines.append(f"{digest(text)[:12]}  {path}")
    keep = {f"{dest}/{path}" for path in wanted} | {f"{dest}/{MANIFEST}"}
    for path in fs.files():
        if path.startswith(dest + "/") and path not in keep:
            fs.delete(path)
    fs.write(f"{dest}/{MANIFEST}", "".join(line + "\n" for line in lines))
    return wanted
