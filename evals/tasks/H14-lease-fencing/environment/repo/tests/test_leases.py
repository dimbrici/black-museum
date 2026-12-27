import pytest

from leases import Disk, LeaseHeld, LeaseManager, ManualClock, StaleLease, Storage


def make():
    disk, clock = Disk(), ManualClock()
    manager = LeaseManager(disk, clock, ttl=10)
    return manager, Storage(disk, manager), clock


def test_one_holder_at_a_time():
    manager, _, _ = make()
    lease = manager.acquire("db", "a")
    with pytest.raises(LeaseHeld):
        manager.acquire("db", "b")
    assert manager.release(lease)
    assert manager.acquire("db", "b").holder == "b"


def test_newer_writer_fences_the_older():
    manager, storage, clock = make()
    old = manager.acquire("db", "a")
    clock.advance(11)
    new = manager.acquire("db", "b")
    storage.put(new, "x", "new")
    with pytest.raises(StaleLease):
        storage.put(old, "x", "old")
    assert storage.read("db", "x") == "new"
