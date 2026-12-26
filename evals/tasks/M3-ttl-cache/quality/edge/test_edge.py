import pytest

from geo.backend import BackendError, DictBackend
from geo.lookup import Resolver

REC = {"city": "Oslo", "country": "NO"}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_expired_entry_is_not_served_when_refetch_fails():
    backend, clock = DictBackend({"a.com": REC}), Clock()
    resolver = Resolver(backend, ttl=10, clock=clock)
    resolver.resolve("a.com")
    clock.now += 10
    backend.fail_next = True
    with pytest.raises(BackendError):
        resolver.resolve("a.com")
    del backend.data["a.com"]
    assert resolver.resolve("a.com") is None
    assert len(resolver) == 0


def test_len_with_no_expiry():
    clock = Clock()
    resolver = Resolver(DictBackend({"a.com": REC}), ttl=None, clock=clock)
    resolver.resolve("a.com")
    clock.now += 1e9
    assert len(resolver) == 1


def test_len_drops_entry_exactly_ttl_old():
    clock = Clock()
    resolver = Resolver(DictBackend({"a.com": REC}), ttl=10, clock=clock)
    resolver.resolve("a.com")
    clock.now += 10
    assert len(resolver) == 0


def test_empty_record_is_a_successful_lookup_and_cached():
    backend = DictBackend({"a.com": {}})
    resolver = Resolver(backend)
    assert resolver.resolve("a.com") == {}
    assert resolver.resolve("a.com") == {}
    assert backend.calls == ["a.com"]


def test_default_ttl_and_max_size():
    keys = [f"h{i}.com" for i in range(129)]
    backend, clock = DictBackend({k: REC for k in keys}), Clock()
    resolver = Resolver(backend, clock=clock)
    for key in keys:
        resolver.resolve(key)
    assert len(resolver) == 128
    clock.now += 59
    assert len(resolver) == 128
    clock.now += 1
    assert len(resolver) == 0
