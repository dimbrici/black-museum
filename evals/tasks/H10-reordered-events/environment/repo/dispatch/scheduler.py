"""Hand queued jobs to idle workers, round-robin."""
from .models import QUEUED, RUNNING


def busy_workers(tracker):
    views = (tracker.job(i) for i in tracker.job_ids())
    return {v.worker_id for v in views if v.state == RUNNING}


def dispatch(tracker, workers):
    """Assign as many queued jobs as there are idle ``workers``."""
    idle = [w for w in workers if w not in busy_workers(tracker)]
    queued = [i for i in tracker.job_ids() if tracker.job(i).state == QUEUED]
    return [tracker.assign(job_id, worker)
            for job_id, worker in zip(queued, idle)]


def tick(tracker, workers):
    """One scheduling round: reclaim lapsed jobs, then dispatch."""
    lapsed = tracker.expire()
    return lapsed, dispatch(tracker, workers)
