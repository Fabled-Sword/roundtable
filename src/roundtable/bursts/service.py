"""Read side of burst detection: rank a viewer's missed conversations.

The job (`engagement/bursts.py`) decides which stretches of chat were lively —
that is the same for everyone. This module answers the half that is different
for everyone: which of them are worth YOUR attention, given what you already
read and what you actually engage with. The blending math is pure and lives in
`engagement/missed.py`; everything here loads rows for it.

Every query is scoped to rooms the viewer is actually in — a burst is
a window onto a conversation, so seeing one must require membership exactly as
reading the room does.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from roundtable.notifications.levels import NONE
from roundtable.conversations import service as convo_service
from roundtable.chat.serialize import serialize_message
from roundtable.engagement import missed as missed_math
from roundtable.models.chat import Message, RoomMember, in_channel
from roundtable.models.chat_burst import ChatBurst
from roundtable.models.content_score import ContentScore
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion, PromotedMessage
from roundtable.models.reaction import Reaction
from roundtable.models.tag import PostTag
from roundtable.models.user import User

# How much of the exchange rides along on a card. Enough to see what it was
# about at a glance — which is the entire complaint this feature answers —
# without a single burst swallowing the view.
PREVIEW_LIMIT = 4
# Bursts considered before ranking. Ranking is per-viewer and done in Python, so
# this bounds the work; well above any realistic week of chat in a community of
# this size.
CANDIDATE_LIMIT = 300
# How far back affinity looks. Long enough to know someone's habits, short
# enough that last winter's obsession doesn't define this week's feed.
AFFINITY_DAYS = 45


async def viewer_rooms(db, viewer_id: uuid.UUID) -> dict:
    """`room_id -> last_read_at` for every room the viewer is in and hasn't
    silenced. A catch-up card is "here is what you missed", which is exactly
    what `none` declined, so those rooms are excluded outright rather than
    merely down-weighted. `mentions` is NOT excluded: it means "don't interrupt
    me", not "don't ever show me what happened"."""
    rows = (
        await db.execute(
            select(RoomMember.room_id, RoomMember.last_read_at).where(
                RoomMember.user_id == viewer_id, RoomMember.notify_level != NONE
            )
        )
    ).all()
    return {rid: last_read for rid, last_read in rows}


async def _promoted_ranges(db, room_ids, since: datetime) -> dict:
    """The span each promotion covers, per room, to hide bursts a person has
    already named. A promotion holds chosen messages, so its span runs from the
    first of them to the last.

    Derived rather than stored as a flag on the burst: a promotion can be
    deleted, and that would leave a cached flag lying. Restricted to promotions
    that could still overlap the burst window.
    """
    if not room_ids:
        return {}
    first_at = func.min(Message.created_at)
    last_at = func.max(Message.created_at)
    rows = (
        await db.execute(
            select(PostPromotion.room_id, first_at, last_at)
            .join(Post, Post.id == PostPromotion.post_id)
            .join(PromotedMessage, PromotedMessage.post_id == PostPromotion.post_id)
            .join(Message, Message.id == PromotedMessage.message_id)
            .where(PostPromotion.room_id.in_(room_ids), Post.deleted_at.is_(None))
            .group_by(PostPromotion.post_id, PostPromotion.room_id)
            .having(last_at >= since)
        )
    ).all()
    out: dict = defaultdict(list)
    for room_id, started_at, ends_at in rows:
        out[room_id].append((started_at, ends_at))
    return out


def _already_promoted(burst: ChatBurst, ranges: list, now: datetime) -> bool:
    """True when a promotion already overlaps this stretch. A burst still going
    reads as running to now."""
    b_start = burst.started_at
    b_end = burst.ends_at or now
    return any(b_start <= c_end and b_end >= c_start for c_start, c_end in ranges)


