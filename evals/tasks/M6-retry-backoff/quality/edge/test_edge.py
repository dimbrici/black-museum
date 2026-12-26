import dataclasses

import pytest

from httpwrap.client import Client
from httpwrap.errors import HTTPStatusError
from httpwrap.retry import RetryPolicy
from httpwrap.transport import ConnectionFailed, FakeTransport, Response


def make(script, **policy):
    sleeps = []
    transport = FakeTransport(script)
    client = Client(transport, retry=RetryPolicy(**policy), sleep=sleeps.append)
    return client, transport, sleeps


def test_retry_number_counts_every_kind_of_retry():
    client, _, sleeps = make(
        [Response(503, {"Retry-After": "7"}), ConnectionFailed("x"), Response(500), Response(200)],
        max_attempts=4, base=1, factor=10)
    assert client.get("/").status == 200
    assert sleeps == [7, 10, 100]


@pytest.mark.parametrize("script,expected", [
    ([Response(500), ConnectionFailed("x")], ConnectionFailed),
    ([ConnectionFailed("x"), Response(502)], HTTPStatusError),
])
def test_last_outcome_surfaces_after_mixed_failures(script, expected):
    client, _, _ = make(script, max_attempts=2)
    with pytest.raises(expected):
        client.get("/")


def test_zero_max_delay_caps_to_zero():
    client, _, sleeps = make([Response(500), Response(200)], base=2, max_delay=0)
    client.get("/")
    assert sleeps == [0]


def test_boundary_policy_values_are_accepted():
    client, _, sleeps = make([Response(500), Response(500), Response(200)], base=0, factor=1, max_delay=0)
    client.get("/")
    assert sleeps == [0, 0]


def test_only_500_to_599_and_connection_errors_are_retried():
    client, transport, sleeps = make([Response(302), Response(200)])
    assert client.get("/").status == 302
    assert len(transport.requests) == 1 and sleeps == []
    client, transport, _ = make([Response(599), Response(200)])
    assert client.get("/").status == 200
    client, transport, sleeps = make([Response(600), Response(200)])
    with pytest.raises(HTTPStatusError):
        client.get("/")
    assert len(transport.requests) == 1 and sleeps == []


def test_default_policy_and_it_is_immutable():
    client, transport, sleeps = make([Response(500)])
    with pytest.raises(HTTPStatusError):
        client.get("/")
    assert len(transport.requests) == 3 and sleeps == [0.5, 1.0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        RetryPolicy().max_attempts = 10
