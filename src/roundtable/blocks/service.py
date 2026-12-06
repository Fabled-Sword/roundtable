"""Who a viewer has chosen not to hear from.

**One question is the whole contract**, in two shapes: [blocked_ids] to fetch the
answer and filter in Python, [blocked_scope] to fold it into a query. Every
surface that renders somebody else's content asks one of them. That matters more
than it looks — a block that holds in the transcript but leaks in search, or in
the promoted stream, or in a notification, is worse than no block at all,
because the member believed they were done with this person and then met them
somewhere they weren't braced for.

Reach for [blocked_scope] wherever the result set is counted or paged: filtering
a page after the database has already chosen it hands the reader a short page
and a total that counts rows they will never see.

**Directional.** These are the people *this viewer* blocked. The reverse
direction — people who blocked the viewer — is deliberately never consulted when
deciding what the viewer may see, because the block is one-way: being blocked
changes nothing about what you can read (models/block.py). It is consulted in
exactly one place, [blocks_between], where somebody is trying to open a NEW
private channel with a person who wants none.
"""
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.models.block import Block


async def blocked_ids(db: AsyncSession, viewer_id: uuid.UUID | None) -> set[uuid.UUID]:
    """The people [viewer_id] has blocked. Empty for an anonymous reader.

    Cheap by design — one indexed read of a table that holds a handful of rows
    per member — because the alternative is joining it into a dozen queries and
    then discovering the one that was missed.
    """
    if viewer_id is None:
        return set()
    return set(
        (
            await db.execute(select(Block.blocked_id).where(Block.blocker_id == viewer_id))
        ).scalars().all()
    )


def blocked_scope(viewer_id: uuid.UUID | None):
    """The same answer as [blocked_ids], as a subquery to filter IN SQL.

    For the surfaces that cannot fetch-then-filter: anything that COUNTS its
    matches, or pages through them. Post-filtering a page there is not merely
    inefficient, it is wrong twice over — the page comes back silently short of
    the size it promised, and a total computed without the predicate advertises
    results the reader can never reach.

    Returns None for an anonymous reader, so callers can skip the predicate
    rather than build `NOT IN (empty)`.
    """
    if viewer_id is None:
        return None
    return select(Block.blocked_id).where(Block.blocker_id == viewer_id)


async def blocks_between(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> bool:
    """Whether EITHER of these two has blocked the other.

    The one place direction is dropped, and only for starting a new private
    conversation. A one-way block still has to stop the blocked member from
    opening a DM, or "I don't want to hear from you" would be a rule the other
    person can simply ignore by picking a different room.
    """
    if a == b:
        return False
    found = await db.scalar(
        select(Block.id)
        .where(
            ((Block.blocker_id == a) & (Block.blocked_id == b))
            | ((Block.blocker_id == b) & (Block.blocked_id == a))
        )
        .limit(1)
    )
    return found is not None


async def set_block(db: AsyncSession, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> None:
    """Block, idempotently. Blocking someone already blocked is a no-op rather
    than an error — the member's intent is "I don't want to hear from them", and
    it is already true."""
    exists = await db.scalar(
        select(Block.id)
        .where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)
        .limit(1)
    )
    if exists is None:
        db.add(Block(blocker_id=blocker_id, blocked_id=blocked_id))


async def clear_block(db: AsyncSession, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> None:
    """Unblock, idempotently, for the mirror of the reason above."""
    await db.execute(
        delete(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)
    )
