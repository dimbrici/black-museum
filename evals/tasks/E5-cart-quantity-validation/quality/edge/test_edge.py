import pytest

from shop import Cart


def test_zero_leaves_existing_line_unchanged():
    cart = Cart()
    cart.add_item("apple", 0.5, 2)
    with pytest.raises(ValueError):
        cart.add_item("apple", 0.5, 0)
    assert cart.quantity_of("apple") == 2
    assert cart.total() == pytest.approx(1.0)


@pytest.mark.parametrize("quantity", [0, -3])
def test_rejected_new_sku_leaves_no_price_behind(quantity):
    cart = Cart()
    with pytest.raises(ValueError):
        cart.add_item("pear", 9.0, quantity)
    cart.add_item("pear", 1.0, 2)
    assert cart.total() == pytest.approx(2.0)


def test_rejected_call_does_not_change_existing_price():
    cart = Cart()
    cart.add_item("apple", 0.5, 2)
    with pytest.raises(ValueError):
        cart.add_item("apple", 9.0, -1)
    assert cart.total() == pytest.approx(1.0)


def test_adding_to_existing_sku_keeps_first_price():
    cart = Cart()
    cart.add_item("apple", 1.0, 1)
    cart.add_item("apple", 2.0, 1)
    assert cart.quantity_of("apple") == 2
    assert cart.total() == pytest.approx(2.0)
