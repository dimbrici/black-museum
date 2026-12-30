import itertools

import pytest

from dispatch import (CANCELLED, FAILED, FAILED_EVENT, HEARTBEAT, LOG,
                      PROGRESS, QUEUED, RUNNING, STARTED, SUCCEEDED,
                      SUCCEEDED_EVENT, Event, InvalidState, Tracker, rebuild)
from dispatch import reports


class World:
    def __init__(self, **kw):
        self.now = 0.0
        self.finals = []
        kw.setdefault("on_final", lambda j, s: self.finals.append((j, s)))
        self.t = Tracker(self.clock, **kw)

    def clock(self):
        return self.now

    def start(self, job="j", worker="w1"):
        if job not in self.t.job_ids():
            self.t.submit(job, {"n": 1})
        return self.t.assign(job, worker)

    def job(self, job="j"):
        return self.t.job(job)

    def restored(self, **kw):
        return rebuild(self.t.journal, clock=self.clock, **kw)


def ev(lease, seq, type, at=0.0, units=0, **data):
    return Event(lease.job_id, lease.attempt, lease.worker_id, seq, type, at,
                 data, units)


def test_duplicate_has_no_effect():
    w = World()
    a = w.start()
    log = ev(a, 1, LOG, units=3, line="x")
    assert w.t.handle(log) is True
    before = w.job()
    w.now = 10
    assert w.t.handle(log) is False
    assert w.job() == before
    assert before.units == 3 and before.log == ("x",)


def test_duplicate_failure_uses_one_attempt():
    w = World(max_attempts=2)
    a = w.start()
    failed = ev(a, 1, FAILED_EVENT, error="boom")
    w.t.handle(failed)
    b = w.start(worker="w2")
    w.t.handle(failed)
    assert (w.job().state, w.job().attempt, w.job().error) == (RUNNING, 2, None)
    w.t.handle(ev(b, 1, FAILED_EVENT, error="again"))
    assert (w.job().state, w.job().error) == (FAILED, "again")
    assert w.finals == [("j", FAILED)]


def test_wrong_worker_or_unassigned_attempt_ignored():
    w = World()
    a = w.start()
    before = w.job()
    for bad in (Event("j", 1, "intruder", 1, SUCCEEDED_EVENT, 0.0, {}, 5),
                Event("j", 2, "w1", 1, LOG, 0.0, {"line": "x"}, 5),
                Event("nope", 1, "w1", 1, LOG, 0.0, {"line": "x"}, 5)):
        assert w.t.handle(bad) is False
    assert w.job() == before
    # the rejected report must not shadow the genuine one with the same seq
    assert w.t.handle(ev(a, 1, LOG, line="real")) is True
    assert w.job().log == ("real",)


def test_same_seq_in_new_attempt_is_new():
    w = World()
    a = w.start()
    w.t.handle(ev(a, 1, FAILED_EVENT, error="e"))
    b = w.start(worker="w1")
    assert w.t.handle(ev(b, 1, SUCCEEDED_EVENT, result=2)) is True
    assert w.job().result == 2


@pytest.mark.parametrize("late", [SUCCEEDED_EVENT, FAILED_EVENT, PROGRESS])
def test_replaced_worker_cannot_change_state(late):
    w = World()
    a = w.start()
    w.now = 31
    w.t.expire()
    b = w.start(worker="w2")
    before = w.job()
    w.t.handle(ev(a, 1, late, at=40, result="stale", error="x", percent=90))
    assert w.job() == before
    assert w.finals == []


def test_lapsed_attempt_cannot_finish_queued_job():
    w = World()
    a = w.start()
    w.now = 31
    w.t.expire()
    w.t.handle(ev(a, 1, SUCCEEDED_EVENT, at=1, result="late"))
    assert (w.job().state, w.job().result, w.job().error) == (
        QUEUED, None, "lease expired")


def test_usage_and_log_from_replaced_and_finished_attempts():
    w = World()
    a = w.start()
    w.now = 31
    w.t.expire()
    b = w.start(worker="w2")
    w.t.handle(ev(b, 2, LOG, units=1, line="b2"))
    w.t.handle(ev(a, 2, LOG, units=10, line="a2"))
    w.t.handle(ev(b, 3, SUCCEEDED_EVENT, units=100))
    w.t.handle(ev(a, 1, LOG, units=1000, line="a1"))
    w.t.handle(ev(b, 1, LOG, units=10000, line="b1"))
    assert w.job().log == ("a1", "a2", "b1", "b2")
    assert w.job().units == 11111
    assert reports.usage(w.t) == {"j": 11111}
    assert w.finals == [("j", SUCCEEDED)]


def test_progress_follows_highest_seq():
    w = World()
    a = w.start()
    w.t.handle(ev(a, 4, PROGRESS, percent=60))
    w.t.handle(ev(a, 2, PROGRESS, percent=20))
    assert w.job().progress == 60
    w.t.handle(ev(a, 5, PROGRESS, percent=50))
    assert w.job().progress == 50
    w.t.handle(ev(a, 6, FAILED_EVENT, error="e"))
    b = w.start(worker="w2")
    assert w.job().progress == 0
    w.t.handle(ev(b, 1, PROGRESS, percent=5))
    assert w.job().progress == 5


def test_any_order_gives_same_outcome():
    def build(order):
        w = World()
        a = w.start()
        events = [ev(a, 1, STARTED), ev(a, 2, LOG, units=1, line="one"),
                  ev(a, 3, PROGRESS, percent=50),
                  ev(a, 4, LOG, units=2, line="two"),
                  ev(a, 5, SUCCEEDED_EVENT, result="r")]
        for i in order:
            w.t.handle(events[i])
            w.t.handle(events[i])
        return w.job(), w.finals

    expected = build(range(5))
    assert expected[0].progress == 100
    for order in itertools.permutations(range(5)):
        assert build(order) == expected


