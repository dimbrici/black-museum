import pytest

from leases import (Disk, Lease, LeaseHeld, LeaseManager, ManualClock,
                    SimulatedCrash, StaleLease, Storage)
from leases.exporter import CsvExporter
from leases.janitor import Janitor
from leases.publisher import ReportPublisher
from leases.status import busy, describe

TTL = 10


class World:
    def __init__(self):
        self.disk = Disk()
        self.clock = ManualClock(100)

    def node(self):
        manager = LeaseManager(self.disk, self.clock, ttl=TTL)
        return manager, Storage(self.disk, manager)

    def during_next_commit(self, action):
        """Run `action` while the next commit is on its way to the disk."""
        def delay():
            self.disk.delay = lambda: None
            action()
        self.disk.delay = delay

    def data(self):
        return {k: self.disk.read(k) for k in self.disk.keys(("data",))}


@pytest.fixture
def world():
    return World()


def taken_over(world, resource="db"):
    """An old holder that was paused, and the new holder that replaced it."""
    manager, storage = world.node()
    old = manager.acquire(resource, "old")
    storage.put(old, "x", "before")
    world.clock.advance(TTL + 1)
    new = manager.acquire(resource, "new")
    return manager, storage, old, new


MUTATIONS = {
    "put": lambda s, lease: s.put(lease, "x", "stale"),
    "append": lambda s, lease: s.append(lease, "x", "stale"),
    "delete": lambda s, lease: s.delete(lease, "x"),
    "rename": lambda s, lease: s.rename(lease, "x", "y"),
    "writer": lambda s, lease: s.open_writer(lease, "x").close(),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_superseded_holder_is_refused_before_the_new_one_writes(world, name):
    _, storage, old, _ = taken_over(world)
    before = world.data()
    with pytest.raises(StaleLease):
        MUTATIONS[name](storage, old)
    assert world.data() == before


@pytest.mark.parametrize("name", ["put", "delete", "rename"])
def test_pause_between_check_and_write(world, name):
    manager, storage = world.node()
    old = manager.acquire("db", "old")
    storage.put(old, "x", "before")

    def takeover():
        world.clock.advance(TTL + 1)
        manager.acquire("db", "new")

    world.during_next_commit(takeover)
    with pytest.raises(StaleLease):
        MUTATIONS[name](storage, old)
    assert world.data() == {("data", "db", "x"): "before"}


def test_write_that_lands_after_expiry_is_refused(world):
    manager, storage = world.node()
    lease = manager.acquire("db", "a")
    world.during_next_commit(lambda: world.clock.advance(TTL))
    with pytest.raises(StaleLease):
        storage.put(lease, "x", "late")
    assert storage.read("db", "x") is None


def test_writer_opened_in_time_but_closed_late(world):
    manager, storage = world.node()
    lease = manager.acquire("db", "a")
    writer = storage.open_writer(lease, "x")
    writer.write("late")
    world.clock.advance(TTL)
    with pytest.raises(StaleLease):
        writer.close()
    assert storage.read("db", "x") is None


def test_same_holder_name_does_not_revive_an_old_lease(world):
    manager, storage = world.node()
    old = manager.acquire("db", "a")
    world.clock.advance(TTL)
    new = manager.acquire("db", "a")
    assert new.token > old.token
    with pytest.raises(StaleLease):
        storage.put(old, "x", "stale")
    with pytest.raises(StaleLease):
        manager.renew(old)
    assert manager.release(old) is False
    assert manager.current("db") == new


def test_an_expired_lease_cannot_be_renewed_or_used(world):
    manager, storage = world.node()
    lease = manager.acquire("db", "a")
    world.clock.advance(TTL)
    with pytest.raises(StaleLease):
        manager.renew(lease)
    with pytest.raises(StaleLease):
        storage.put(lease, "x", "stale")
    assert manager.current("db") is None
    assert describe(manager, "db") == "db: free"
    assert busy(manager) == []


def test_older_lease_object_still_works_after_renewal(world):
    manager, storage = world.node()
    first = manager.acquire("db", "a")
    world.clock.advance(TTL - 1)
    manager.renew(first)
    world.clock.advance(TTL - 1)
    storage.put(first, "x", "ok")
    manager.renew(first)
    assert storage.read("db", "x") == "ok"
    assert manager.release(first) is True


def test_a_forged_expiry_does_not_help(world):
    manager, storage = world.node()
    lease = manager.acquire("db", "a")
    world.clock.advance(TTL)
    forged = Lease("db", "a", lease.token, world.clock.now() + 100)
    with pytest.raises(StaleLease):
        storage.put(forged, "x", "stale")


def test_tokens_keep_rising_after_release(world):
    manager, _ = world.node()
    tokens = []
    for holder in ("a", "b", "a"):
        lease = manager.acquire("db", holder)
        tokens.append(lease.token)
        manager.release(lease)
    assert tokens == sorted(set(tokens))


def test_managers_sharing_a_disk_do_not_repeat_tokens(world):
    one, _ = world.node()
    two, _ = world.node()
    tokens = []
    for manager in (one, two, one, two):
        lease = manager.acquire("db", "h")
        tokens.append(lease.token)
        manager.release(lease)
    assert tokens == sorted(set(tokens))


@pytest.mark.parametrize("commits", [0, 1, 2, 3])
def test_crash_during_acquire_never_repeats_a_token(world, commits):
    manager, storage = world.node()
    first = manager.acquire("db", "a")
    manager.release(first)
    world.disk.crash_after(commits)
    granted = [first.token]
    try:
        granted.append(manager.acquire("db", "b").token)
    except SimulatedCrash:
        pass
    world.disk.restart()
    manager, storage = world.node()
    seen = manager.current("db")
    if seen:
        granted.append(seen.token)
    world.clock.advance(TTL)
    later = manager.acquire("db", "c")
    assert later.token > max(granted)
    storage.put(later, "x", "ok")


def test_two_managers_acquiring_at_once(world):
    one, _ = world.node()
    two, _ = world.node()
    won = []
    world.during_next_commit(lambda: won.append(two.acquire("db", "b")))
    with pytest.raises(LeaseHeld):
        one.acquire("db", "a")
    assert one.current("db") == won[0]


def test_acquire_and_release_while_another_acquire_is_in_flight(world):
    one, _ = world.node()
    two, _ = world.node()
    other = []

    def use_and_release():
        lease = two.acquire("db", "b")
        other.append(lease.token)
        two.release(lease)

    world.during_next_commit(use_and_release)
    mine = one.acquire("db", "a")
    assert mine.token > other[0]
    assert two.current("db") == mine


@pytest.mark.parametrize("operation", ["renew", "release"])
def test_delayed_renew_or_release_does_not_touch_the_successor(world, operation):
    manager, _ = world.node()
    other, _ = world.node()
    old = manager.acquire("db", "old")
    new = []

    def takeover():
        world.clock.advance(TTL + 1)
        new.append(other.acquire("db", "new"))

    world.during_next_commit(takeover)
    if operation == "renew":
        with pytest.raises(StaleLease):
            manager.renew(old)
    else:
        assert manager.release(old) is False
    assert manager.current("db") == new[0]


@pytest.mark.parametrize("commits", [0, 1])
def test_crash_during_rename_leaves_one_name(world, commits):
    manager, storage = world.node()
    lease = manager.acquire("db", "a")
    storage.put(lease, "x", "v")
    world.disk.crash_after(commits)
    try:
        storage.rename(lease, "x", "y")
    except SimulatedCrash:
        pass
    world.disk.restart()
    assert len(storage.names("db")) == 1


def test_publisher_superseded_during_a_slow_section(world):
    manager, storage = world.node()
    other, other_storage = world.node()

    def slow():
        world.clock.advance(TTL + 1)
        lease = other.acquire("db", "new")
        other_storage.put(lease, "draft", "new draft")
        return "old text"

    result = ReportPublisher("old", manager, storage).publish("db", [slow])
    assert result.status == "superseded"
    assert storage.read("db", "draft") == "new draft"
    assert storage.read("db", "report") is None


def test_publisher_with_long_but_renewed_work(world):
    manager, storage = world.node()

    def section():
        world.clock.advance(TTL * 0.8)
        return "s;"

    result = ReportPublisher("p", manager, storage).publish("db", [section] * 4)
    assert result.status == "published"
    assert storage.read("db", "report") == "s;" * 4


def test_exporter_that_stalls_in_its_rows(world):
    manager, storage = world.node()
    other, other_storage = world.node()

    def rows():
        yield ["1"]
        world.clock.advance(TTL + 1)
        lease = other.acquire("db", "new")
        other_storage.put(lease, "out.csv", "new data")

    status = CsvExporter("old", manager, storage).export("db", "out.csv", ["n"], rows())
    assert status == "superseded"
    assert storage.read("db", "out.csv") == "new data"


def test_janitor_that_was_paused_deletes_nothing_of_the_successor(world):
    manager, storage = world.node()
    other, other_storage = world.node()
    lease = manager.acquire("db", "setup")
    storage.put(lease, "tmp-1", "junk")
    manager.release(lease)
    new = []

    def takeover():
        world.clock.advance(TTL + 1)
        new.append(other.acquire("db", "new"))
        other_storage.put(new[0], "tmp-1", "in use")

    janitor = Janitor(manager, storage)
    real_names = storage.names

    def names_then_pause(resource):
        found = real_names(resource)
        takeover()
        return found

    storage.names = names_then_pause
    assert janitor.sweep("db") == []
    assert other_storage.read("db", "tmp-1") == "in use"
    assert other.current("db") == new[0]
