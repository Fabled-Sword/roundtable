"""Burst detection — the engine's pass over chat.

Promotions answer "a person named this stretch of conversation." Bursts answer the
question nobody has time to ask: "which stretches were worth naming?" The job
walks each room's recent history, segments it into sessions with the SAME tested
windowing promotions use (`conversations/session.py`), scores each one, and keeps the
ones that were genuinely lively.

Two things come out of that, and they are the whole point of the slice:
- a ranked **catch-up** view — lively conversations weighted by how much of them
  you personally missed (`engagement/missed.py`);
- in-room **auto-nomination** — "this got lively, promote it?" The engine only
  ever nominates; a human still titles and promotes it. Nothing here writes a
  post.

Following the rest of the engine (see `jobs.py`), this loads rows per room and
computes in Python rather than in windowed SQL: the community is small, and the
math is already written and unit-tested in pure form.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.conversations import session as sess
from roundtable.engagement import scoring
from roundtable.models.chat import Message, in_channel
from roundtable.models.chat_burst import ChatBurst
from roundtable.models.content_score import ContentScore
from roundtable.models.reaction import Reaction

# Ceiling on how much of one room's history a single pass considers. A firehose
# channel over a week could otherwise pull tens of thousands of rows into memory
# for a job whose output is a handful of bursts. The most RECENT messages are
# kept — an older burst has already decayed past mattering.
MAX_WINDOW_MESSAGES = 5000


def _threshold_kwargs(cfg) -> dict:
    return {
        "min_gap": cfg.gap_min_seconds,
        "max_gap": cfg.gap_max_seconds,
        "tempo_multiple": cfg.session_gap_tempo_multiple,
    }


async def detect_bursts(db, now: datetime, cfg, pulse_norm: dict) -> None:
    """Refresh `chat_bursts` + their `content_scores` rows for every active room.

    `pulse_norm` is the member pass's output, threaded in so a burst's resonance
    is weighted by WHO engaged exactly as a post's is — same currency, same
    engager weighting, only a faster clock.
    """
    since = now - timedelta(days=cfg.burst_window_days)

    # Bursts are pure derivation, so anything that has fallen out of the window
    # is regenerable and just costs storage. Drop the score rows first — they
    # have no FK to lean on (polymorphic target, by design).
    stale = (
        await db.execute(select(ChatBurst.id).where(ChatBurst.started_at < since))
    ).scalars().all()
    if stale:
        await db.execute(
            delete(ContentScore).where(
                ContentScore.target_type == "chat_burst", ContentScore.target_id.in_(stale)
            )
        )
        await db.execute(delete(ChatBurst).where(ChatBurst.id.in_(stale)))

    room_ids = (
        await db.execute(
            select(Message.room_id).where(Message.created_at >= since, in_channel()).distinct()
        )
    ).scalars().all()

    for room_id in room_ids:
        await _detect_room(db, room_id, since, now, cfg, pulse_norm)

    await db.commit()


async def _detect_room(
    db, room_id: uuid.UUID, since: datetime, now: datetime, cfg, pulse_norm: dict
) -> None:
    rows = (
        await db.execute(
            select(
                Message.id,
                Message.created_at,
                Message.author_id,
                Message.reply_to_id,
                Message.deleted_at,
            )
            .where(Message.room_id == room_id, Message.created_at >= since, in_channel())
            .order_by(Message.created_at.desc())
            .limit(MAX_WINDOW_MESSAGES)
        )
    ).all()
    if len(rows) < 2:
        return
    rows = sorted(rows, key=lambda r: r.created_at)

    author_of = {r.id: r.author_id for r in rows}
    # Soft-deleted messages stay in the WINDOWING (they still prove the room was
    # busy; dropping them would invent silence that never happened) but are left
    # out of the counts a card shows. Same split promotions make.
    triples = [(r.created_at, str(r.id), str(r.reply_to_id) if r.reply_to_id else None) for r in rows]
    threshold = sess.gap_threshold([r.created_at for r in rows], **_threshold_kwargs(cfg))

    reactions_by_message: dict = defaultdict(list)
    for target_id, user_id, created_at in (
        await db.execute(
            select(Reaction.target_id, Reaction.user_id, Reaction.created_at).where(
                Reaction.target_type == "message", Reaction.target_id.in_([r.id for r in rows])
            )
        )
    ).all():
        reactions_by_message[target_id].append((created_at, user_id))

    for started_at, ends_at in sess.segment_sessions(triples, threshold):
        window = [
            r
            for r in rows
            if r.created_at >= started_at and (ends_at is None or r.created_at <= ends_at)
        ]
        live = [r for r in window if r.deleted_at is None]
        if not live:
            continue

        in_window = {r.id for r in window}
        participants = len({r.author_id for r in live})
        # A reply that lands inside the same stretch is what makes it a
        # conversation rather than parallel monologues.
        reply_links = sum(1 for r in live if r.reply_to_id in in_window)
        reaction_count = sum(len(reactions_by_message.get(r.id, ())) for r in live)

        liveliness = sess.session_score(
            participants,
            reply_links,
            reaction_count,
            len(live),
            w_participant=cfg.session_weight_participant,
            w_reply_link=cfg.session_weight_reply_link,
            w_reaction=cfg.session_weight_reaction,
            w_message=cfg.session_weight_message,
        )
        if liveliness < cfg.burst_min_liveliness:
            continue

        anchor_id = _pick_anchor(live, in_window, reactions_by_message, cfg)
        burst_id = await _upsert_burst(
            db, room_id, started_at, ends_at, anchor_id, len(live), participants, liveliness
        )
        hot = _burst_hot(live, in_window, author_of, reactions_by_message, now, cfg, pulse_norm)
        await _upsert_score(db, burst_id, hot, now)


def _pick_anchor(live, in_window: set, reactions_by_message: dict, cfg) -> uuid.UUID | None:
    """The message that best represents the stretch — headline quote on the card,
    and the pivot handed to the promote dialog if someone acts on the nomination."""
    replies: dict = defaultdict(list)
    for r in live:
        if r.reply_to_id in in_window:
            replies[r.reply_to_id].append(r.author_id)

    candidates = [
        (
            str(r.id),
            len(replies.get(r.id, ())),
            len(set(replies.get(r.id, ()))),
            len(reactions_by_message.get(r.id, ())),
            r.created_at,
        )
        for r in live
    ]
    chosen = sess.pick_anchor(
        candidates,
        w_reply=cfg.anchor_weight_reply,
        w_distinct=cfg.anchor_weight_distinct_replier,
        w_reaction=cfg.anchor_weight_reaction,
    )
    return uuid.UUID(chosen) if chosen else None


def _burst_hot(
    live, in_window: set, author_of: dict, reactions_by_message: dict, now, cfg, pulse_norm: dict
) -> float:
    """Resonance for a burst, on the same pulse-weighted currency posts use.

    Engagement here means OTHERS engaging: a reaction to your own message and a
    reply to yourself are both excluded, matching the anti-gaming stance the
    post pass takes in `jobs.py`.
    """
    events = []
    for r in live:
        for created_at, user_id in reactions_by_message.get(r.id, ()):
            if user_id != r.author_id:  # others engaging, not self-reaction
                events.append((created_at, user_id, False))
        target_author = author_of.get(r.reply_to_id) if r.reply_to_id in in_window else None
        if target_author is not None and target_author != r.author_id:
            events.append((r.created_at, r.author_id, True))

    hot, _last = scoring.hot_from_events(
        events,
        now,
        pulse_norm,
        w_reaction=cfg.weight_reaction,
        w_reply=cfg.weight_reply,
        factor_lo=cfg.engager_factor_min,
        factor_hi=cfg.engager_factor_max,
        # Chat's clock, not a pebble's: ~a day rather than ~a month.
        hot_halflife_days=cfg.burst_halflife_days,
    )
    return hot


async def _upsert_burst(
    db, room_id, started_at, ends_at, anchor_id, message_count, participants, liveliness
) -> uuid.UUID:
    """Insert or refresh the burst keyed on its (room, start) — the part of a
    session that stays fixed while it grows."""
    stmt = (
        pg_insert(ChatBurst)
        .values(
            id=uuid.uuid4(),
            room_id=room_id,
            started_at=started_at,
            ends_at=ends_at,
            anchor_message_id=anchor_id,
            message_count=message_count,
            participants=participants,
            liveliness=liveliness,
        )
        .on_conflict_do_update(
            constraint="uq_chat_bursts_slice",
            set_={
                "ends_at": ends_at,
                "anchor_message_id": anchor_id,
                "message_count": message_count,
                "participants": participants,
                "liveliness": liveliness,
            },
        )
        .returning(ChatBurst.id)
    )
    return (await db.execute(stmt)).scalar_one()


async def _upsert_score(db, burst_id: uuid.UUID, hot: float, now: datetime) -> None:
    stmt = pg_insert(ContentScore).values(
        target_type="chat_burst", target_id=burst_id, hot_score=hot
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["target_type", "target_id"],
            set_={"hot_score": hot, "updated_at": now},
        )
    )
