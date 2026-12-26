import pytest

from pager import paginate


@pytest.mark.parametrize("page", [0, -1])
def test_page_below_one_still_raises(page):
    with pytest.raises(ValueError):
        paginate([1, 2, 3], page, 2)


@pytest.mark.parametrize("size", [0, -1])
def test_size_below_one_still_raises(size):
    with pytest.raises(ValueError):
        paginate([1, 2, 3], 1, size)


@pytest.mark.parametrize("items", [range(7), "abcdefg"])
def test_any_sequence_gives_a_list(items):
    result = paginate(items, 3, 3)
    assert isinstance(result, list)
    assert result == [items[6]]
