"""DB-facing conversation logic: find the conversation around a message, pick
its anchor, and read a promotion's messages. The math lives in `session.py` (pure, unit-tested); this module
only loads rows and persists results.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.chat.realtime import publish_room
from roundtable.conversations import session as sess
from roundtable.models.chat import Message, Room, RoomMember, in_channel
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion, PromotedMessage
from roundtable.models.reaction import Reaction
from roundtable.models.user import User

# How far back to sample a room's history when measuring its tempo. Long enough
# to be representative, short enough that a room's pace can change over months
# without the threshold being anchored to how it behaved a year ago.
TEMPO_SAMPLE = 200
# Hard ceiling on window reads. A runaway session shouldn't be able to pull
# thousands of rows into the session walk.
MAX_TRANSCRIPT = 500
# The most messages one promotion may hold. A post is a conversation worth a
# wider look, not a room's archive.
MAX_PROMOTED = 200


def _tuning(cfg) -> dict:
    """Windowing knobs for the pure layer. `cfg` is the admin-tuned engagement
    config; None falls back to `session.py`'s documented defaults, which keeps
    every caller from having to hold one."""
    if cfg is None:
        return {}
    return {
        "min_gap": cfg.gap_min_seconds,
        "max_gap": cfg.gap_max_seconds,
        "tempo_multiple": cfg.session_gap_tempo_multiple,
    }


def _anchor_tuning(cfg) -> dict:
    if cfg is None:
        return {}
    return {
        "w_reply": cfg.anchor_weight_reply,
        "w_distinct": cfg.anchor_weight_distinct_replier,
        "w_reaction": cfg.anchor_weight_reaction,
    }


async def room_gap_threshold(db: AsyncSession, room_id: uuid.UUID, cfg=None) -> float:
    """Seconds of silence that end a session in this room, from its own tempo."""
    rows = (
        await db.execute(
            select(Message.created_at)
            .where(Message.room_id == room_id, in_channel())
            .order_by(Message.created_at.desc())
            .limit(TEMPO_SAMPLE)
        )
    ).scalars().all()
    return sess.gap_threshold(list(rows), **_tuning(cfg))


async def window_rows(
    db: AsyncSession, room_id: uuid.UUID, since: datetime, until: datetime | None = None
) -> list[tuple[datetime, str, str | None]]:
    """`(created_at, id, reply_to_id)` triples for the pure session walkers.
    Soft-deleted messages stay in — they still mark that the room was busy, and
    dropping them would invent silence that never happened."""
    stmt = select(Message.created_at, Message.id, Message.reply_to_id).where(
        Message.room_id == room_id, Message.created_at >= since, in_channel()
    )
    if until is not None:
        stmt = stmt.where(Message.created_at <= until)
    rows = (await db.execute(stmt.order_by(Message.created_at).limit(MAX_TRANSCRIPT * 2))).all()
    return [(c, str(i), str(r) if r else None) for c, i, r in rows]


async def session_messages(
    db: AsyncSession, room_id: uuid.UUID, message_id: uuid.UUID, cfg=None
) -> list[uuid.UUID] | None:
    """The conversation around `message_id`, as its message ids, oldest first:
    what the promote dialog offers before the promoter adds or drops any.

    The clicked message is a pivot into its session, not the session's first
    message. A conversation still going is taken up to now. Deleted messages
    are left out, since nobody could see them on the post. Returns None if the
    message isn't in this room.
    """
    pivot = await db.get(Message, message_id)
    if pivot is None or pivot.room_id != room_id or pivot.thread_post_id is not None:
        return None

    threshold = await room_gap_threshold(db, room_id, cfg)
    # Look back far enough to find the session's opening even in a slow room.
    lookback = pivot.created_at - timedelta(seconds=threshold * 20)
    rows = await window_rows(db, room_id, lookback)

    started_at = sess.session_start(rows, pivot.created_at, threshold) or pivot.created_at
    ends_at = sess.session_end(rows, started_at, threshold)
    stmt = select(Message.id).where(
        Message.room_id == room_id,
        Message.deleted_at.is_(None),
        Message.created_at >= started_at,
        in_channel(),
    )
    if ends_at is not None:
        stmt = stmt.where(Message.created_at <= ends_at)
    ids = (await db.execute(stmt.order_by(Message.created_at).limit(MAX_PROMOTED))).scalars().all()
    return list(ids) or [pivot.id]


# How many channel messages the promote dialog offers on either side of the
# suggested conversation, so a promoter can widen it by a few lines without
# leaving the dialog.
AROUND = 10


async def candidates(db: AsyncSession, room_id: uuid.UUID, ids: list) -> list:
    """The messages a promoter chooses from, oldest first: the suggested ones,
    whatever else was said between them, and AROUND more channel messages
    before and after."""
    if not ids:
        return []
    bounds = (
        await db.execute(
            select(func.min(Message.created_at), func.max(Message.created_at)).where(
                Message.id.in_(ids)
            )
        )
    ).one()
    first, last = bounds
    live = (Message.room_id == room_id, Message.deleted_at.is_(None), in_channel())
    before = (
        await db.execute(
            select(Message).where(*live, Message.created_at < first)
            .order_by(Message.created_at.desc()).limit(AROUND)
        )
    ).scalars().all()
    within = (
        await db.execute(
            select(Message).where(*live, Message.created_at >= first, Message.created_at <= last)
            .order_by(Message.created_at).limit(MAX_PROMOTED)
        )
    ).scalars().all()
    after = (
        await db.execute(
            select(Message).where(*live, Message.created_at > last)
            .order_by(Message.created_at).limit(AROUND)
        )
    ).scalars().all()
    return [*reversed(before), *within, *after]


async def suggest_promotion(
    db: AsyncSession, room_id: uuid.UUID, message_id: uuid.UUID, cfg=None
) -> dict | None:
    """Propose the conversation around `message_id`, so the promote dialog opens
    with the exchange already chosen instead of making someone tick through
    forty messages."""
    ids = await session_messages(db, room_id, message_id, cfg)
    if ids is None:
        return None
    anchor_id = await pick_anchor(db, ids, cfg)
    message_count, participants = (await counts(db, {None: ids})).get(None, (0, 0))
    return {
        "message_ids": [str(i) for i in ids],
        "anchor_message_id": str(anchor_id) if anchor_id else None,
        "message_count": message_count,
        "participants": participants,
    }


async def promoted_ids(db: AsyncSession, post_ids) -> dict:
    """{post_id: [message_id, …]} for a batch of promotions, oldest message first."""
    if not post_ids:
        return {}
    rows = (
        await db.execute(
            select(PromotedMessage.post_id, Message.id)
            .join(Message, Message.id == PromotedMessage.message_id)
            .where(PromotedMessage.post_id.in_(list(post_ids)))
            .order_by(Message.created_at)
        )
    ).all()
    out: dict = {}
    for post_id, message_id in rows:
        out.setdefault(post_id, []).append(message_id)
    return out


async def reply_counts(db: AsyncSession, post_ids) -> dict:
    """{post_id: live reply count} for a batch of posts."""
    if not post_ids:
        return {}
    rows = await db.execute(
        select(Message.thread_post_id, func.count(Message.id))
        .where(Message.thread_post_id.in_(list(post_ids)), Message.deleted_at.is_(None))
        .group_by(Message.thread_post_id)
    )
    return dict(rows.all())


async def promoted_in(db: AsyncSession, message_ids) -> dict:
    """{message_id: [{post_id, reply_count}, …]} for a page of channel messages:
    the live posts each was promoted into, oldest post first. What lets the
    channel show that a stretch of it became a post, and where its replies went.
    Two queries however long the page."""
    if not message_ids:
        return {}
    rows = (
        await db.execute(
            select(PromotedMessage.message_id, PromotedMessage.post_id)
            .join(Post, Post.id == PromotedMessage.post_id)
            .where(PromotedMessage.message_id.in_(list(message_ids)), Post.deleted_at.is_(None))
            .order_by(Post.created_at)
        )
    ).all()
    replies = await reply_counts(db, {post_id for _m, post_id in rows})
    out: dict = {}
    for message_id, post_id in rows:
        out.setdefault(message_id, []).append(
            {"post_id": str(post_id), "reply_count": replies.get(post_id, 0)}
        )
    return out


async def counts(db: AsyncSession, sets: dict) -> dict:
    """{key: (message_count, participant_count)} for each set of message ids,
    in one round trip, since a feed page asks this of every promotion on it.
    Deleted messages don't count."""
    every = {m for ids in sets.values() for m in ids}
    if not every:
        return {}
    rows = (
        await db.execute(
            select(Message.id, Message.author_id).where(
                Message.id.in_(every), Message.deleted_at.is_(None)
            )
        )
    ).all()
    author_of = dict(rows)
    out = {}
    for key, ids in sets.items():
        live = [author_of[m] for m in ids if m in author_of]
        out[key] = (len(live), len(set(live)))
    return out


