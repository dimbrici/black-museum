from rangeutil.render import describe, format_ranges


def test_format_ranges():
    assert format_ranges([(5, 5), (1, 3)]) == "1-3,5"


def test_describe():
    assert describe([(1, 2), (3, 4)]) == "1 range(s), 4 number(s): 1-4"
