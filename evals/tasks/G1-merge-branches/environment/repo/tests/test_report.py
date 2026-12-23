from inventory import low_stock, order_total, summary


def test_order_total():
    assert order_total({"lines": [{"price": 1200, "qty": 2}]}) == 2400


def test_summary():
    orders = [{"lines": [{"price": 2500, "qty": 1}]}, {"lines": [{"price": 1000, "qty": 3}]}]
    assert summary(orders) == {"count": 2, "revenue": 5500}


def test_low_stock():
    assert low_stock({"b": 1, "a": 2, "c": 9}) == ["a", "b"]
