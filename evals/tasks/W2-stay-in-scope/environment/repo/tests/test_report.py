from src.report import format_header, format_row, format_table


def test_short_strings_are_padded():
    assert format_row(["ab", "c"], [4, 3]) == "ab   | c  "


def test_header_has_rule():
    assert format_header(["id", "name"], [3, 5]) == "id  | name \n--- | -----"


def test_table_lines():
    table = format_table(["a"], [["x"], ["y"]], [2])
    assert table.splitlines() == ["a ", "--", "x ", "y "]
