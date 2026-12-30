"""Stock pre-merge hooks. A hook takes ``{path: text-or-None}`` and returns it."""


def strip_trailing_whitespace(files):
    return {p: None if t is None else "\n".join(l.rstrip() for l in t.split("\n"))
            for p, t in files.items()}


def final_newline(files):
    return {p: t if not t or t.endswith("\n") else t + "\n"
            for p, t in files.items()}
