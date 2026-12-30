import pytest

from dispatch import (FAILED_EVENT, LOG, PROGRESS, SUCCEEDED, SUCCEEDED_EVENT,
                      Event, InvalidState, Tracker, rebuild)


def ev(lease, seq, type, at=0.0, **data):
    return Event(lease.job_id, lease.attempt, lease.worker_id, seq, type, at, data)


def test_same_attempt_numbers_in_different_jobs():
    t = Tracker(lambda: 0.0)
    for j in ("a", "b"):
        t.submit(j)
    a, b = t.assign("a", "w"), t.assign("b", "w")
    assert t.handle(ev(a, 1, LOG, line="x")) is True
    assert t.handle(ev(b, 1, LOG, line="y")) is True
    assert (t.job("a").log, t.job("b").log) == (("x",), ("y",))


def test_success_clears_error_and_failure_requeues():
    t = Tracker(lambda: 0.0)
    t.submit("j")
    a = t.assign("j", "w")
    t.handle(ev(a, 1, PROGRESS, percent=80))
    t.handle(ev(a, 2, FAILED_EVENT, error="e"))
    assert (t.job("j").progress, t.job("j").error) == (0, "e")
    b = t.assign("j", "w")
    t.handle(ev(b, 1, SUCCEEDED_EVENT, result=1))
    assert (t.job("j").state, t.job("j").error) == (SUCCEEDED, None)
    with pytest.raises(InvalidState):
        t.cancel("j")


def test_restart_keeps_duplicates_ignored():
    t = Tracker(lambda: 0.0)
    t.submit("j")
    a = t.assign("j", "w")
    line = ev(a, 1, LOG, line="x")
    t.handle(line)
    other = rebuild(t.journal, clock=lambda: 0.0)
    assert other.handle(line) is False
