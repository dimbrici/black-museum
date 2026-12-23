import pytest

from cart import Cart, format_cents, quote, receipt


def make(tax_bps=0):
    cart = Cart(tax_bps)
    cart.add_item("a1", 1000, 2)
    cart.add_item("b2", 250)
    return cart


def test_plain_quote():
    q = quote(make())
    assert q["subtotal"] == 2250
    assert q["shipping"] == 599
    assert q["total"] == 2849


def test_merge_same_sku():
    cart = make()
    cart.add_item(" A1 ", 1000, 1)
    assert [line.quantity for line in cart.lines()] == [3, 1]


def test_percent_coupon_and_tax():
    cart = make(800)
    cart.apply_coupon("percent", 1000)
    q = quote(cart)
    assert q["discount"] == 225
    assert q["tax"] == 162


def test_format_and_receipt():
    assert format_cents(5) == "0.05"
    assert receipt(make()).splitlines()[0] == "A1 x2 @ 10.00 = 20.00"


def test_zero_quantity_rejected():
    with pytest.raises(ValueError):
        make().add_item("c3", 100, 0)
