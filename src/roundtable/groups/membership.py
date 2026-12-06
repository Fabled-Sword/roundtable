"""Being in a space, as one operation each way.

Membership is of the SPACE, not of each channel: joining puts every one of the
space's channels in the member's rail at once, and leaving takes them all away.
The space's own routes negotiate entry (invitations, requests, the owner's
queue); anything else that grants a space, such as the Patreon tier sync, comes
through here so the channels follow the membership the same way.
"""
from sqlalchemy import delete, select

from roundtable.models.chat import Room, RoomMember
from roundtable.models.group import GroupMember


async def channel_ids(db, group_id) -> list:
    return list(
        (await db.execute(select(Room.id).where(Room.group_id == group_id))).scalars().all()
    )


async def add_to_channels(db, group_id, user_id) -> None:
    """Join every channel in the space.

    Membership is of the SPACE, not of individual channels — someone let into a
    group should find its rooms already there rather than having to hunt for
    them. Per-channel quiet is what `RoomMember.notify_level` is for.
    """
    room_ids = await channel_ids(db, group_id)
    if not room_ids:
        return
    existing = set(
        (
            await db.execute(
                select(RoomMember.room_id).where(
                    RoomMember.room_id.in_(room_ids), RoomMember.user_id == user_id
                )
            )
        ).scalars().all()
    )
    for room_id in room_ids:
        if room_id not in existing:
            db.add(RoomMember(room_id=room_id, user_id=user_id))


async def remove_from_channels(db, group_id, user_id) -> None:
    room_ids = await channel_ids(db, group_id)
    if not room_ids:
        return
    await db.execute(
        delete(RoomMember).where(
            RoomMember.room_id.in_(room_ids), RoomMember.user_id == user_id
        )
    )


async def add_member(db, group_id, user_id) -> bool:
    """Make [user_id] a member of the space, channels included. False when they
    already were, so a caller that records what it granted can tell the two apart."""
    existing = await db.scalar(
        select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
    )
    if existing is not None:
        return False
    db.add(GroupMember(group_id=group_id, user_id=user_id, role="member"))
    await add_to_channels(db, group_id, user_id)
    return True


async def remove_member(db, group_id, user_id) -> None:
    """Take [user_id] out of the space and its channels. An owner is never removed
    this way: a space cannot be left without one."""
    await db.execute(
        delete(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.user_id == user_id,
            GroupMember.role != "owner",
        )
    )
    await remove_from_channels(db, group_id, user_id)
