"""When a recurring sweep counts as having gone quiet.

This is the half of "background work fails invisibly" that has no exception
behind it. A sweep that RAISES gets caught, logged and recorded; a sweep that
simply stops running — its loop cancelled, or the process up with the scheduler
dead — raises nothing anywhere, and the only evidence is a timestamp that
stopped advancing. So the staleness rule is the detection, and it is worth
pinning precisely.
"""
from datetime import datetime, timedelta, timezone

from roundtable.jobs.sweeps import DAILY, OVERDUE_FACTOR, is_overdue
from roundtable.models.scheduled_run import ScheduledRun

NOW = datetime(2026, 8, 29, 12, 0, tzinfo=timezone.utc)


def _row(*, ago: timedelta, every: int = DAILY) -> ScheduledRun:
    return ScheduledRun(
        name="retention",
        last_run_at=NOW - ago,
        ok=True,
        last_error=None,
        last_ok_at=NOW - ago,
        expected_interval_seconds=every,
    )


def test_a_sweep_that_has_never_run_is_not_overdue():
    """No row is a real state, not a fault.

    A fresh instance has not reached its first wake. Reporting that as broken on
    day one teaches an operator to scroll past this card before it ever says
    something true, which is the failure mode the whole surface exists to avoid.
    """
    assert is_overdue(None, now=NOW) is False


def test_a_sweep_that_just_ran_is_fine():
    assert is_overdue(_row(ago=timedelta(hours=1)), now=NOW) is False


def test_one_missed_run_is_tolerated():
    """A single miss is explained by clock drift, a slow run, or a restart
    landing near the wake. Crying wolf costs the card its credibility."""
    assert is_overdue(_row(ago=timedelta(days=1, hours=12)), now=NOW) is False


def test_two_missed_runs_is_overdue():
    assert is_overdue(_row(ago=timedelta(days=2, minutes=1)), now=NOW) is True


def test_lateness_is_measured_against_the_sweep_s_own_cadence():
    """The engagement recompute runs on an admin-tunable interval, not nightly.

    A shared threshold would call a 15-minute sweep healthy two days after it
    stopped — which is why the cadence rides on the row instead of being one
    constant here.
    """
    quarter_hour = 15 * 60
    stopped_an_hour_ago = _row(ago=timedelta(hours=1), every=quarter_hour)
    assert is_overdue(stopped_an_hour_ago, now=NOW) is True
    # The same gap against a daily sweep is unremarkable.
    assert is_overdue(_row(ago=timedelta(hours=1), every=DAILY), now=NOW) is False


def test_the_grace_is_exactly_the_factor():
    every = 3600
    row = _row(ago=timedelta(seconds=every * OVERDUE_FACTOR), every=every)
    # Exactly at the boundary is not yet late — the comparison is strict, so a
    # sweep is given its full allowance rather than being flagged on the tick.
    assert is_overdue(row, now=NOW) is False


def test_a_nonsense_cadence_does_not_flag_a_sweep_that_just_ran():
    """A zero or negative interval is a bug in the caller, and the clamp keeps
    it from turning into a zero-second grace that reports a sweep as missing one
    tick after it finished. It is still a short leash — which is correct, since
    a sweep claiming to run every zero seconds IS misconfigured — but the alarm
    should come from the sweep being late, not from arithmetic."""
    assert is_overdue(_row(ago=timedelta(seconds=1), every=0), now=NOW) is False
    assert is_overdue(_row(ago=timedelta(minutes=5), every=0), now=NOW) is True


def test_a_naive_timestamp_is_read_as_utc():
    """Postgres returns these aware, but a fixture or an older row might not —
    and subtracting a naive from an aware datetime raises rather than comparing
    wrongly, which would take down the admin page instead of the sweep."""
    row = _row(ago=timedelta(days=5))
    row.last_run_at = row.last_run_at.replace(tzinfo=None)
    assert is_overdue(row, now=NOW) is True