def test_lease_extends_from_send_time():
    w = World()
    a = w.start()
    w.now = 25
    w.t.handle(ev(a, 1, HEARTBEAT, at=5))
    assert w.job().deadline == 35
    w.t.handle(ev(a, 3, HEARTBEAT, at=20))
    w.t.handle(ev(a, 2, HEARTBEAT, at=10))
    assert w.job().deadline == 50


def test_redelivered_heartbeat_cannot_keep_worker_alive():
    w = World()
    a = w.start()
    beat = ev(a, 1, HEARTBEAT, at=10)
    w.now = 10
    w.t.handle(beat)
    for w.now in (30, 39):
        w.t.handle(beat)
        assert w.t.expire() == []
    w.now = 40
    w.t.handle(beat)
    assert w.t.expire() == ["j"]


def test_late_event_is_accepted_until_expire_runs():
    w = World()
    a = w.start()
    w.now = 100
    w.t.handle(ev(a, 1, SUCCEEDED_EVENT, at=29, result=1))
    assert w.job().state == SUCCEEDED
    assert w.t.expire() == []


def test_expiry_exhausts_attempts():
    w = World(max_attempts=2)
    w.start()
    w.now = 30
    assert w.t.expire() == ["j"]
    w.start(worker="w2")
    w.now = 60
    assert w.t.expire() == ["j"]
    assert (w.job().state, w.job().error) == (FAILED, "lease expired")
    assert w.finals == [("j", FAILED)]
    with pytest.raises(InvalidState):
        w.t.assign("j", "w3")


def test_cancel_is_final():
    w = World()
    a = w.start()
    w.t.cancel("j")
    w.t.handle(ev(a, 1, SUCCEEDED_EVENT, units=4, result=1))
    w.t.handle(ev(a, 2, LOG, units=1, line="tail"))
    job = w.job()
    assert (job.state, job.result, job.units, job.log) == (
        CANCELLED, None, 5, ("tail",))
    assert w.finals == [("j", CANCELLED)]


@pytest.mark.parametrize("how", ["event", "cancel", "expire"])
def test_callback_sees_final_state_and_runs_once(how):
    seen = []

    def on_final(job_id, state):
        assert len(seen) == 0, "called twice"
        job = w.t.job(job_id)
        seen.append((state, job.state, job.worker_id, job.deadline, job.units))
        w.t.handle(done)
        w.t.submit("follow-up")
        w.t.assign("follow-up", "w9")

    w = World(on_final=on_final, max_attempts=1)
    a = w.start()
    done = ev(a, 1, SUCCEEDED_EVENT, units=2)
    if how == "event":
        w.t.handle(done)
        expected = (SUCCEEDED, SUCCEEDED, None, None, 2)
    elif how == "cancel":
        w.t.cancel("j")
        expected = (CANCELLED, CANCELLED, None, None, 0)
    else:
        w.now = 30
        w.t.expire()
        expected = (FAILED, FAILED, None, None, 0)
    assert seen == [expected]
    other = w.restored(max_attempts=1)
    assert other.job("j") == w.job()
    assert other.job("follow-up") == w.job("follow-up")


def messy():
    w = World()
    a = w.start()
    w.t.handle(ev(a, 2, LOG, units=1, line="a2"))
    w.now = 31
    w.t.expire()
    b = w.start(worker="w2")
    w.now = 40
    w.t.handle(ev(b, 2, PROGRESS, at=39, percent=70))
    w.t.handle(ev(a, 1, LOG, at=1, units=2, line="a1"))
    w.start("k")
    w.t.cancel("k")
    return w, a, b


def test_restart_gives_same_views_without_callbacks():
    w, _, _ = messy()
    w.now = 500
    calls = []
    other = w.restored(on_final=lambda *x: calls.append(x))
    assert other.job("j") == w.job("j")
    assert other.job("k") == w.job("k")
    assert reports.render(other) == reports.render(w.t)
    assert calls == []


def test_restored_tracker_treats_later_events_the_same():
    w, a, b = messy()
    other = w.restored()
    for event in (ev(b, 2, PROGRESS, at=39, percent=70),
                  ev(a, 2, LOG, units=1, line="a2"),
                  ev(b, 1, PROGRESS, at=38, percent=10),
                  ev(a, 3, SUCCEEDED_EVENT, units=5),
                  ev(b, 3, SUCCEEDED_EVENT, at=41, result="ok")):
        assert other.handle(event) == w.t.handle(event)
        assert other.job("j") == w.job("j")


def test_restart_twice():
    w, _, b = messy()
    first = w.restored()
    w.now = 100
    assert first.expire() == ["j"]
    first.assign("j", "w3")
    second = rebuild(first.journal, clock=w.clock)
    assert second.job("j") == first.job("j")
    assert second.job("j").attempt == 3


def test_restart_keeps_attempt_limit():
    w = World(max_attempts=1)
    w.start()
    w.now = 30
    w.t.expire()
    assert w.restored(max_attempts=1).job("j") == w.job()


def test_restart_keeps_callback_for_later():
    w = World()
    a = w.start()
    calls = []
    other = w.restored(on_final=lambda *x: calls.append(x))
    other.handle(ev(a, 1, SUCCEEDED_EVENT))
    assert calls == [("j", SUCCEEDED)]
