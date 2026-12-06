"""Who belongs in an audience room.

**An audience room's members are exactly the people who qualify, recomputed
whenever anything that decides it changes.** Everything here is that sentence.

It is worth stating as a property rather than as a list of enrollment events,
because the enrollment-event version is what the app had and it did not work:
`join_auto_rooms` ran at registration and once more when an admin flipped the
flag, and nothing else ever re-added anybody. Membership drifted away from the
rule the moment anything happened that the event list had not anticipated —
which included an admin removing somebody from a room the UI called mandatory,
permanently, with no process anywhere that would put them back.

The events below are triggers for a recomputation, not the definition of
membership. If the code ever needs a special case to get one of them right, the
question being asked is the wrong one:

- an account is created
- a role is granted or revoked
- a room's audience is edited, or its `auto_join` turned on
- a role that some room named is deleted

Caller owns the transaction throughout — nothing here commits.
"""
import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.models.chat import Room, RoomAutoRole, RoomMember
from roundtable.models.role import UserRole
from roundtable.models.user import User


async def audience_role_ids(db: AsyncSession, room_id: uuid.UUID) -> set[uuid.UUID]:
    """The roles that qualify somebody for this room. Empty = everybody."""
    return set(
        (
            await db.execute(select(RoomAutoRole.role_id).where(RoomAutoRole.room_id == room_id))
        ).scalars().all()
    )


async def set_audience(db: AsyncSession, room_id: uuid.UUID, role_ids: set[uuid.UUID]) -> None:
    """Replace a room's qualifying roles wholesale (set semantics)."""
    await db.execute(delete(RoomAutoRole).where(RoomAutoRole.room_id == room_id))
    for rid in role_ids:
        db.add(RoomAutoRole(room_id=room_id, role_id=rid))
    await db.flush()


async def qualifying_user_ids(db: AsyncSession, room_id: uuid.UUID) -> set[uuid.UUID]:
    """Everybody who belongs in this room, by the rule alone — said without
    reference to who is currently in it."""
    role_ids = await audience_role_ids(db, room_id)
    if not role_ids:
        # No roles named: the room is for the whole community. This is what an
        # everyone-room already was, which is why nothing needed backfilling
        # when the roles arrived.
        stmt = select(User.id)
    else:
        # ANY of the roles, not all — see RoomAutoRole.
        stmt = select(UserRole.user_id).where(UserRole.role_id.in_(role_ids)).distinct()
    return set((await db.execute(stmt)).scalars().all())


async def reconcile_room(db: AsyncSession, room: Room) -> tuple[set, set]:
    """Make one room's membership equal its audience. Returns (added, removed).

    A no-op for a hand-managed room: there is no audience to be equal to, and
    silently emptying somebody's hand-built room because the flag was off would
    be the worst possible reading of "derived".
    """
    if not room.auto_join:
        return set(), set()
    should = await qualifying_user_ids(db, room.id)
    current = set(
        (
            await db.execute(select(RoomMember.user_id).where(RoomMember.room_id == room.id))
        ).scalars().all()
    )
    added, removed = should - current, current - should
    for uid in added:
        db.add(RoomMember(room_id=room.id, user_id=uid))
    if removed:
        # Deleting the row discards `last_read_at`, `pin_order` and
        # `notify_level` with it, so somebody who loses a role and regains it
        # later re-enters as new. Judged correct rather than overlooked: a read
        # pointer into a room you were excluded from is not a thing to keep
        # warm, and the alternative — tombstoned memberships — is a second kind
        # of membership row to reason about forever.
        await db.execute(
            delete(RoomMember).where(
                RoomMember.room_id == room.id, RoomMember.user_id.in_(removed)
            )
        )
    await db.flush()
    return added, removed


async def reconcile_member(db: AsyncSession, user_id: uuid.UUID) -> tuple[set, set]:
    """Make ONE person's audience-room memberships equal what they qualify for.
    Returns (room ids joined, room ids left).

    The per-user counterpart of `reconcile_room`, and the one that runs on the
    hot paths — account creation, and every role grant or revoke. Same rule,
    asked from the other side, so a role change cannot produce an answer that
    disagrees with what the room itself would compute.

    Deliberately over ALL audience rooms rather than only the ones naming the
    role that just changed. Holding two of a room's three roles and losing one
    keeps you in it — and that falls out of asking "what do they qualify for
    now" rather than being a guard bolted onto revocation.
    """
    rooms = (
        await db.execute(select(Room).where(Room.auto_join.is_(True)))
    ).scalars().all()
    if not rooms:
        return set(), set()
    room_ids = [r.id for r in rooms]
    scoped: dict[uuid.UUID, set] = {rid: set() for rid in room_ids}
    for rid, role_id in (
        await db.execute(
            select(RoomAutoRole.room_id, RoomAutoRole.role_id).where(
                RoomAutoRole.room_id.in_(room_ids)
            )
        )
    ).all():
        scoped[rid].add(role_id)
    mine = set(
        (
            await db.execute(select(UserRole.role_id).where(UserRole.user_id == user_id))
        ).scalars().all()
    )
    member_of = set(
        (
            await db.execute(
                select(RoomMember.room_id).where(
                    RoomMember.user_id == user_id, RoomMember.room_id.in_(room_ids)
                )
            )
        ).scalars().all()
    )
    joined, left = set(), set()
    for rid in room_ids:
        wanted = scoped[rid]
        belongs = not wanted or bool(wanted & mine)
        if belongs and rid not in member_of:
            db.add(RoomMember(room_id=rid, user_id=user_id))
            joined.add(rid)
        elif not belongs and rid in member_of:
            left.add(rid)
    if left:
        await db.execute(
            delete(RoomMember).where(
                RoomMember.user_id == user_id, RoomMember.room_id.in_(left)
            )
        )
    await db.flush()
    return joined, left


async def release_role(db: AsyncSession, role_id: uuid.UUID) -> list[uuid.UUID]:
    """Called BEFORE a role is deleted. Returns the rooms it left hand-managed.

    A room scoped to exactly this one role is about to lose its only qualifying
    row, and "no rows" means everyone — so the FK cascade alone would quietly
    open a private room to the whole community, through a deletion on a screen
    that says nothing about rooms. That is the precise failure a restricted room
    exists to prevent.

    So a room this would empty is turned hand-managed instead. It stops growing
    and keeps exactly the members it has, which is the direction to fail in:
    nobody gains access they were not already granted, and an admin can see and
    fix it. A room naming other roles as well just narrows, which is what
    deleting one of several qualifying titles ought to mean.
    """
    affected = (
        await db.execute(
            select(RoomAutoRole.room_id).where(RoomAutoRole.role_id == role_id)
        )
    ).scalars().all()
    if not affected:
        return []
    await db.execute(delete(RoomAutoRole).where(RoomAutoRole.role_id == role_id))
    await db.flush()
    orphaned = [
        rid
        for rid in affected
        if not await db.scalar(
            select(RoomAutoRole.room_id).where(RoomAutoRole.room_id == rid).limit(1)
        )
    ]
    if orphaned:
        await db.execute(update(Room).where(Room.id.in_(orphaned)).values(auto_join=False))
        await db.flush()
    # The rooms that named OTHER roles too have simply narrowed, so they settle
    # the ordinary way. Done here rather than left to the caller: a route that
    # has to remember to reconcile is a route that will one day forget, and the
    # symptom would be members lingering in a room they no longer qualify for.
    narrowed = set(affected) - set(orphaned)
    for rid in narrowed:
        room = await db.get(Room, rid)
        if room is not None:
            await reconcile_room(db, room)
    return orphaned
