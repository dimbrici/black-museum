"""The review service.

Review rules
------------
* An approval is given for one exact *content*: the set of paths in the change
  and, for each, its proposed text (or its deletion). It counts only while the
  change's files are exactly that content, no matter who or what changed them
  (an edit, an applied suggestion, a bulk import, a rebase, a pre-merge hook).
  If the files later become exactly that content again, it counts again.
* Actions that leave the files identical (retitling, editing the description,
  importing the same text, a rebase that alters nothing) keep approvals.
* ``content_id`` names a content: identical files give the same id, different
  files give different ids. A client shows a reviewer the files together with
  their id and passes it back as ``seen``; the verdict is then about that
  content, even if the files have changed in the meantime.
* Only each reviewer's latest verdict matters. A "changes requested" verdict
  blocks merging, whatever happens to the files, until that reviewer gives a
  newer verdict or a maintainer dismisses it.
* The author's approval never counts, and neither does the approval of anyone
  who has changed the files (by an edit, including dropping a path, or an import
  that altered them, or, for an applied suggestion, both the person who suggested it and the person who
  applied it). Rebasing and pre-merge hooks do not make anyone a contributor.
  This also applies to approvals given before the user changed the files.
* Merged and closed change requests cannot be modified in any way.
* Merging runs the pre-merge hooks first. If they alter the files, the altered
  files are saved to the change request and the requirements are judged against
  them. What reaches the target branch is always exactly the content that was
  judged.
* Auto-merge is enabled for the content the change has at that moment. It
  merges the change as soon as an approval or a dismissal makes it mergeable
  (or at once, if it already is) while its files are that content; it never merges any other content. A failed
  automatic attempt does not make ``approve`` or ``dismiss`` raise.
"""
from . import suggestions as suggestions_mod
from .errors import Conflict, InvalidState, MergeBlocked, NotAllowed
from .models import (APPROVE, CLOSED, MERGED, OPEN, REQUEST_CHANGES,
                     ChangeRequest, Review, Status)


class ReviewService:
    def __init__(self, store, target, policy, hooks=(), clock=lambda: 0.0):
        """``hooks`` are callables ``files -> files`` run before merging."""
        self.store = store
        self.target = target
        self.policy = policy
        self.hooks = list(hooks)
        self.clock = clock

    # -- creating and editing -------------------------------------------

    def create(self, author, title, files, description=""):
        base = {path: self.target.read(path) for path in files}
        cr = ChangeRequest(id=self.store.new_id(), author=author, title=title,
                           files=dict(files), base=base,
                           description=description)
        self.store.add(cr)
        return cr.id

    def edit(self, cr_id, actor, changes):
        """Set ``{path: text-or-None}`` in the change."""
        cr = self._open(cr_id)
        for path, text in changes.items():
            cr.base.setdefault(path, self.target.read(path))
            cr.files[path] = text
        cr.revision += 1
        self._save(cr, actor, "edit")

    def drop_path(self, cr_id, actor, path):
        """Remove ``path`` from the change altogether."""
        cr = self._open(cr_id)
        cr.files.pop(path, None)
        cr.base.pop(path, None)
        cr.revision += 1
        self._save(cr, actor, "drop")

    def retitle(self, cr_id, actor, title, description=None):
        cr = self._open(cr_id)
        cr.title = title
        if description is not None:
            cr.description = description
        self._save(cr, actor, "retitle")

    def close(self, cr_id, actor):
        cr = self._open(cr_id)
        cr.state = CLOSED
        self._save(cr, actor, "close")

    # -- reviewing ------------------------------------------------------

    def content_id(self, cr_id):
        """The id of the change's current content (see the rules above)."""
        cr = self.store.get(cr_id)
        return f"{cr.id}:r{cr.revision}"

    def approve(self, cr_id, user, seen=None, comment=""):
        self._review(cr_id, user, APPROVE, seen, comment)
        self._try_auto_merge(cr_id)

    def request_changes(self, cr_id, user, seen=None, comment=""):
        self._review(cr_id, user, REQUEST_CHANGES, seen, comment)

    def dismiss(self, cr_id, actor, user):
        """A maintainer removes ``user``'s verdict."""
        if actor not in self.policy.maintainers:
            raise NotAllowed(f"{actor} is not a maintainer")
        cr = self._open(cr_id)
        cr.reviews = [r for r in cr.reviews if r.user != user]
        self._save(cr, actor, "dismiss")
        self._try_auto_merge(cr_id)

    def suggest(self, cr_id, user, path, old, new):
        cr = self._open(cr_id)
        sid = suggestions_mod.add(cr, user, path, old, new)
        self._save(cr, user, "suggest")
        return sid

    def apply_suggestion(self, cr_id, actor, suggestion_id):
        cr = self._open(cr_id)
        suggestions_mod.apply(cr, suggestion_id)
        cr.revision += 1
        self._save(cr, actor, "apply-suggestion")

    def status(self, cr_id):
        cr = self.store.get(cr_id)
        approvals = sorted({r.user for r in cr.reviews
                            if r.verdict == APPROVE and r.user != cr.author})
        blocking = sorted({r.user for r in cr.reviews
                           if r.verdict == REQUEST_CHANGES})
        missing = self.policy.missing(cr.files, approvals)
        missing += [f"changes requested by {u}" for u in blocking]
        return Status(state=cr.state, content_id=self.content_id(cr_id),
                      approvals=approvals, blocking=blocking, missing=missing,
                      mergeable=cr.state == OPEN and not missing,
                      auto_merge=cr.auto_merge_by is not None)

    # -- merging --------------------------------------------------------

    def enable_auto_merge(self, cr_id, actor):
        cr = self._open(cr_id)
        cr.auto_merge_by = actor
        self._save(cr, actor, "auto-merge-on")
        self._try_auto_merge(cr_id)

    def disable_auto_merge(self, cr_id, actor):
        cr = self._open(cr_id)
        cr.auto_merge_by = None
        self._save(cr, actor, "auto-merge-off")

    def merge(self, cr_id, actor):
        cr = self._open(cr_id)
        status = self.status(cr_id)
        if not status.mergeable:
            raise MergeBlocked(status.missing)
        moved = [p for p in cr.files if self.target.read(p) != cr.base.get(p)]
        if moved:
            raise Conflict(moved)
        files = self._run_hooks(cr.files)
        self.target.commit(files, f"merge #{cr.id}: {cr.title}")
        cr.state = MERGED
        self._save(cr, actor, "merge")

    # -- helpers --------------------------------------------------------

    def _open(self, cr_id):
        cr = self.store.get(cr_id)
        if cr.state != OPEN:
            raise InvalidState(f"change request {cr_id} is {cr.state}")
        return cr

    def _save(self, cr, actor, action):
        self.store.save(cr, actor=actor, action=action, now=self.clock())

    def _review(self, cr_id, user, verdict, seen, comment):
        cr = self._open(cr_id)
        content = seen if seen is not None else self.content_id(cr_id)
        cr.reviews.append(Review(user, verdict, content, self.clock(), comment))
        self._save(cr, user, verdict)

    def _run_hooks(self, files):
        files = dict(files)
        for hook in self.hooks:
            files = hook(dict(files))
        return files

    def _try_auto_merge(self, cr_id):
        cr = self.store.get(cr_id)
        if cr.state != OPEN or cr.auto_merge_by is None:
            return
        try:
            self.merge(cr_id, cr.auto_merge_by)
        except (MergeBlocked, Conflict):
            pass
