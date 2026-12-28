"""Review suggestions: small text replacements the reviewer proposes."""
from .errors import Conflict, InvalidState, NotFound
from .models import Suggestion


def add(cr, user, path, old, new):
    """Attach a suggestion to ``cr`` and return its id."""
    if path not in cr.files or cr.files[path] is None:
        raise NotFound(f"{path} is not edited by this change")
    sid = len(cr.suggestions) + 1
    cr.suggestions.append(Suggestion(sid, user, path, old, new))
    return sid


def find(cr, suggestion_id):
    for s in cr.suggestions:
        if s.id == suggestion_id:
            return s
    raise NotFound(f"no suggestion {suggestion_id}")


def apply(cr, suggestion_id):
    """Apply a pending suggestion to the change's files (in place)."""
    s = find(cr, suggestion_id)
    if s.applied:
        raise InvalidState("suggestion already applied")
    text = cr.files.get(s.path)
    if text is None or s.old not in text:
        raise Conflict([s.path])
    cr.files[s.path] = text.replace(s.old, s.new, 1)
    s.applied = True
    return s
