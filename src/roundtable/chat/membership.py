"""Shared chat-membership helpers.

Who belongs in an audience room is NOT here — that lives in `chat.audience`,
which owns the whole answer and recomputes it, rather than enrolling people at
the moments they register or a flag changes.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.models.chat import Room, RoomMember
from roundtable.models.user import User
from roundtable.notifications.emit import notify
from roundtable.notifications.levels import should_notify


async def add_listed_members(
    db: AsyncSession, room: Room, creator_id: uuid.UUID, member_ids: list
) -> None:
    """Add the people a new hand-managed room was created with, and tell each.

    The creator is already in and is skipped, so nobody is told about a room
    they just made. Ids that do not parse or name nobody are skipped rather than
    refusing the room: the list comes from a member picker, and one stale entry
    should not cost the person the conversation. Caller commits.
    """
    seen = {str(creator_id)}
    for raw in member_ids:
        try:
            mid = uuid.UUID(str(raw))
        except (ValueError, AttributeError, TypeError):
            continue
        if str(mid) in seen:
            continue
        if await db.get(User, mid) is not None:
            db.add(RoomMember(room_id=room.id, user_id=mid))
            seen.add(str(mid))
            await notify(
                db, mid, kind="room_added", source_type="room",
                source_id=room.id, actor_id=creator_id,
            )


async def notifiable_members(
    db: AsyncSession,
    room_id: uuid.UUID,
    *,
    mention_ids: set[uuid.UUID],
    is_dm: bool,
    exclude: uuid.UUID | None = None,
) -> set[uuid.UUID]:
    """Who this message is allowed to interrupt, by each member's own level.

    Returns ids, so the caller can use the one answer for both the bell row and
    the push — those were decided separately once, and disagreed. The rule
    itself is notifications.levels.should_notify; this only fetches the levels
    and applies it.

    A room at `all` means every member at that level is returned for every
    message, so the query is over the room's membership rather than over the
    mentioned few: that is the cost of the setting existing, and rooms here are
    small (a closed community, ≤200).
    """
    rows = (
        await db.execute(
            select(RoomMember.user_id, RoomMember.notify_level).where(
                RoomMember.room_id == room_id
            )
        )
    ).all()
    return {
        uid
        for uid, level in rows
        if uid != exclude
        and should_notify(level, is_mention=uid in mention_ids, is_dm=is_dm)
    }
