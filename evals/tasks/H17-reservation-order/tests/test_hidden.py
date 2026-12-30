import io

import pytest

import stockroom
from stockroom import (ConflictError, InsufficientStock, InvalidTransition, Inventory,
                       ManualClock, NotFound, ReplayError, Store, audit, replay_file,
                       reports)

HEADER = "event_id,at,op,reservation_id,sku,qty,ttl\n"


def make(path=None, units=10, fault=None):
    inventory = Inventory(Store(path, fault), ManualClock())
    if units:
        inventory.receive("tea", units)
    return inventory


def counts(inventory, sku="tea"):
    stock = inventory.stock(sku)
    assert stock.available + stock.held + stock.sold == stock.received
    return stock.available, stock.held, stock.sold


def csv_file(tmp_path, name, *rows):
    path = tmp_path / name
    path.write_text(HEADER + "".join(row + "\n" for row in rows))
    return str(path)


def test_repeated_calls_change_nothing():
    inv = make()
    inv.hold("r", "tea", 3, 60)
    inv.clock.advance(5)
    assert inv.hold("r", "tea", 3, 60).status == "held"
    inv.confirm("r")
    inv.confirm("r")
    assert inv.hold("r", "tea", 3, 60).status == "confirmed"
    assert counts(inv) == (7, 0, 3)
    inv.hold("s", "tea", 2, 60)
    inv.cancel("s")
    inv.cancel("s")
    assert counts(inv) == (7, 0, 3)
    assert audit(inv) == []


def test_conflicting_reuse():
    inv = make()
    inv.hold("r", "tea", 3, 60)
    for args in [("tea", 2, 60), ("tea", 3, 61), ("jam", 3, 60)]:
        with pytest.raises(ConflictError):
            inv.hold("r", *args)
    assert counts(inv) == (7, 3, 0)


def test_receipt_id():
    inv = make(units=0)
    inv.receive("tea", 5, receipt_id="a")
    inv.receive("tea", 5, receipt_id="a")
    with pytest.raises(ConflictError):
        inv.receive("tea", 6, receipt_id="a")
    assert counts(inv) == (5, 0, 0)


def test_failed_hold_leaves_no_trace():
    inv = make(units=1)
    with pytest.raises(InsufficientStock):
        inv.hold("r", "tea", 2, 60)
    with pytest.raises(NotFound):
        inv.get("r")
    inv.receive("tea", 1)
    assert inv.hold("r", "tea", 2, 60).status == "held"


def test_cancel_before_hold():
    inv = make()
    assert inv.cancel("r").status == "cancelled"
    assert inv.hold("r", "tea", 3, 60).status == "cancelled"
    with pytest.raises(InvalidTransition):
        inv.confirm("r")
    assert counts(inv) == (10, 0, 0)
    assert audit(inv) == []


def test_due_exactly_at_expiry():
    inv = make()
    inv.hold("r", "tea", 3, 60)
    inv.clock.advance(60)
    assert inv.get("r").status == "expired"
    assert counts(inv) == (10, 0, 0)
    with pytest.raises(stockroom.HoldExpired):
        inv.confirm("r")
    assert issubclass(stockroom.HoldExpired, InvalidTransition)
    assert inv.get("r", now=0).status == "expired"
    assert audit(inv) == []


def test_overdue_hold_frees_stock_for_others():
    inv = make(units=3)
    inv.hold("old", "tea", 3, 10)
    inv.clock.advance(10)
    assert inv.hold("new", "tea", 3, 10).status == "held"
    assert counts(inv) == (0, 3, 0)
    assert inv.get("old").status == "expired"
    assert audit(inv) == []


def test_cancel_and_repeat_hold_of_expired():
    inv = make()
    inv.hold("r", "tea", 3, 10)
    inv.clock.advance(11)
    assert inv.hold("r", "tea", 3, 10).status == "expired"
    assert inv.cancel("r").status == "expired"
    assert counts(inv) == (10, 0, 0)
    assert audit(inv) == []


def test_expire_returns_ids_and_sticks():
    inv = make()
    inv.hold("b", "tea", 1, 10)
    inv.hold("a", "tea", 1, 10)
    inv.hold("c", "tea", 1, 100)
    assert inv.expire(now=10) == ["a", "b"]
    assert inv.expire(now=10) == []
    with pytest.raises(stockroom.HoldExpired):
        inv.confirm("a", now=1)
    assert counts(inv) == (9, 1, 0)
    assert audit(inv) == []


