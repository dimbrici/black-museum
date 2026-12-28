import pytest

from stockroom import (InsufficientStock, Inventory, InvalidTransition, ManualClock,
                       Store, audit)


def make():
    inventory = Inventory(Store(), ManualClock())
    inventory.receive("tea", 5)
    return inventory


def test_hold_confirm():
    inventory = make()
    inventory.hold("r1", "tea", 2, 60)
    inventory.confirm("r1")
    stock = inventory.stock("tea")
    assert (stock.available, stock.held, stock.sold) == (3, 0, 2)
    assert audit(inventory) == []


def test_cancel_returns_stock():
    inventory = make()
    inventory.hold("r1", "tea", 2, 60)
    inventory.cancel("r1")
    assert inventory.stock("tea").available == 5
    with pytest.raises(InvalidTransition):
        inventory.confirm("r1")


def test_cannot_oversell():
    inventory = make()
    with pytest.raises(InsufficientStock):
        inventory.hold("r1", "tea", 6, 60)