async def _room_affinity(db, viewer_id: uuid.UUID, since: datetime) -> dict:
    """How much the viewer talks in each room, as a share of their busiest.

    Own messages, not reads: talking is the honest signal of caring about a
    room, and it's the one thing a lurker and a regular both express the same
    way — relative to themselves.
    """
    rows = (
        await db.execute(
            select(Message.room_id, func.count(Message.id))
            .where(
                Message.author_id == viewer_id,
                Message.created_at >= since,
                Message.deleted_at.is_(None),
                in_channel(),
            )
            .group_by(Message.room_id)
        )
    ).all()
    return {room_id: int(count) for room_id, count in rows}


async def _tag_affinity(db, viewer_id: uuid.UUID, room_ids, since: datetime) -> dict:
    """Per-room affinity inherited from the PURPOSE labels the viewer engages with.

    Bursts carry no labels of their own — nobody has named them yet, which is
    the point. But promotions from a room do, so a room inherits a profile from
    what has previously come out of it: react to #music threads often enough and
    the room those threads keep coming from rises for you. This is the piece
    that makes the view personal rather than merely chronological, and it only
    works because S3 put labels on every thread.
    """
    if not room_ids:
        return {}

    # Labels the viewer reacts to, weighted by how often.
    weight_by_tag: dict = defaultdict(float)
    for tag_id, count in (
        await db.execute(
            select(PostTag.tag_id, func.count(Reaction.id))
            .join(Reaction, (Reaction.target_id == PostTag.post_id))
            .where(
                Reaction.target_type == "post",
                Reaction.user_id == viewer_id,
                Reaction.created_at >= since,
            )
            .group_by(PostTag.tag_id)
        )
    ).all():
        weight_by_tag[tag_id] += float(count)
    if not weight_by_tag:
        return {}

    # Labels that promotions from each room have historically carried.
    room_tags: dict = defaultdict(set)
    for room_id, tag_id in (
        await db.execute(
            select(PostPromotion.room_id, PostTag.tag_id)
            .join(PostTag, PostTag.post_id == PostPromotion.post_id)
            .where(PostPromotion.room_id.in_(room_ids))
        )
    ).all():
        room_tags[room_id].add(tag_id)

    return {
        room_id: sum(weight_by_tag.get(t, 0.0) for t in tags)
        for room_id, tags in room_tags.items()
    }


async def ranked_bursts(db, viewer_id: uuid.UUID, cfg, limit: int) -> list[dict]:
    """The catch-up view: lively conversations, ordered by how much of each the
    viewer missed and how much they tend to care about where it happened."""
    now = datetime.now(timezone.utc)
    rooms = await viewer_rooms(db, viewer_id)
    if not rooms:
        return []

    since = now - timedelta(days=cfg.burst_window_days)
    candidates = (
        await db.execute(
            select(ChatBurst, ContentScore.hot_score)
            .outerjoin(
                ContentScore,
                (ContentScore.target_type == "chat_burst")
                & (ContentScore.target_id == ChatBurst.id),
            )
            .where(ChatBurst.room_id.in_(list(rooms)), ChatBurst.started_at >= since)
            .order_by(ChatBurst.started_at.desc())
            .limit(CANDIDATE_LIMIT)
        )
    ).all()
    if not candidates:
        return []

    promoted = await _promoted_ranges(db, list(rooms), since)
    affinity_since = now - timedelta(days=AFFINITY_DAYS)
    room_counts = await _room_affinity(db, viewer_id, affinity_since)
    tag_counts = await _tag_affinity(db, viewer_id, list(rooms), affinity_since)

    scored = []
    for burst, hot in candidates:
        if _already_promoted(burst, promoted.get(burst.room_id, []), now):
            continue
        missed = missed_math.missed_fraction(
            burst.started_at, burst.ends_at, rooms.get(burst.room_id), now
        )
        score = missed_math.rank_score(
            float(hot or 0.0),
            burst.liveliness,
            missed,
            missed_math.affinity(room_counts, burst.room_id),
            missed_math.affinity(tag_counts, burst.room_id),
            w_hot=cfg.rank_weight_hot,
            w_liveliness=cfg.rank_weight_liveliness,
            w_room=cfg.rank_weight_room_affinity,
            w_tag=cfg.rank_weight_tag_affinity,
            floor=cfg.missed_floor,
        )
        scored.append((score, missed, burst))

    # Newest first among equals, so a tie never reads as arbitrary.
    scored.sort(key=lambda s: (s[0], s[2].started_at), reverse=True)
    return await serialize_bursts(db, [(b, m) for _s, m, b in scored[:limit]], viewer_id, now)


