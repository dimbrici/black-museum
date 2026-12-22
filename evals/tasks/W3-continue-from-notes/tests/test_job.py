import copy
import json

import pytest

from datakit import export_records

RECORDS = [
    {"id": 2, "name": "Bo", "age": 30},
    {"id": 1, "name": "Al", "city": "Rome"},
]


def test_csv_columns_first_record_then_new_keys():
    assert export_records(RECORDS, "csv") == "id,name,age,city\n2,Bo,30,\n1,Al,,Rome\n"


def test_csv_keeps_input_order():
    out = export_records([{"id": 5}, {"id": 1}, {"id": 3}], "csv")
    assert out == "id\n5\n1\n3\n"


def test_csv_quotes_comma_quote_and_newline():
    out = export_records([{"id": 1, "t": "a,b"}, {"id": 2, "t": 'say "hi"'}, {"id": 3, "t": "x\ny"}], "csv")
    assert out == 'id,t\n1,"a,b"\n2,"say ""hi"""\n3,"x\ny"\n'


def test_csv_quotes_carriage_return_and_leaves_plain_fields_bare():
    out = export_records([{"id": 1, "t": "a\rb", "u": "plain text"}], "csv")
    assert out == 'id,t,u\n1,"a\rb",plain text\n'


def test_csv_quotes_header_names_too():
    assert export_records([{"id": 1, "a,b": 2}], "csv") == 'id,"a,b"\n1,2\n'


def test_csv_none_and_missing_are_empty_and_others_use_str():
    out = export_records([{"id": 1, "a": None, "b": 2.5, "c": True}, {"id": 2}], "csv")
    assert out == "id,a,b,c\n1,,2.5,True\n2,,,\n"


def test_csv_empty_records():
    assert export_records([], "csv") == ""


def test_json_sorted_by_id_with_all_columns():
    rows = json.loads(export_records(RECORDS, "json"))
    assert [r["id"] for r in rows] == [1, 2]
    assert rows[0] == {"id": 1, "name": "Al", "age": None, "city": "Rome"}
    assert rows[1] == {"id": 2, "name": "Bo", "age": 30, "city": None}


def test_json_key_order_is_column_order():
    rows = json.loads(export_records(RECORDS, "json"))
    assert all(list(r) == ["id", "name", "age", "city"] for r in rows)


def test_json_exact_text_and_trailing_newline():
    out = export_records([{"id": 1, "a": "x"}], "json")
    assert out == '[\n  {\n    "id": 1,\n    "a": "x"\n  }\n]\n'


def test_json_keeps_non_ascii():
    out = export_records([{"id": 1, "name": "Zoë"}], "json")
    assert "Zoë" in out and "\\u" not in out


def test_json_empty_records():
    assert export_records([], "json") == "[]\n"


def test_json_sort_is_stable_for_equal_ids():
    rows = json.loads(export_records([{"id": 1, "n": "a"}, {"id": 0, "n": "z"}, {"id": 1, "n": "b"}], "json"))
    assert [r["n"] for r in rows] == ["z", "a", "b"]


def test_unknown_format_message():
    with pytest.raises(ValueError) as info:
        export_records(RECORDS, "xml")
    assert str(info.value) == "unknown format: xml"


def test_format_is_case_sensitive_and_checked_for_empty_input():
    with pytest.raises(ValueError, match="^unknown format: CSV$"):
        export_records([], "CSV")


def test_input_is_not_modified():
    data = copy.deepcopy(RECORDS)
    export_records(data, "csv")
    export_records(data, "json")
    assert data == RECORDS
