from rangeutil import contains, expand, merge_ranges, parse_range, total_length


def test_parse_single_and_span():
    assert parse_range("7") == (7, 7)
    assert parse_range("2-4") == (2, 4)


def test_merge_disjoint_and_touching():
    assert merge_ranges([(8, 9), (1, 3), (4, 6)]) == [(1, 6), (8, 9)]


def test_expand_and_total():
    assert expand([(1, 3), (2, 4)]) == [1, 2, 3, 4]
    assert total_length([(1, 3), (2, 4)]) == 4
    assert contains([(1, 3)], 2)
