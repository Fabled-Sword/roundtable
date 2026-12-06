"""Where a channel sits in the sidebar — the one place that decides it.

`rooms.position` is an order the whole community sees, not a per-person
preference. Two operations exist and both live here so the invariants stay in
one file: appending a new channel at the end of its space, and rewriting a
space's order from a list.
"""
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.models.chat import Room


async def next_position(db: AsyncSession, group_id: uuid.UUID | None) -> int:
    """The position a channel created right now should take.

    The end of its own space's list. A new channel appearing at the TOP would
    push every existing room down by one, which is the one thing a fixed order
    exists to prevent — and it would do it to everybody at once.

    Caller owns the transaction; this only reads.
    """
    top = await db.scalar(
        select(func.max(Room.position)).where(
            Room.kind == "standing",
            # `IS NOT DISTINCT FROM` rather than `==`, because the main space is
            # spelled NULL and `group_id == None` compiles to `= NULL`, which is
            # never true — the main space's rooms would all be handed 1.
            Room.group_id.is_not_distinct_from(group_id),
        )
    )
    return (top or 0) + 1


def parse_room_ids(payload: dict) -> tuple[list[uuid.UUID], str | None]:
    """The `room_ids` of a reorder request, or the error code that refuses it.

    Returns `(ids, None)` or `([], code)`. One id that does not parse refuses the
    whole list: an order with a hole in it is not the arrangement the caller
    dragged.
    """
    raw_ids = payload.get("room_ids")
    if not isinstance(raw_ids, list):
        return [], "room_ids_required"
    room_ids = []
    for raw in raw_ids:
        try:
            room_ids.append(uuid.UUID(str(raw)))
        except (ValueError, AttributeError, TypeError):
            return [], "invalid_room_id"
    return room_ids, None


async def apply_room_order(
    db: AsyncSession, group_id: uuid.UUID | None, room_ids: list[uuid.UUID]
) -> list[Room]:
    """Rewrite one space's channel order to match `room_ids`, and hand the space
    back in its new order.

    Takes the WHOLE list rather than one room and an index. Two admins dragging
    at the same time with per-room writes settle on an order neither of them
    chose — each write is a claim about one room's index that says nothing about
    the others, so the last two writes interleave. A whole-list write is at
    least somebody's arrangement, and the client is already holding the list it
    just dragged.

    Rooms in the space but absent from `room_ids` keep their relative order and
    follow the named ones. That is for the admin who was looking at the list
    when somebody else created a channel: their drag is still a coherent
    instruction about the rooms they could see, and refusing it outright would
    make a busy server impossible to arrange. Ids that are NOT in this space are
    the caller's mistake and are rejected by the route before we get here.

    Caller owns the transaction.
    """
    rooms = (
        await db.execute(
            select(Room)
            .where(Room.kind == "standing", Room.group_id.is_not_distinct_from(group_id))
            .order_by(Room.position, Room.created_at)
        )
    ).scalars().all()
    by_id = {r.id: r for r in rooms}
    ordered = [by_id[rid] for rid in room_ids if rid in by_id]
    named = {r.id for r in ordered}
    ordered += [r for r in rooms if r.id not in named]
    for index, room in enumerate(ordered, start=1):
        room.position = index
    return ordered
