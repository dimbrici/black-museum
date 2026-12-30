"""Documented behaviour the fix must keep, beyond the hidden tests."""
import pytest

from leases import (Disk, LeaseHeld, LeaseManager, ManualClock, StaleLease,
                    Storage)
from leases.status import report


def make():
    disk, clock = Disk(), ManualClock()
    manager = LeaseManager(disk, clock, ttl=10)
    return manager, Storage(disk, manager), clock


def test_asking_again_returns_the_same_lease():
    manager, _, clock = make()
    first = manager.acquire("db", "a")
    clock.advance(3)
    assert manager.acquire("db", "a") == first


def test_renew_moves_the_expiry():
    manager, _, clock = make()
    lease = manager.acquire("db", "a")
    clock.advance(4)
    renewed = manager.renew(lease)
    assert (renewed.token, renewed.expires_at) == (lease.token, 14)
    clock.advance(9)
    with pytest.raises(LeaseHeld):
        manager.acquire("db", "b")


def test_writer_discards_on_error_and_closes_once():
    manager, storage, _ = make()
    lease = manager.acquire("db", "a")
    with pytest.raises(RuntimeError):
        with storage.open_writer(lease, "x") as out:
            out.write("half")
            raise RuntimeError
    assert storage.read("db", "x") is None
    writer = storage.open_writer(lease, "x")
    writer.write("a")
    writer.close()
    writer.close()
    assert storage.read("db", "x") == "a"
    with pytest.raises(ValueError):
        writer.write("b")


def test_missing_names():
    manager, storage, clock = make()
    lease = manager.acquire("db", "a")
    assert storage.delete(lease, "nope") is False
    with pytest.raises(KeyError):
        storage.rename(lease, "nope", "y")
    clock.advance(10)
    with pytest.raises(StaleLease):
        storage.delete(lease, "nope")
    with pytest.raises(StaleLease):
        storage.rename(lease, "nope", "y")


def test_resources_are_independent():
    manager, storage, _ = make()
    a = manager.acquire("a", "h")
    b = manager.acquire("b", "h")
    storage.put(a, "x", "1")
    storage.append(b, "x", "2")
    storage.append(b, "x", "3")
    manager.release(a)
    assert (storage.read("a", "x"), storage.read("b", "x")) == ("1", "23")
    assert report(manager, storage) == "a: free, 1 values\nb: h (token 1, 10s left), 1 values"


@pytest.mark.parametrize("name", ["", "a/b"])
def test_bad_resource_names(name):
    with pytest.raises(ValueError):
        make()[0].acquire(name, "h")