def test_reports_see_overdue_holds():
    inv = make(units=5)
    inv.hold("r", "tea", 5, 10)
    assert reports.low_stock(inv, 1) == ["tea"]
    inv.clock.advance(10)
    assert reports.low_stock(inv, 1) == []
    assert reports.stock_table(inv).splitlines()[1].split() == ["tea", "5", "0", "0"]


def test_partial_and_full_refund():
    inv = make()
    inv.hold("r", "tea", 4, 60)
    inv.confirm("r")
    assert inv.refund("r", 1, "f1").refunded == 1
    assert inv.get("r").status == "confirmed"
    inv.clock.advance(1000)
    assert inv.refund("r", 3, "f2").status == "refunded"
    assert counts(inv) == (10, 0, 0)
    assert inv.confirm("r").status == "refunded"
    with pytest.raises(InvalidTransition):
        inv.cancel("r")
    assert audit(inv) == []


def test_refund_retry_after_fully_refunded():
    inv = make()
    inv.hold("r", "tea", 2, 60)
    inv.confirm("r")
    inv.refund("r", 2, "f")
    inv.refund("r", 2, "f")
    assert counts(inv) == (10, 0, 0)
    with pytest.raises(ConflictError):
        inv.refund("r", 1, "f")


def test_refund_errors_change_nothing():
    inv = make()
    with pytest.raises(NotFound):
        inv.refund("r", 1, "f")
    inv.hold("r", "tea", 2, 60)
    with pytest.raises(InvalidTransition):
        inv.refund("r", 1, "f")
    inv.confirm("r")
    with pytest.raises(InvalidTransition):
        inv.refund("r", 3, "g")
    inv.refund("r", 1, "f")
    inv.refund("r", 1, "g")
    assert counts(inv) == (10, 0, 0)


def test_sales_are_net_of_refunds():
    inv = make()
    inv.hold("r", "tea", 4, 60)
    inv.confirm("r")
    inv.confirm("r")
    inv.refund("r", 3, "f")
    assert reports.sales(inv) == {"tea": 1}


class Crash(BaseException):
    pass


def snapshot(path):
    inv = Inventory(Store(path), ManualClock(20))
    assert audit(inv) == []
    found = {}
    for rid in ["held", "due", "paid", "new", "x"]:
        try:
            r = inv.get(rid)
            found[rid] = (r.status, r.qty, r.refunded)
        except NotFound:
            found[rid] = None
    return counts(inv), found


def setup(path):
    inv = make(path, units=8)
    inv.hold("held", "tea", 2, 100)
    inv.hold("due", "tea", 3, 10)
    inv.hold("paid", "tea", 3, 100)
    inv.confirm("paid")


OPERATIONS = {
    "receive": lambda i: i.receive("tea", 2, receipt_id="rc", now=20),
    "hold": lambda i: i.hold("new", "tea", 3, 50, now=20),
    "confirm": lambda i: i.confirm("held", now=20),
    "cancel": lambda i: i.cancel("held", now=20),
    "cancel_unknown": lambda i: i.cancel("x", now=20),
    "expire": lambda i: i.expire(now=20),
    "refund": lambda i: i.refund("paid", 2, "f", now=20),
}


@pytest.mark.parametrize("name", sorted(OPERATIONS))
def test_crash_at_any_write_then_retry(tmp_path, name):
    operation = OPERATIONS[name]
    setup(tmp_path / "ref.json")
    operation(Inventory(Store(tmp_path / "ref.json"), ManualClock(20)))
    expected = snapshot(tmp_path / "ref.json")
    for point in range(1, 40):
        path = tmp_path / f"{point}.json"
        setup(path)
        calls = []

        def fault(where):
            calls.append(where)
            if len(calls) == point:
                raise Crash

        try:
            operation(Inventory(Store(path, fault), ManualClock(20)))
        except Crash:
            snapshot(path)
            operation(Inventory(Store(path), ManualClock(20)))
            assert snapshot(path) == expected, point
        else:
            break


def test_replay_sorts_numerically(tmp_path):
    path = csv_file(tmp_path, "a.csv",
                    "e3,100,confirm,r,,,", "e2,9,hold,r,tea,2,200", "e1,2,receive,,tea,5,")
    inv = make(units=0)
    result = replay_file(inv, path)
    assert (result.applied, result.rejected) == (3, [])
    assert counts(inv) == (3, 0, 2)


