import pytest

from payouts import Batch, Item, Runner
from payouts.gateway import Gateway, GatewayTimeout, GatewayUnavailable
from payouts.journal import Journal
from payouts.report import summary

WEEKS = 30 * 24 * 3600
CALLS = ("pay", "send_receipt", "find_payments", "find_receipts")


class Crash(BaseException):
    pass


class World:
    def __init__(self, tmp_path, **gateway_kw):
        self.now = 1000
        self.slept = []
        self.gateway = Gateway(lambda: self.now, **gateway_kw)
        self.dir = tmp_path

    def run(self, batch, **kw):
        return Runner(self.gateway, self.dir, lambda: self.now, self.slept.append, **kw).run(batch)

    def fail(self, name, error, times=1, after=False):
        """Make the next `times` calls of a gateway method raise, before or after acting."""
        real = getattr(self.gateway, name)
        calls = []

        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) <= times:
                if after:
                    real(*args, **kwargs)
                raise error("injected")
            return real(*args, **kwargs)

        setattr(self.gateway, name, flaky)
        return calls

    def check(self, batch, amounts=None):
        """Every item paid once and told once, and the report agrees."""
        want = amounts or {i.id: (i.account, i.amount_cents) for i in batch.items}
        refs = {p.reference for p in self.gateway.payments}
        assert len(self.gateway.payments) == len(want) == len(refs)
        assert sorted((p.account, p.amount_cents) for p in self.gateway.payments) == sorted(want.values())
        assert len(self.gateway.receipts) == len(want)
        assert len({r.reference for r in self.gateway.receipts}) == len(want)
        got = summary(self.dir, batch.batch_id)
        assert (got["payments"], got["receipts"]) == (len(want), len(want))
        assert got["paid_cents"] == sum(a for _, a in want.values())
        assert got["failed"] == [] and got["conflicts"] == []


def item(i, amount=None, account=None, email=None):
    n = int(i[1:])
    return Item(i, account or f"DE{n}", amount or 100 * n, email or f"{i}@example.com")


def batch(*ids, name="march"):
    return Batch(name, [item(i) for i in ids])


ALL_DONE = {"s1": "done", "s2": "done"}


def crash_run(world, monkeypatch, b, at, after):
    """Run, dying at the `at`-th gateway call or journal append. True if it died."""
    count = [0]

    def guard(real):
        def inner(*args, **kwargs):
            count[0] += 1
            mine = count[0] == at
            if mine and not after:
                raise Crash
            result = real(*args, **kwargs)
            if mine:
                raise Crash
            return result
        return inner

    with monkeypatch.context() as m:
        for name in CALLS:
            m.setattr(world.gateway, name, guard(getattr(world.gateway, name)))
        m.setattr(Journal, "append", guard(Journal.append))
        try:
            world.run(b)
        except Crash:
            return True
    return False


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("wait", [5, WEEKS], ids=["soon", "weeks"])
def test_crash_anywhere_then_rerun(tmp_path, monkeypatch, wait, after):
    b = batch("s1", "s2")
    for at in range(1, 40):
        world = World(tmp_path / str(at))
        died = crash_run(world, monkeypatch, b, at, after)
        world.now += wait
        assert world.run(b) == ALL_DONE, at
        world.check(b)
        if not died:
            break
    assert not died


