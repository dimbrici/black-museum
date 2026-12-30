import io

import pytest

from stockroom import (ConflictError, InvalidTransition, Inventory, ManualClock, Store,
                       audit, replay_file)
from stockroom.cli import main


def make():
    inventory = Inventory(Store(), ManualClock())
    inventory.receive("tea", 5)
    return inventory


def test_receipt_conflict_on_sku():
    inv = make()
    inv.receive("tea", 1, receipt_id="a")
    with pytest.raises(ConflictError):
        inv.receive("jam", 1, receipt_id="a")


def test_tombstone_accepts_any_later_hold():
    inv = make()
    inv.cancel("r")
    inv.cancel("r")
    assert inv.hold("r", "tea", 99, 1).status == "cancelled"
    assert inv.hold("r", "jam", 1, 5).status == "cancelled"
    with pytest.raises(InvalidTransition):
        inv.refund("r", 1, "f")
    assert inv.stock("tea").available == 5


def test_refund_id_is_global():
    inv = make()
    for rid in ("a", "b"):
        inv.hold(rid, "tea", 1, 60)
        inv.confirm(rid)
    inv.refund("a", 1, "f")
    with pytest.raises(ConflictError):
        inv.refund("b", 1, "f")


def test_overdue_hold_not_refundable_and_not_counted_twice():
    inv = make()
    inv.hold("a", "tea", 5, 5)
    inv.clock.advance(5)
    with pytest.raises(InvalidTransition):
        inv.refund("a", 1, "f")
    inv.hold("b", "tea", 5, 5)
    assert inv.stock("tea").available == 0
    assert inv.expire() == []
    assert audit(inv) == []


def test_cli_replay_twice(tmp_path):
    path = tmp_path / "e.csv"
    path.write_text("event_id,at,op,reservation_id,sku,qty,ttl\na,1,receive,,tea,2,\n")
    store = str(tmp_path / "s.json")
    for expected in ("applied 1, duplicates 0, rejected 0", "applied 0, duplicates 1, rejected 0"):
        out = io.StringIO()
        assert main([store, "replay", str(path)], out=out) == 0
        assert expected in out.getvalue()