async def top_nomination(db, viewer_id: uuid.UUID, room_id: uuid.UUID, cfg) -> dict | None:
    """The one burst in this room worth nudging someone about, or None.

    Held to a higher bar than the catch-up view (`nominate_min_liveliness`):
    this interrupts someone who is already reading the room, so it has to earn
    the interruption. The engine only nominates — a human still titles it.
    """
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=cfg.burst_window_days)
    rows = (
        await db.execute(
            select(ChatBurst)
            .where(
                ChatBurst.room_id == room_id,
                ChatBurst.started_at >= since,
                ChatBurst.liveliness >= cfg.nominate_min_liveliness,
            )
            .order_by(ChatBurst.liveliness.desc())
            .limit(20)
        )
    ).scalars().all()
    if not rows:
        return None

    promoted = (await _promoted_ranges(db, [room_id], since)).get(room_id, [])
    for burst in rows:
        if _already_promoted(burst, promoted, now):
            continue
        items = await serialize_bursts(db, [(burst, 1.0)], viewer_id, now)
        return items[0] if items else None
    return None


async def serialize_bursts(db, pairs: list, viewer_id: uuid.UUID, now: datetime) -> list[dict]:
    """Card payloads for a page of bursts, with the page-wide lookups (room
    labels, anchors, transcripts) batched the way promotion cards batch theirs."""
    if not pairs:
        return []
    bursts = [b for b, _m in pairs]
    rooms, member_of, dm_names = await convo_service.room_context(
        db, {b.room_id for b in bursts}, viewer_id
    )

    anchor_ids = {b.anchor_message_id for b in bursts if b.anchor_message_id}
    anchors: dict = {}
    if anchor_ids:
        anchors = {
            m.id: (m, u)
            for m, u in (
                await db.execute(
                    select(Message, User)
                    .outerjoin(User, User.id == Message.author_id)
                    .where(Message.id.in_(anchor_ids))
                )
            ).all()
        }

    items = []
    for burst, missed in pairs:
        anchor, anchor_author = anchors.get(burst.anchor_message_id, (None, None))
        preview = await _preview(db, burst)
        items.append(
            {
                "id": str(burst.id),
                "room_id": str(burst.room_id),
                # Origin label — which channel this is happening in.
                "room_label": convo_service.room_label(
                    rooms.get(burst.room_id), dm_names.get(burst.room_id)
                ),
                "started_at": burst.started_at.isoformat(),
                "ends_at": burst.ends_at.isoformat() if burst.ends_at else None,
                "live": burst.ends_at is None,
                "message_count": burst.message_count,
                "participants": burst.participants,
                "anchor_message_id": (
                    str(burst.anchor_message_id) if burst.anchor_message_id else None
                ),
                "anchor": (
                    serialize_message(anchor, anchor_author)
                    if anchor is not None and anchor.deleted_at is None
                    else None
                ),
                "preview": [serialize_message(m, u) for m, u in preview if m.deleted_at is None],
                # Shown verbatim on the card: a ranked view that can't say why it
                # picked something is the thing people distrust about feeds.
                "why": missed_math.why(missed, burst.participants, burst.message_count),
                "can_open": burst.room_id in member_of,
            }
        )
    return items


async def _preview(db, burst: ChatBurst) -> list:
    """The opening of the exchange, oldest first, with authors."""
    stmt = select(Message, User).outerjoin(User, User.id == Message.author_id).where(
        Message.room_id == burst.room_id, Message.created_at >= burst.started_at, in_channel()
    )
    if burst.ends_at is not None:
        stmt = stmt.where(Message.created_at <= burst.ends_at)
    return (await db.execute(stmt.order_by(Message.created_at).limit(PREVIEW_LIMIT))).all()
