from inventory.pricing import compute


def test_simple_total():
    assert compute([(1000, 2), (500, 1)]) == 2500


def test_empty():
    assert compute([]) == 0
