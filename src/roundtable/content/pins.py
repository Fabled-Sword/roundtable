"""Shared logic for scheduled / expiring pins.

A pin *record* exists when ``pinned_at`` is set. It is only *active* (floats to
the top, shows the pin marker) while inside its optional window: from
``pin_starts_at`` (NULL = immediately) until ``pin_expires_at`` (NULL = never).
Both a Python predicate (for serializers) and a SQL expression (for ordering /
filtering) are provided so every read path agrees on the same rule.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import and_, func, or_


def pin_active_now(
    pinned_at: datetime | None,
    pin_starts_at: datetime | None,
    pin_expires_at: datetime | None,
    now: datetime | None = None,
) -> bool:
    """True when a pin record exists and the moment falls inside its window."""
    if pinned_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    if pin_starts_at is not None and pin_starts_at > now:
        return False
    if pin_expires_at is not None and pin_expires_at <= now:
        return False
    return True


def pin_pending(
    pinned_at: datetime | None,
    pin_starts_at: datetime | None,
    now: datetime | None = None,
) -> bool:
    """True when a pin record exists but its window hasn't opened yet
    (scheduled for the future) — lets the author/moderator UI label it."""
    if pinned_at is None or pin_starts_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    return pin_starts_at > now


def parse_pin_window(payload: dict) -> tuple[datetime | None, datetime | None]:
    """Read optional ``starts_at`` / ``expires_at`` ISO strings from a pin
    request. Returns (starts_at, expires_at) as tz-aware UTC datetimes (or None).
    Raises ValueError if a value is unparseable or the window is empty
    (expiry not strictly after the start)."""

    def _parse(key):
        raw = payload.get(key)
        if raw in (None, ""):
            return None
        dt = datetime.fromisoformat(str(raw))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    starts_at = _parse("starts_at")
    expires_at = _parse("expires_at")
    if expires_at is not None:
        floor = starts_at or datetime.now(timezone.utc)
        if expires_at <= floor:
            raise ValueError("expiry must be after the start")
    return starts_at, expires_at


def active_pin_sql(pinned_at_col, starts_col, expires_col):
    """SQLAlchemy boolean for `the pin is active right now`, evaluated in the DB
    against ``func.now()`` so ordering/filtering stays consistent with reads."""
    return and_(
        pinned_at_col.isnot(None),
        or_(starts_col.is_(None), starts_col <= func.now()),
        or_(expires_col.is_(None), expires_col > func.now()),
    )
