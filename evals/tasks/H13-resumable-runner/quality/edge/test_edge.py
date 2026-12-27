import pytest

from payouts import Batch, Item, Runner
from payouts.gateway import Gateway, GatewayUnavailable
from payouts.journal import Journal
from payouts.report import summary


def world(tmp_path):
    g = Gateway(lambda: 0)
    return g, Runner(g, tmp_path, lambda: 0, lambda s: None)


def test_journal_survives_torn_line(tmp_path):
    j = Journal(tmp_path / "j")
    j.append({"a": 1})
    with j.path.open("a") as fh:
        fh.write('{"a"')
    assert j.records() == [{"a": 1}]
    j.append({"a": 2})
    assert j.records() == [{"a": 1}, {"a": 2}]


def test_summary_stable_over_reruns(tmp_path):
    g, r = world(tmp_path)
    b = Batch("m", [Item("s", "A", 5, "e")])
    r.run(b)
    first = summary(tmp_path, "m")
    r.run(b)
    assert summary(tmp_path, "m") == first == {
        "payments": 1, "paid_cents": 5, "receipts": 1, "failed": [], "conflicts": []}


def test_lookup_outage_is_pending(tmp_path):
    g, r = world(tmp_path)

    def down(*a):
        raise GatewayUnavailable
    g.find_payments = down
    assert r.run(Batch("m", [Item("s", "A", 5, "e")])) == {"s": "pending"}
    assert g.payments == []


def test_reverting_a_correction_after_timeout(tmp_path):
    g, r = world(tmp_path)
    g.declined_accounts.add("A")
    assert r.run(Batch("m", [Item("s", "A", 5, "e")])) == {"s": "failed"}
    assert r.run(Batch("m", [Item("s", "A", 6, "e")])) == {"s": "failed"}
    assert g.payments == []
