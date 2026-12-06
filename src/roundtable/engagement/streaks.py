"""Presence-based streaks.

A streak counts days the member *visited and used the service* — NOT days they
posted or chatted (you can't farm "showing up", and we don't want people doing
things just to keep a number alive). Updated opportunistically from the
`last_seen_at` heartbeat sites, gated to one write per member per UTC day. This
module OWNS the member_stats streak fields; the recompute job never touches them.
"""
from datetime import date, datetime, timezone

from roundtable.engagement.upsert import upsert_member_stats
from roundtable.models.member_stats import MemberStats


def streak_after(prev_active: date | None, today: date, prev_current: int) -> int:
    """New current-streak length given the member's previous active day. Same day
    → unchanged; the immediately preceding day → +1; any gap or first-ever → 1."""
    if prev_active == today:
        return prev_current
    if prev_active is not None and (today - prev_active).days == 1:
        return prev_current + 1
    return 1


async def touch_active_day(db, user_id) -> None:
    """Mark the member active today (one write per member per UTC day). Upserts
    ONLY the streak fields, so it never races the recompute job's standing/pulse.
    Does not commit — the caller owns the transaction."""
    today = datetime.now(timezone.utc).date()
    row = await db.get(MemberStats, user_id)
    if row is not None and row.last_active_on == today:
        return  # already counted today — cheap early-out on the hot path
    prev_active = row.last_active_on if row else None
    prev_current = row.current_streak if row else 0
    current = streak_after(prev_active, today, prev_current)
    longest = max(current, row.longest_streak if row else 0)
    # A new day here is also one more day on the "days here" track — the
    # cumulative count that, unlike the streak, never resets.
    active_days = (row.active_days if row else 0) + 1
    await upsert_member_stats(
        db,
        user_id,
        {
            "current_streak": current,
            "longest_streak": longest,
            "last_active_on": today,
            "active_days": active_days,
        },
    )
