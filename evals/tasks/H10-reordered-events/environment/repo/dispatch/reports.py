"""Summaries for the operations dashboard."""
from collections import Counter


def by_state(tracker):
    return dict(Counter(tracker.job(i).state for i in tracker.job_ids()))


def usage(tracker):
    """``{job_id: units}`` for every job that used anything."""
    views = (tracker.job(i) for i in tracker.job_ids())
    return {v.id: v.units for v in views if v.units}


def retried(tracker):
    return [i for i in tracker.job_ids() if tracker.job(i).attempt > 1]


def render(tracker):
    lines = [f"{state}: {n}" for state, n in sorted(by_state(tracker).items())]
    lines.append(f"units billed: {sum(usage(tracker).values())}")
    if retried(tracker):
        lines.append("retried: " + ", ".join(retried(tracker)))
    return "\n".join(lines)


def waiting(tracker):
    """Queued jobs that have already failed at least once, with their error."""
    out = {}
    for job_id in tracker.job_ids():
        view = tracker.job(job_id)
        if view.state == "queued" and view.error is not None:
            out[job_id] = view.error
    return out


def transcript(tracker, job_id, limit=20):
    """The last ``limit`` log lines of a job under a one-line header."""
    view = tracker.job(job_id)
    header = f"{view.id} [{view.state}] attempt {view.attempt}, {view.progress}%"
    lines = list(view.log)
    if len(lines) > limit:
        lines = [f"... {len(lines) - limit} earlier line(s)", *lines[-limit:]]
    return "\n".join([header, *lines])
