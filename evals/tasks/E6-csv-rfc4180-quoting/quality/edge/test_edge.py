from tabular import to_csv


def test_lone_carriage_return_is_quoted():
    assert to_csv([["a\rb", "c"]]) == '"a\rb",c\n'
