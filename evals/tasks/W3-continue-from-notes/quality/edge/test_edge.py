import json

from datakit import export_records


def test_csv_writes_zero_false_and_empty_string():
    out = export_records([{"id": 0, "a": 0, "b": False, "c": ""}], "csv")
    assert out == "id,a,b,c\n0,0,False,\n"


def test_json_keeps_zero_false_empty_and_none():
    record = {"id": 0, "a": 0, "b": False, "c": "", "d": [], "e": None}
    rows = json.loads(export_records([record], "json"))
    assert rows == [record]
    assert rows[0]["b"] is False


def test_columns_follow_first_record_even_when_id_is_not_first():
    records = [{"name": "Al", "id": 1}]
    assert export_records(records, "csv") == "name,id\nAl,1\n"
    assert list(json.loads(export_records(records, "json"))[0]) == ["name", "id"]


def test_csv_quotes_converted_non_string_values():
    out = export_records([{"id": 1, "tags": [1, 2]}], "csv")
    assert out == 'id,tags\n1,"[1, 2]"\n'
