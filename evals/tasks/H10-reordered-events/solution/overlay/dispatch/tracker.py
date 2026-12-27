"""The job tracker.

Rules
-----
Identity. An event is identified by ``(job_id, attempt, seq)``; delivering it
again has no effect at all. An event is *genuine* only if that attempt of that
job was assigned to ``worker_id``; anything else is ignored entirely.
``handle`` returns False for an ignored or repeated event and True for a
genuine new one.

Attempts. ``assign`` starts attempt 1, 2, 3, ... of a queued job. The
*current* attempt is the one the job is running now. An attempt ends when it
succeeds, fails, lets its lease lapse, or the job is cancelled. Only events of
the current attempt change the job's state, progress, result, error or lease.
Events of ended or replaced attempts never do, even before the next attempt
has reported anything.

Order. Events of an attempt may arrive in any order. ``succeeded`` or
``failed`` ends the attempt as soon as it arrives, even before ``started``.
``progress`` is the percent of the highest-``seq`` progress event received from
the current attempt; a new attempt starts at 0 and success sets 100.

Log and usage. Every genuine new event counts, whatever its attempt and
whatever the job's state: its ``units`` are added to the job's ``units``, and a
``log`` event's line is added to ``log``, which is ordered by
``(attempt, seq)``.

Retries. A failed or lapsed attempt leaves the job queued, with ``error`` set
(the event's error, or "lease expired"), or failed if it was attempt number
``max_attempts``. ``assign`` and success clear ``error``.

Leases. ``assign`` sets ``deadline`` to now + ``lease_ttl``. Every genuine new
event of the current attempt moves it to ``sent_at + lease_ttl`` if that is
later (when it was sent, not when it arrived). ``expire`` ends every running
attempt whose deadline is <= now; nothing else does.

Final states. succeeded, failed and cancelled are final. ``on_final(job_id,
state)`` is called exactly once for each job, when it becomes final, and the
tracker already reflects the operation that caused it; the callback may call
back into the tracker.

Restart. ``replay.rebuild`` on this tracker's journal gives the same
``job()`` views, and treats every later event the same way this tracker would.
"""
from .errors import InvalidState, UnknownJob
from .events import (FAILED_EVENT, LOG, PROGRESS, SUCCEEDED_EVENT)
from .journal import Journal
from .models import (CANCELLED, FAILED, FINAL, QUEUED, RUNNING, SUCCEEDED, Job,
                     JobView, Lease)


class Tracker:
    def __init__(self, clock, lease_ttl=30.0, max_attempts=3, on_final=None,
                 journal=None):
        """``clock`` is a zero-argument callable returning the current time."""
        self.clock = clock
        self.lease_ttl = lease_ttl
        self.max_attempts = max_attempts
        self.on_final = on_final
        self.journal = journal if journal is not None else Journal()
        self._jobs = {}
        self._leases = {}  # (job_id, attempt) -> worker_id
        self._seen = set()  # (job_id, attempt, seq)
        self._lines = {}  # job_id -> {(attempt, seq): line}
        self._progress_seq = {}  # (job_id, attempt) -> seq

    # -- dispatcher operations ------------------------------------------

    def submit(self, job_id, payload=None):
        if job_id in self._jobs:
            raise InvalidState(f"job {job_id} already exists")
        self._jobs[job_id] = Job(job_id, payload)
        self.journal.record("submit", self.clock(), job_id, payload)

    def assign(self, job_id, worker_id):
        job = self._get(job_id)
        if job.state != QUEUED:
            raise InvalidState(f"job {job_id} is {job.state}")
        job.attempt += 1
        job.state = RUNNING
        job.worker_id = worker_id
        job.error = None
        job.progress = 0
        job.deadline = self.clock() + self.lease_ttl
        self._leases[job_id, job.attempt] = worker_id
        self.journal.record("assign", self.clock(), job_id, worker_id)
        return Lease(job_id, job.attempt, worker_id)

    def expire(self):
        """End lapsed attempts; returns the ids of the affected jobs."""
        now = self.clock()
        lapsed = [j for j in self._jobs.values()
                  if j.state == RUNNING and j.deadline <= now]
        if lapsed:
            self.journal.record("expire", now)
        finals = []
        for job in lapsed:
            self._end_attempt(job, "lease expired")
            if job.state == FAILED:
                finals.append(job)
        for job in finals:
            self._notify(job)
        return [j.id for j in lapsed]

    def cancel(self, job_id):
        job = self._get(job_id)
        if job.state in FINAL:
            raise InvalidState(f"job {job_id} is {job.state}")
        self.journal.record("cancel", self.clock(), job_id)
        self._finish(job, CANCELLED)
        self._notify(job)

    # -- worker reports -------------------------------------------------

    def handle(self, event):
        key = (event.job_id, event.attempt, event.seq)
        owner = self._leases.get((event.job_id, event.attempt))
        if owner is None or owner != event.worker_id or key in self._seen:
            return False
        job = self._jobs[event.job_id]
        self._seen.add(key)
        self.journal.record("event", self.clock(), event)
        job.units += event.units
        if event.type == LOG:
            lines = self._lines.setdefault(job.id, {})
            lines[event.attempt, event.seq] = event.data["line"]
            job.log = [lines[k] for k in sorted(lines)]
        if job.state == RUNNING and event.attempt == job.attempt:
            self._apply(job, event)
        return True

    def _apply(self, job, event):
        job.deadline = max(job.deadline, event.sent_at + self.lease_ttl)
        if event.type == PROGRESS:
            last = self._progress_seq.get((job.id, job.attempt))
            if last is None or event.seq > last:
                self._progress_seq[job.id, job.attempt] = event.seq
                job.progress = event.data["percent"]
        elif event.type == SUCCEEDED_EVENT:
            job.result = event.data.get("result")
            job.error = None
            job.progress = 100
            self._finish(job, SUCCEEDED)
            self._notify(job)
        elif event.type == FAILED_EVENT:
            self._end_attempt(job, event.data.get("error"))
            if job.state == FAILED:
                self._notify(job)

    # -- queries --------------------------------------------------------

    def job(self, job_id):
        j = self._get(job_id)
        return JobView(j.id, j.state, j.attempt, j.worker_id, j.progress,
                       j.result, j.error, j.deadline, tuple(j.log), j.units)

    def job_ids(self):
        return sorted(self._jobs)

    # -- helpers --------------------------------------------------------

    def _get(self, job_id):
        try:
            return self._jobs[job_id]
        except KeyError:
            raise UnknownJob(job_id) from None

    def _end_attempt(self, job, error):
        job.error = error
        if job.attempt >= self.max_attempts:
            self._finish(job, FAILED)
        else:
            job.state = QUEUED
            job.worker_id = None
            job.deadline = None
            job.progress = 0

    def _finish(self, job, state):
        job.state = state
        job.worker_id = None
        job.deadline = None

    def _notify(self, job):
        if self.on_final is not None:
            self.on_final(job.id, job.state)
