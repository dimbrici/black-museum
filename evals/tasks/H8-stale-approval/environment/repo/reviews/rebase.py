"""Bring a change request up to date with its target branch.

The merge is a deliberately small line-based three-way merge: it succeeds when
the change and the target edited different lines of a file that kept the same
number of lines, or when only one side changed the file at all.
"""
from .errors import Conflict


def merge_text(base, ours, theirs):
    """Return the merged text, or raise ValueError on a conflict."""
    if ours == theirs:
        return ours
    if ours == base:
        return theirs
    if theirs == base:
        return ours
    if None in (base, ours, theirs):
        raise ValueError("edit/delete conflict")
    b, o, t = (x.split("\n") for x in (base, ours, theirs))
    if not len(b) == len(o) == len(t):
        raise ValueError("both sides changed the line count")
    merged = []
    for bl, ol, tl in zip(b, o, t):
        if ol == bl:
            merged.append(tl)
        elif tl in (bl, ol):
            merged.append(ol)
        else:
            raise ValueError("same line changed")
    return "\n".join(merged)


def rebase(store, target, cr_id, actor, now=0.0):
    """Rebase change ``cr_id`` onto the current target; all or nothing."""
    cr = store.get(cr_id)
    files, base, conflicts = {}, {}, []
    for path, ours in cr.files.items():
        theirs = target.read(path)
        try:
            files[path] = merge_text(cr.base.get(path), ours, theirs)
        except ValueError:
            conflicts.append(path)
            continue
        base[path] = theirs
    if conflicts:
        raise Conflict(conflicts)
    cr.files = files
    cr.base = base
    store.save(cr, actor=actor, action="rebase", now=now)