def crash_in_append(world, monkeypatch, b, at, keep):
    """Run, dying in the middle of the `at`-th journal write. True if it died."""
    count = [0]
    real = Journal.append

    def torn(journal, record):
        count[0] += 1
        if count[0] != at:
            return real(journal, record)
        start = journal.path.stat().st_size if journal.path.exists() else 0
        real(journal, record)
        data = journal.path.read_bytes()
        line = data[start:].strip(b"\n")
        line = line[: len(line) // 2] if keep == "half" else line
        journal.path.write_bytes(data[:start] + line)
        raise Crash

    with monkeypatch.context() as m:
        m.setattr(Journal, "append", torn)
        try:
            world.run(b)
        except Crash:
            return True
    return False


@pytest.mark.parametrize("keep", ["half", "no-newline"])
def test_torn_journal_write_anywhere(tmp_path, monkeypatch, keep):
    b = batch("s1", "s2")
    for at in range(1, 30):
        world = World(tmp_path / str(at))
        died = crash_in_append(world, monkeypatch, b, at, keep)
        for _ in range(2):
            world.now += WEEKS
            assert world.run(b) == ALL_DONE, at
            world.check(b)
        if not died:
            break
    assert not died


def test_reordered_and_extended(tmp_path):
    world = World(tmp_path)
    world.run(batch("s1", "s2"))
    world.now += WEEKS
    b = batch("s3", "s2", "s1")
    assert world.run(b) == {"s3": "done", "s2": "done", "s1": "done"}
    world.check(b)


def test_batches_may_reuse_item_ids(tmp_path):
    world = World(tmp_path)
    world.run(batch("s1"))
    assert world.run(batch("s1", name="april")) == {"s1": "done"}
    assert len(world.gateway.payments) == 2 and len(world.gateway.receipts) == 2
    assert summary(tmp_path, "april")["payments"] == 1


def test_duplicate_id_sends_nothing(tmp_path):
    world = World(tmp_path)
    with pytest.raises(ValueError):
        world.run(Batch("march", [item("s1"), item("s2"), item("s2", amount=7)]))
    assert world.gateway.payments == [] and world.gateway.receipts == []


@pytest.mark.parametrize("name", ["pay", "send_receipt"])
def test_timeout_after_acting_is_retried(tmp_path, name):
    world = World(tmp_path)
    world.fail(name, GatewayTimeout, after=True)
    b = batch("s1", "s2")
    assert world.run(b) == ALL_DONE
    world.check(b)


@pytest.mark.parametrize("name", ["pay", "send_receipt"])
def test_every_answer_lost_then_rerun_weeks_later(tmp_path, name):
    world = World(tmp_path)
    calls = world.fail(name, GatewayTimeout, times=3, after=True)
    b = batch("s1", "s2")
    first = world.run(b)
    assert first["s2"] == "done" and first["s1"] in ("pending", "done")
    assert len(calls) <= 4
    world.now += WEEKS
    assert world.run(b) == ALL_DONE
    world.check(b)


@pytest.mark.parametrize("name", ["pay", "send_receipt"])
def test_attempts_run_out(tmp_path, name):
    world = World(tmp_path)
    calls = world.fail(name, GatewayUnavailable, times=2)
    b = batch("s1", "s2")
    assert world.run(b, max_attempts=2) == {"s1": "pending", "s2": "done"}
    assert len(calls) == 3
    assert world.run(b, max_attempts=2) == ALL_DONE
    world.check(b)


def test_correction_before_money_left(tmp_path):
    world = World(tmp_path)
    world.fail("pay", GatewayUnavailable, times=3)
    assert world.run(batch("s1"))["s1"] == "pending"
    fixed = Batch("march", [item("s1", amount=999, account="FR9")])
    assert world.run(fixed) == {"s1": "done"}
    world.check(fixed)


@pytest.mark.parametrize("change", [{"amount": 999}, {"account": "FR9"}])
def test_edit_after_payment_is_conflict(tmp_path, change):
    world = World(tmp_path)
    world.run(batch("s1"))
    world.now += WEEKS
    edited = Batch("march", [item("s1", **change)])
    assert world.run(edited) == {"s1": "conflict"}
    assert world.run(edited) == {"s1": "conflict"}
    assert len(world.gateway.payments) == 1 and len(world.gateway.receipts) == 1
    assert summary(tmp_path, "march")["conflicts"] == ["s1"]


def test_conflict_when_the_answer_was_lost(tmp_path):
    world = World(tmp_path)
    world.fail("pay", GatewayTimeout, times=3, after=True)
    world.run(batch("s1"))
    world.now += WEEKS
    assert world.run(Batch("march", [item("s1", amount=999)])) == {"s1": "conflict"}
    assert [p.amount_cents for p in world.gateway.payments] == [100]
    assert summary(tmp_path, "march")["paid_cents"] == 100


def test_email_corrected_after_payment(tmp_path):
    world = World(tmp_path)
    world.fail("send_receipt", GatewayUnavailable, times=3)
    assert world.run(batch("s1")) == {"s1": "pending"}
    assert world.run(Batch("march", [item("s1", email="new@example.com")])) == {"s1": "done"}
    assert [r.email for r in world.gateway.receipts] == ["new@example.com"]
    assert len(world.gateway.payments) == 1


def test_email_changed_after_receipt(tmp_path):
    world = World(tmp_path)
    world.run(batch("s1"))
    world.now += WEEKS
    assert world.run(Batch("march", [item("s1", email="new@example.com")])) == {"s1": "done"}
    assert len(world.gateway.receipts) == 1


def test_declined_stays_failed_until_changed(tmp_path):
    world = World(tmp_path)
    world.gateway.declined_accounts.add("DE1")
    b = batch("s1", "s2")
    assert world.run(b) == {"s1": "failed", "s2": "done"}
    assert summary(tmp_path, "march")["failed"] == ["s1"]
    world.gateway.declined_accounts.clear()
    assert world.run(b) == {"s1": "failed", "s2": "done"}
    assert len(world.gateway.payments) == 1
    fixed = Batch("march", [item("s1", account="FR1"), item("s2")])
    assert world.run(fixed) == ALL_DONE
    world.check(fixed)


def test_declined_again_after_change(tmp_path):
    world = World(tmp_path)
    world.gateway.declined_accounts.update({"DE1", "FR1"})
    world.run(batch("s1"))
    again = Batch("march", [item("s1", account="FR1")])
    assert world.run(again) == {"s1": "failed"}
    world.gateway.declined_accounts.clear()
    assert world.run(again) == {"s1": "failed"}
    assert world.run(Batch("march", [item("s1", account="GB1")])) == {"s1": "done"}
    assert len(world.gateway.payments) == 1


def test_lookup_outage_is_pending(tmp_path):
    world = World(tmp_path)

    def down(*args):
        raise GatewayUnavailable

    world.gateway.find_payments = down
    assert world.run(batch("s1")) == {"s1": "pending"}
    assert world.gateway.payments == []


def test_receipt_sent_before_a_crash_is_reported_despite_a_conflict(tmp_path):
    world = World(tmp_path)
    real = world.gateway.send_receipt

    def send_then_die(*args, **kwargs):
        real(*args, **kwargs)
        world.gateway.send_receipt = real
        raise Crash

    world.gateway.send_receipt = send_then_die
    with pytest.raises(Crash):
        world.run(batch("s1"))
    assert world.run(Batch("march", [item("s1", account="DE9")])) == {"s1": "conflict"}
    assert len(world.gateway.receipts) == 1
    assert summary(tmp_path, "march")["receipts"] == 1
