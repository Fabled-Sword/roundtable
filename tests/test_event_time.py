"""All-day date flooring — keeps an all-day event pinned to its calendar date.

Light, per the testing-light rule: the form sends all-day starts as UTC
midnight, and the server floors defensively so the stored date can't drift.
"""
from datetime import datetime, timezone

from roundtable.events.routes import _utc_date_floor


def test_utc_date_floor_strips_time_to_midnight():
    dt = datetime(2026, 7, 4, 18, 30, 5, tzinfo=timezone.utc)
    assert _utc_date_floor(dt) == datetime(2026, 7, 4, tzinfo=timezone.utc)


def test_utc_date_floor_is_noop_for_utc_midnight():
    # The client already sends all-day as UTC midnight, so this is the live path.
    dt = datetime(2026, 7, 4, tzinfo=timezone.utc)
    assert _utc_date_floor(dt) == dt
