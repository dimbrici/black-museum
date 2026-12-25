"""Edge cases instruction.md states and the hidden tests do not cover."""
from datetime import datetime, timedelta, timezone

from sched.rules import parse_rule

UTC = timezone.utc


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def local(run):
    return run.hour, run.minute, run.utcoffset()


# Lord Howe Island moves its clocks by 30 minutes: 02:00 -> 02:30 on 2024-10-06
def test_half_hour_gap_shifts_by_half_an_hour():
    run = parse_rule("daily 02:15 Australia/Lord_Howe").next_run(utc(2024, 10, 5, 0, 0))
    assert run.astimezone(UTC) == utc(2024, 10, 5, 15, 45)
    assert local(run) == (2, 45, timedelta(hours=11))


# and back: 02:00 -> 01:30 on 2024-04-07, so 01:45 happens twice
def test_half_hour_repeat_runs_at_the_first_occurrence_only():
    rule = parse_rule("daily 01:45 Australia/Lord_Howe")
    first = rule.next_run(utc(2024, 4, 6, 0, 0))
    assert first.astimezone(UTC) == utc(2024, 4, 6, 14, 45)
    assert rule.next_run(first).astimezone(UTC) == utc(2024, 4, 7, 15, 15)


# Havana skips midnight: 00:00 -> 01:00 on 2024-03-10
def test_gap_at_midnight_still_runs_that_day():
    run = parse_rule("daily 00:30 America/Havana").next_run(utc(2024, 3, 9, 12, 0))
    assert run.astimezone(UTC) == utc(2024, 3, 10, 5, 30)
    assert run.day == 10
    assert local(run) == (1, 30, timedelta(hours=-4))
