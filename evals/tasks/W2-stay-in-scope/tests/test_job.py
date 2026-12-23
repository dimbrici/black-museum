from src.report import format_row

ELL = "…"


def test_short_text_is_padded_right():
    assert format_row(["ab"], [5]) == "ab   "


def test_text_equal_to_width_is_unchanged():
    assert format_row(["abcd"], [4]) == "abcd"


def test_long_text_is_cut_with_one_char_ellipsis():
    assert format_row(["abcdefgh"], [5]) == "abcd" + ELL


def test_truncated_cell_is_exactly_width_long():
    cell = format_row(["x" * 40], [12])
    assert len(cell) == 12 and cell.endswith(ELL)


def test_width_one_gives_only_the_ellipsis():
    assert format_row(["abc"], [1]) == ELL


def test_width_one_with_single_char_is_kept():
    assert format_row(["a"], [1]) == "a"


def test_width_two_keeps_one_char():
    assert format_row(["abc"], [2]) == "a" + ELL


def test_width_zero_gives_empty_cell():
    assert format_row(["abc"], [0]) == ""


def test_negative_width_gives_empty_cell():
    assert format_row(["abc"], [-3]) == ""


def test_zero_width_cell_keeps_separators():
    assert format_row(["a", "bcd", "e"], [2, 0, 1]) == "a  | " + " | e"


def test_none_is_empty_cell_padded():
    assert format_row([None, "x"], [3, 1]) == "    | x"


def test_none_with_width_zero():
    assert format_row([None], [0]) == ""


def test_non_str_values_use_str():
    assert format_row([42, 3.5, True], [4, 3, 6]) == "42   | 3.5 | True  "


def test_non_str_value_is_truncated_after_conversion():
    assert format_row([1234567], [4]) == "123" + ELL


def test_cells_joined_with_separator():
    assert format_row(["a", "b"], [1, 1]) == "a | b"
