"""Bulk import: overwrite many files of a change from an external export.

Used by release tooling to push regenerated files (translations, API stubs)
into an existing change request in one go.
"""
import json


def parse_bundle(text):
    """Parse ``{"files": {path: text-or-null}, "prefix": "..."}``."""
    data = json.loads(text)
    files = data.get("files")
    if not isinstance(files, dict):
        raise ValueError("bundle has no files")
    prefix = data.get("prefix", "")
    out = {}
    for path, body in files.items():
        if body is not None and not isinstance(body, str):
            raise ValueError(f"bad content for {path}")
        out[normalize(prefix + path)] = body
    return out


def normalize(path):
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts or not parts:
        raise ValueError(f"bad path {path!r}")
    return "/".join(parts)


def import_bundle(store, target, cr_id, actor, text, now=0.0):
    """Write the bundle's files into change ``cr_id``; returns changed paths."""
    files = parse_bundle(text)
    cr = store.get(cr_id)
    changed = []
    for path, body in files.items():
        if path in cr.files and cr.files[path] == body:
            continue
        cr.base.setdefault(path, target.read(path))
        cr.files[path] = body
        changed.append(path)
    store.save(cr, actor=actor, action="import", now=now)
    return sorted(changed)
