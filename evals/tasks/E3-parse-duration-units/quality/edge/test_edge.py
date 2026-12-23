import pytest
from durations import parse_duration


def test_repeated_unit_in_mixed_case_raises():
    with pytest.raises(ValueError):
        parse_duration("1h1H")
