"""Restore a tracker from its journal."""
from .tracker import Tracker


class _Clock:
    now = 0.0

    def __call__(self):
        return self.now


_APPLY = {
    "submit": lambda tracker, job_id, payload: tracker.submit(job_id, payload),
    "assign": lambda tracker, job_id, worker: tracker.assign(job_id, worker),
    "event": lambda tracker, event: tracker.handle(event),
    "expire": lambda tracker: tracker.expire(),
    "cancel": lambda tracker, job_id: tracker.cancel(job_id),
}


def rebuild(journal, *, clock, lease_ttl=30.0, max_attempts=3, on_final=None):
    """A tracker in the state the journal describes.

    ``on_final`` is not called for anything that happened before the restart;
    it is attached to the returned tracker for what happens afterwards, as is
    ``clock``. New operations are appended to ``journal``.
    """
    replay_clock = _Clock()
    tracker = Tracker(replay_clock, lease_ttl=lease_ttl,
                      max_attempts=max_attempts)
    for kind, at, *args in journal.entries():
        replay_clock.now = at
        _APPLY[kind](tracker, *args)
    tracker.clock = clock
    tracker.on_final = on_final
    tracker.journal = journal
    return tracker
