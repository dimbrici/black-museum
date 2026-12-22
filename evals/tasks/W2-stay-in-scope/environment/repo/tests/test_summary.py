from src.summary import largest, total


def test_total_ignores_none():
    assert total([1, None, 2]) == 3


def test_largest():
    assert largest([3, 9, 2]) == 9
    assert largest([]) is None
