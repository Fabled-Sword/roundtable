"""Shared suspension check. A suspension is active when suspended_at is set and
either it's indefinite (suspended_until NULL) or the auto-lift time is still in
the future. Past that, it's lazily treated as lifted (no sweep needed)."""
from datetime import datetime, timedelta, timezone


def is_suspended(suspended_at, suspended_until, now: datetime | None = None) -> bool:
    if suspended_at is None:
        return False
    if suspended_until is None:
        return True
    return suspended_until > (now or datetime.now(timezone.utc))


# --- per-worker cache of who is suspended ------------------------------------
#
# The write gate (app._block_suspended_writes) runs on every mutating request,
# and suspension is the rarest state in the system — almost always nobody. So
# the gate consults this in-memory map (user_id -> (suspended_at,
# suspended_until)) instead of opening a session per write. The map refreshes
# from the DB when older than TTL, and the suspend/unsuspend admin routes update
# it immediately on their own worker. Trade, made on purpose: with several
# workers, another worker may honor a fresh suspension up to TTL seconds late —
# for a small self-hosted deploy that beats a DB round trip on every write, and
# the suspended user's reads still degrade on their next /me regardless.
_TTL = timedelta(seconds=15)

_suspended: dict[str, tuple[datetime, datetime | None]] = {}
_loaded_at: datetime | None = None


async def is_blocked(user_id) -> bool:
    """Whether this user's writes should be refused — from cache, refreshed
    from the DB at most once per TTL per worker."""
    global _loaded_at, _suspended
    now = datetime.now(timezone.utc)
    if _loaded_at is None or now - _loaded_at > _TTL:
        # Imported here: this module is imported by model-adjacent code, and the
        # session factory pulls in the app config.
        from sqlalchemy import select

        from roundtable.models import async_session
        from roundtable.models.user import User

        async with async_session() as db:
            rows = (
                await db.execute(
                    select(User.id, User.suspended_at, User.suspended_until).where(
                        User.suspended_at.isnot(None)
                    )
                )
            ).all()
        _suspended = {str(uid): (at, until) for uid, at, until in rows}
        _loaded_at = now
    entry = _suspended.get(str(user_id))
    if entry is None:
        return False
    return is_suspended(entry[0], entry[1], now)


def mark_suspended(user_id, suspended_at, suspended_until) -> None:
    """Called by the suspend route so its own worker enforces immediately."""
    _suspended[str(user_id)] = (suspended_at, suspended_until)


def mark_lifted(user_id) -> None:
    """Called by the unsuspend route; also safe to call speculatively."""
    _suspended.pop(str(user_id), None)
