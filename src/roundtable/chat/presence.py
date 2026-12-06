"""Presence — derived from a heartbeat on users.last_seen_at.

A user is "online" when their last_seen_at is within ONLINE_WINDOW.
Derived-from-timestamp (rather than an in-memory roster) is robust across
workers and restarts. Coming-online is broadcast immediately for snappy UI;
going-offline is detected when the timestamp ages out.

**Presence means a person is looking, not that a socket is open.** The Android
app keeps the chat socket open around the clock so notifications arrive with
the app closed, and a browser tab keeps its socket open while hidden. If the
open socket counted, every member with the app installed would be "online"
forever and would earn a streak for every day their phone was switched on.
So only a heartbeat from a client a person is looking at — a ping with
`"active": true` — refreshes presence and counts the day as a visit. The
socket itself, and a bare ping, are only the connection staying alive.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from roundtable.chat.realtime import publish
from roundtable.engagement.streaks import touch_active_day
from roundtable.models.user import User

# Online if seen within this window; the client heartbeats well inside it.
ONLINE_WINDOW = timedelta(seconds=50)


def came_online(previous: datetime | None, now: datetime) -> bool:
    """Whether a heartbeat at `now` takes a member from offline to online."""
    return previous is None or now - previous > ONLINE_WINDOW


async def mark_looking(db, user_id) -> None:
    """A person has the app in front of them: refresh last_seen, count today as
    a visit (once per day — `touch_active_day` early-outs after the first), and
    tell everyone they came online if they had been offline."""
    now = datetime.now(timezone.utc)
    user = await db.get(User, user_id)
    if user is None:
        return
    announce = came_online(user.last_seen_at, now)
    user.last_seen_at = now
    await touch_active_day(db, user_id)
    if announce:
        await publish(db, ["*"], {"type": "presence", "user_id": str(user_id), "online": True})
    await db.commit()


async def online_user_ids(db) -> list[str]:
    cutoff = datetime.now(timezone.utc) - ONLINE_WINDOW
    rows = (
        await db.execute(select(User.id).where(User.last_seen_at.is_not(None), User.last_seen_at > cutoff))
    ).scalars().all()
    return [str(r) for r in rows]