async def speakers(
    db: AsyncSession, message_ids, exclude_id: uuid.UUID | None = None
) -> list[uuid.UUID]:
    """Who spoke in a set of messages, each person once, however much they said."""
    if not message_ids:
        return []
    stmt = (
        select(Message.author_id)
        .where(Message.id.in_(list(message_ids)), Message.deleted_at.is_(None))
        .distinct()
    )
    if exclude_id is not None:
        stmt = stmt.where(Message.author_id != exclude_id)
    return list((await db.execute(stmt)).scalars().all())


async def pick_anchor(db: AsyncSession, message_ids, cfg=None) -> uuid.UUID | None:
    """The message that best represents a conversation: the card's headline
    quote, and the target for reactions made from the stream."""
    if not message_ids:
        return None
    rows = (
        await db.execute(
            select(Message.id, Message.created_at).where(
                Message.id.in_(list(message_ids)), Message.deleted_at.is_(None)
            )
        )
    ).all()
    if not rows:
        return None
    ids = [r[0] for r in rows]

    # Replies landing on each message, and how many distinct people sent them.
    reply_rows = (
        await db.execute(
            select(
                Message.reply_to_id,
                func.count(Message.id),
                func.count(func.distinct(Message.author_id)),
            )
            .where(Message.reply_to_id.in_(ids), Message.deleted_at.is_(None))
            .group_by(Message.reply_to_id)
        )
    ).all()
    replies = {r[0]: (int(r[1]), int(r[2])) for r in reply_rows}

    reaction_rows = (
        await db.execute(
            select(Reaction.target_id, func.count(Reaction.id))
            .where(Reaction.target_type == "message", Reaction.target_id.in_(ids))
            .group_by(Reaction.target_id)
        )
    ).all()
    reactions = {r[0]: int(r[1]) for r in reaction_rows}

    candidates = [
        (
            str(mid),
            replies.get(mid, (0, 0))[0],
            replies.get(mid, (0, 0))[1],
            reactions.get(mid, 0),
            created_at,
        )
        for mid, created_at in rows
    ]
    chosen = sess.pick_anchor(candidates, **_anchor_tuning(cfg))
    return uuid.UUID(chosen) if chosen else None


