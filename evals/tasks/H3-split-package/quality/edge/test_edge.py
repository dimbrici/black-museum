import datetime as dt

import pytest

import lib

SHEET = """2024-03-05 | alice | apollo | 6h
2024-03-05 | alice | zeus | 5h | #ops
2024-03-06 | bob | apollo | 45m
"""


def test_overbooked_days_after_split():
    sheet = lib.parse_timesheet(SHEET)
    assert sheet.overbooked_days() == [("alice", dt.date(2024, 3, 5))]
    assert sheet.overbooked_days(limit=11 * 60) == []


def test_filter_and_grouping_after_split():
    sheet = lib.parse_timesheet(SHEET)
    assert sheet.filter(tag="#ops").total_minutes() == 300
    assert len(sheet.filter(since=dt.date(2024, 3, 6))) == 1
    assert sheet.summarize("date").totals == {"2024-03-05": 660, "2024-03-06": 45}
    with pytest.raises(lib.ValidationError) as ei:
        sheet.summarize("week")
    assert str(ei.value) == "by: unknown grouping 'week'"


def test_add_rejects_non_entry():
    with pytest.raises(lib.ValidationError) as ei:
        lib.Timesheet().add("2024-03-05 | alice | apollo | 1h")
    assert str(ei.value) == "entry: must be an Entry"


def test_validation_error_from_timesheet_line():
    text = "2024-03-05|alice|apollo|1h\n2024-03-05||apollo|1h\n"
    with pytest.raises(lib.ValidationError) as ei:
        lib.parse_timesheet(text)
    assert str(ei.value) == "person: must not be empty"
    sheet = lib.parse_timesheet(text, skip_invalid=True)
    assert sheet.skipped == [(2, "person: must not be empty")]


def test_parsing_module_has_default_delimiter():
    from lib.parsing import DEFAULT_DELIMITER

    assert DEFAULT_DELIMITER == "|"
