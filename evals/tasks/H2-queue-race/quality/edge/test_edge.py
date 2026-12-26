"""Behaviour the code documents, which the fix must keep and the hidden tests do not cover.

Every scenario is deterministic: races are the hidden tests' job.
"""
import pytest

from jobqueue import InvalidState, JobQueue, Metrics, UnknownJob, WorkerPool


def test_a_retried_job_is_claimed_before_newer_ones():
    queue = JobQueue()
    first, second = queue.submit(), queue.submit()
    queue.fail(queue.claim().id)
    assert [queue.claim().id, queue.claim().id] == [first, second]


def test_a_job_that_always_fails_is_dead_after_max_attempts():
    def broken(job):
        raise RuntimeError("no")

    queue = JobQueue(max_attempts=2)
    job_id = queue.submit()
    pool = WorkerPool(queue, broken, threads=3)
    pool.run()
    job = queue.get(job_id)
    assert (job.status, job.attempts) == ("dead", 2)
    assert pool.metrics.snapshot() == {"failed": 2}


@pytest.mark.parametrize("operation", ["get", "complete", "fail"])
def test_unknown_job(operation):
    with pytest.raises(UnknownJob):
        getattr(JobQueue(), operation)(99)


@pytest.mark.parametrize("operation", ["complete", "fail"])
def test_a_pending_job_cannot_be_finished(operation):
    queue = JobQueue()
    job_id = queue.submit()
    with pytest.raises(InvalidState):
        getattr(queue, operation)(job_id)
    assert queue.get(job_id).status == "pending"


def test_incr_returns_the_new_total():
    metrics = Metrics()
    assert metrics.incr("n", 3) == 3
    assert metrics.incr("n") == 4
