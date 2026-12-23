import pytest

from datakit import make_record, validate_record
from datakit.models import field_names, validate_all


def test_make_record_puts_id_first():
    assert list(make_record(3, name="x", age=4)) == ["id", "name", "age"]


def test_validate_rejects_missing_or_bool_id():
    with pytest.raises(ValueError):
        validate_record({"name": "x"})
    with pytest.raises(ValueError):
        validate_record({"id": True})


def test_field_names_first_appearance():
    records = [{"id": 1, "a": 1}, {"b": 2, "id": 2, "a": 3}]
    assert field_names(records) == ["id", "a", "b"]
    assert validate_all([{"id": 1}]) == [{"id": 1}]
