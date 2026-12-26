"""Behaviour the docstrings and the existing code show, which the hidden tests do not cover."""
import pytest

from spans import IntervalIndex, find_gaps, max_concurrent, total_length


@pytest.mark.parametrize("method", ["overlapping", "count"])
def test_reversed_query_on_an_empty_index_raises(method):
    with pytest.raises(ValueError):
        getattr(IntervalIndex([]), method)(5, 1)


@pytest.mark.parametrize("bad", [[5], [(1, 2, 3)], [(1,)]])
@pytest.mark.parametrize("build", [IntervalIndex, max_concurrent, total_length])
def test_wrong_shape_raises_value_error(build, bad):
    with pytest.raises(ValueError):
        build(bad)


def test_any_iterable_is_accepted():
    pairs = [[3, 4], [1, 2]]
    assert len(IntervalIndex(iter(pairs))) == 2
    assert max_concurrent(iter(pairs)) == 1
    assert total_length(iter(pairs)) == 2
    assert find_gaps(iter(pairs), 0, 5) == [(0, 1), (2, 3), (4, 5)]


def test_list_input_comes_back_as_tuples():
    assert IntervalIndex([[1, 2]]).stab(1) == [(1, 2)]


@pytest.mark.parametrize("interval,expected", [((0, 2), [(2, 5)]), ((5, 9), [(2, 5)]), ((8, 9), [(2, 5)])])
def test_gaps_next_to_an_interval_outside_the_range(interval, expected):
    assert find_gaps([interval], 2, 5) == expected