def test_replay_uses_row_time_for_expiry(tmp_path):
    path = csv_file(tmp_path, "a.csv",
                    "e1,0,hold,r,tea,2,10", "e2,5,confirm,r,,,",
                    "e3,0,hold,s,tea,2,10", "e4,10,confirm,s,,,")
    inv = make()
    inv.clock.advance(10_000)
    result = replay_file(inv, path)
    assert [(x.line, x.event_id) for x in result.rejected] == [(5, "e4")]
    assert counts(inv) == (8, 0, 2)
    assert audit(inv) == []


def test_replay_again_does_nothing_even_for_rejected_rows(tmp_path):
    path = csv_file(tmp_path, "a.csv",
                    "e1,1,receive,,tea,2,", "e2,2,hold,big,tea,5,900",
                    "e3,3,receive,,tea,4,", "e4,4,confirm,late,,,")
    inv = make(units=0)
    first = replay_file(inv, path)
    assert [x.event_id for x in first.rejected] == ["e2", "e4"]
    inv.hold("late", "tea", 1, 900, now=1)
    second = replay_file(inv, path)
    assert (second.applied, second.duplicates, second.rejected) == (0, 4, [])
    assert counts(inv) == (5, 1, 0)


def test_event_id_counts_across_files(tmp_path):
    a = csv_file(tmp_path, "a.csv", "e1,1,receive,,tea,2,", "e1,2,receive,,tea,2,")
    b = csv_file(tmp_path, "b.csv", "e1,9,receive,,tea,7,")
    inv = make(units=0)
    assert replay_file(inv, a).duplicates == 1
    assert replay_file(inv, b).duplicates == 1
    assert counts(inv) == (2, 0, 0)


def test_replay_refund_and_expire(tmp_path):
    path = csv_file(tmp_path, "a.csv",
                    "e1,0,hold,r,tea,4,10", "e2,1,confirm,r,,,", "e3,2,refund,r,,1,",
                    "e4,3,refund,r,,1,", "e5,4,hold,s,tea,2,5", "e6,50,expire,,,,")
    inv = make()
    assert replay_file(inv, path).rejected == []
    assert counts(inv) == (8, 0, 2)
    assert inv.get("s", now=0).status == "expired"


def test_replay_bad_rows(tmp_path):
    path = csv_file(tmp_path, "a.csv",
                    "e1,1,hold,r,tea,two,60", ",2,hold,r,tea,1,60", "e3,x,hold,r,tea,1,60",
                    "e4,3,explode,r,,,", "e5,4,hold,r,tea,1,", "e6,5,hold,,tea,1,60",
                    "e7,6,hold,ok,tea,1,60")
    inv = make()
    result = replay_file(inv, path)
    assert sorted(x.line for x in result.rejected) == [2, 3, 4, 5, 6, 7]
    assert result.applied == 1
    assert counts(inv) == (9, 1, 0)


def test_replay_missing_column(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("event_id,at,op,reservation_id,sku,qty\ne1,1,receive,,tea,2\n")
    inv = make(units=0)
    with pytest.raises(ReplayError):
        replay_file(inv, str(path))
    assert counts(inv) == (0, 0, 0)


def test_killed_replay_then_rerun(tmp_path):
    path = csv_file(tmp_path, "a.csv",
                    "e1,1,receive,,tea,6,", "e2,2,hold,paid,tea,3,100", "e3,3,confirm,paid,,,",
                    "e4,4,hold,x,tea,9,100", "e5,5,refund,paid,,1,", "e6,6,receive,,tea,6,",
                    "e7,7,hold,due,tea,2,3", "e8,8,cancel,new,,,", "e9,15,confirm,due,,,",
                    "f1,16,hold,held,tea,4,100")
    replay_file(Inventory(Store(tmp_path / "ref.json"), ManualClock(20)), path)
    expected = snapshot(tmp_path / "ref.json")
    for point in range(1, 200):
        target = tmp_path / f"{point}.json"
        calls = []

        def fault(where):
            calls.append(where)
            if len(calls) == point:
                raise Crash

        try:
            replay_file(Inventory(Store(target, fault), ManualClock(20)), path)
        except Crash:
            replay_file(Inventory(Store(target), ManualClock(20)), path)
            assert snapshot(target) == expected, point
        else:
            break
