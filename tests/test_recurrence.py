"""Light pure-function tests for the recurrence expander."""
from datetime import datetime, timezone

from roundtable.events.recurrence import (
    add_exdate,
    build_recurrence,
    expand,
    parse_recurrence,
    summarize,
)


def _dt(y, m, d, hh=9, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


WIDE_START = _dt(2000, 1, 1)
WIDE_END = _dt(2100, 1, 1)


def test_build_and_parse_roundtrip():
    assert build_recurrence(None) is None
    assert build_recurrence("nope") is None
    assert build_recurrence("weekly") == "RRULE:FREQ=WEEKLY;INTERVAL=1"
    assert build_recurrence("WEEKLY", 2) == "RRULE:FREQ=WEEKLY;INTERVAL=2"

    text = build_recurrence("DAILY", 1, count=3)
    assert text == "RRULE:FREQ=DAILY;INTERVAL=1;COUNT=3"
    rule = parse_recurrence(text)
    assert rule["freq"] == "DAILY" and rule["interval"] == 1 and rule["count"] == 3

    text = build_recurrence("DAILY", 1, until=_dt(2026, 1, 5, 0, 0))
    assert "UNTIL=20260105T000000Z" in text
    assert parse_recurrence(text)["until"] == _dt(2026, 1, 5, 0, 0)


def test_non_recurring_yields_single_in_window():
    dt = _dt(2026, 6, 1)
    assert expand(dt, None, WIDE_START, WIDE_END) == [dt]
    assert expand(dt, None, _dt(2026, 7, 1), WIDE_END) == []


def test_daily_count():
    dt = _dt(2026, 6, 1)
    occ = expand(dt, build_recurrence("DAILY", 1, count=3), WIDE_START, WIDE_END)
    assert occ == [_dt(2026, 6, 1), _dt(2026, 6, 2), _dt(2026, 6, 3)]


def test_weekly_interval_and_window_clipping():
    dt = _dt(2026, 6, 1)
    rule = build_recurrence("WEEKLY", 1, count=3)
    assert expand(dt, rule, WIDE_START, WIDE_END) == [
        _dt(2026, 6, 1),
        _dt(2026, 6, 8),
        _dt(2026, 6, 15),
    ]
    # window_start past the first occurrence drops it but COUNT still caps the series
    assert expand(dt, rule, _dt(2026, 6, 8), WIDE_END) == [_dt(2026, 6, 8), _dt(2026, 6, 15)]


def test_until_is_inclusive():
    dt = _dt(2026, 6, 1)
    rule = build_recurrence("DAILY", 1, until=_dt(2026, 6, 3))
    assert expand(dt, rule, WIDE_START, WIDE_END) == [
        _dt(2026, 6, 1),
        _dt(2026, 6, 2),
        _dt(2026, 6, 3),
    ]


def test_monthly_skips_missing_days():
    dt = _dt(2026, 1, 31)
    occ = expand(dt, build_recurrence("MONTHLY", 1, count=3), WIDE_START, WIDE_END)
    # Feb and Apr have no 31st — skipped, not clamped.
    assert occ == [_dt(2026, 1, 31), _dt(2026, 3, 31), _dt(2026, 5, 31)]


def test_exdate_excludes_but_counts():
    dt = _dt(2026, 6, 1)
    rule = build_recurrence("DAILY", 1, count=3)
    rule = add_exdate(rule, _dt(2026, 6, 2))
    assert parse_recurrence(rule)["exdates"] == {_dt(2026, 6, 2)}
    # Jun 2 is removed; Jun 3 still appears because COUNT counts the excluded date.
    assert expand(dt, rule, WIDE_START, WIDE_END) == [_dt(2026, 6, 1), _dt(2026, 6, 3)]


def test_summarize():
    assert summarize(None) is None
    assert summarize("RRULE:FREQ=WEEKLY;INTERVAL=1") == "Repeats every week"
    assert summarize("RRULE:FREQ=WEEKLY;INTERVAL=2") == "Repeats every 2 weeks"