async def transcript(
    db: AsyncSession, message_ids, limit: int
) -> list[tuple[Message, User | None]]:
    """The promoted messages with their authors, oldest first."""
    if not message_ids:
        return []
    stmt = (
        select(Message, User)
        .outerjoin(User, User.id == Message.author_id)
        .where(Message.id.in_(list(message_ids)))
        .order_by(Message.created_at)
        .limit(limit)
    )
    return [(m, u) for m, u in (await db.execute(stmt)).all()]


async def can_read_room(db: AsyncSession, room_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Promotion authorization: you can only name a slice of a conversation you
    are actually in (an instance can have several admins)."""
    return (
        await db.scalar(
            select(RoomMember.id).where(
                RoomMember.room_id == room_id, RoomMember.user_id == user_id
            )
        )
    ) is not None


def room_label(room: Room | None, dm_name: str | None) -> str:
    """Origin label — the channel a thread landed from. A DM has no name of its
    own, so it borrows the other person's. Takes already-loaded rows because a
    feed page labels every card and must not pay a query each time."""
    if room is None:
        return "unknown"
    if room.kind == "standing":
        return room.name or "room"
    return dm_name or "Direct message"


async def room_context(
    db: AsyncSession, room_ids: set[uuid.UUID], viewer_id: uuid.UUID
) -> tuple[dict, set, dict]:
    """Everything a page of cards needs to label + gate its origins, in three
    queries total rather than three per card: `(rooms_by_id, room_ids_the_viewer
    is_in, dm_counterpart_name_by_room)`."""
    if not room_ids:
        return {}, set(), {}

    rooms = {
        r.id: r
        for r in (await db.execute(select(Room).where(Room.id.in_(room_ids)))).scalars().all()
    }
    member_of = set(
        (
            await db.execute(
                select(RoomMember.room_id).where(
                    RoomMember.room_id.in_(room_ids), RoomMember.user_id == viewer_id
                )
            )
        )
        .scalars()
        .all()
    )

    dm_ids = [rid for rid, r in rooms.items() if r.kind != "standing"]
    dm_names: dict = {}
    if dm_ids:
        rows = (
            await db.execute(
                select(RoomMember.room_id, User.display_name)
                .join(User, User.id == RoomMember.user_id)
                .where(RoomMember.room_id.in_(dm_ids), RoomMember.user_id != viewer_id)
            )
        ).all()
        for rid, name in rows:
            dm_names.setdefault(rid, name)

    return rooms, member_of, dm_names


async def announce_promotion(db: AsyncSession, post_id, *, live: bool) -> None:
    """Tell the post's source channel that it was taken down or put back.

    The channel marks a promoted message with a link to its post. Without this
    frame a removed post keeps its link until the channel reloads, and a
    restored one stays unmarked. Call it before deleting a post outright: its
    promotion rows go with it. Delivered when `db` commits.
    """
    room_id = await db.scalar(select(PostPromotion.room_id).where(PostPromotion.post_id == post_id))
    if room_id is None:
        return
    message_ids = (
        await db.execute(select(PromotedMessage.message_id).where(PromotedMessage.post_id == post_id))
    ).scalars().all()
    frame = {
        "type": "messages_promoted" if live else "messages_unpromoted",
        "room_id": str(room_id),
        "post_id": str(post_id),
        "message_ids": [str(m) for m in message_ids],
    }
    if live:
        # A restored post may already have replies, unlike a new one.
        frame["reply_count"] = (await reply_counts(db, [post_id])).get(post_id, 0)
    await publish_room(db, room_id, frame)
