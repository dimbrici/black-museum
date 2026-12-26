"""Edge cases instruction.md states and the hidden tests do not cover."""
import io

import pytest

from shipdesk import cli
from shipdesk.client import ApiClient
from shipdesk.queue import JobQueue
from shipdesk.ratelimit import RateLimited, RateLimiter
from shipdesk.transport import FakeTransport
from shipdesk.worker import Worker


def frozen():
    return 100.0


def client():
    return ApiClient(FakeTransport([{"id": 1001, "status": "open", "customer": "ann"}]))


def test_message_mentions_the_retry_time():
    limiter = RateLimiter(1, 0.4, frozen)
    limiter.acquire("a")
    with pytest.raises(RateLimited) as caught:
        limiter.acquire("a")
    assert "2.5" in str(caught.value)


@pytest.mark.parametrize("key", [("api", 1), None, 7, frozenset()])
def test_any_hashable_is_a_key(key):
    limiter = RateLimiter(1, 1.0, frozen)
    assert limiter.acquire(key) is None
    assert limiter.tokens(key) == 0


def test_tokens_is_a_float():
    assert type(RateLimiter(3, 1, frozen).tokens("a")) is float


def test_fractional_cost():
    limiter = RateLimiter(1, 1.0, frozen)
    limiter.acquire("a", cost=0.25)
    assert limiter.tokens("a") == pytest.approx(0.75)


def test_cli_spends_from_the_command_key():
    limiter = RateLimiter(3, 1.0, frozen)
    assert cli.main(["ship", "1001"], client=client(), out=io.StringIO(), err=io.StringIO(), limiter=limiter) == 0
    assert limiter.tokens("cli:ship") == pytest.approx(2)


def test_worker_spends_from_the_job_kind_key():
    limiter = RateLimiter(3, 1.0, frozen)
    worker = Worker(client(), JobQueue([{"kind": "ship", "order_id": 1001}]), limiter=limiter)
    assert worker.run_once() == "done"
    assert limiter.tokens("worker:ship") == pytest.approx(2)
