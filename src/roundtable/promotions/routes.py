"""Promotions: choose messages from a room's conversation and give them a
durable, titled home in the stream.

A promotion is a LENS, not a copy. It names which messages it holds, fixed when
promoted, and reads them live from `messages`, so an edit or a deletion in the
room shows on the post. Reacting from the stream lands on the anchor message
back in the room.

Replies live on the post: messages marked with `thread_post_id`, kept in the
source room but out of its channel (`models.chat.in_channel`).
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import func, select

from roundtable.auth.capabilities import has_capability
from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.conversations import service
from roundtable.chat.realtime import publish, publish_room
from roundtable.chat.serialize import reply_snapshot, serialize_message
from roundtable.content.revisions import record_revision
from roundtable.engagement.config import load_engagement_config
from roundtable.models import async_session
from roundtable.models.chat import Message, Room, in_channel
from roundtable.notifications.emit import notify_many
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion, PromotedMessage
from roundtable.models.user import User
from roundtable.users.loaders import load_users_by_ids
from roundtable.posts.aggregate import reaction_summaries
from roundtable.content.compose import build_body
from roundtable.polls.service import load_polls
from roundtable.posts.serialize import serialize_post
from roundtable.tags.service import normalize_tags, sync_post_tags, tags_for_posts

promotions_bp = Blueprint("promotions", __name__, url_prefix="/api/promotions")

TITLE_MAX = 140
# How much transcript rides along in a feed card. Enough to show the shape of
# the exchange; the full thing is one click away in the room.
PREVIEW_LIMIT = 8
# The newest replies a card shows under the promoted messages. Enough to see
# that people are answering and what they say; the post page has them all.
CARD_REPLIES = 3
# No-questions retitle window; after it, an edit sets edited_at (the marker).
EDIT_WINDOW = timedelta(minutes=5)


def _title_doc(title: str) -> dict:
    """The title IS the body: a promotion's substance is the transcript, which is
    read live rather than copied, so there is nothing else to store."""
    return {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": title}]}],
    }


@promotions_bp.route("/suggest", methods=["GET"])
@require_auth
async def suggest():
    """Propose the conversation around a message, so the promote dialog opens
    with the exchange already chosen rather than nothing."""
    user_id = current_user_id()
    try:
        room_id = uuid.UUID(str(request.args.get("room", "")))
        message_id = uuid.UUID(str(request.args.get("message", "")))
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_target"}), 400

    async with async_session() as db:
        if not await service.can_read_room(db, room_id, user_id):
            return jsonify({"error": "forbidden"}), 403
        cfg = await load_engagement_config(db)
        proposal = await service.suggest_promotion(db, room_id, message_id, cfg)
        if proposal is None:
            return jsonify({"error": "not_found"}), 404
        # The headline of what is being promoted, so the dialog can show it.
        anchor = (
            await db.get(Message, uuid.UUID(proposal["anchor_message_id"]))
            if proposal["anchor_message_id"]
            else None
        )
        anchor_author = await db.get(User, anchor.author_id) if anchor else None
        proposal["anchor"] = (
            serialize_message(anchor, anchor_author) if anchor and not anchor.deleted_at else None
        )
        # What the promoter picks from: the suggestion with a little of the
        # channel on either side. `message_ids` says which start out chosen.
        around = await service.candidates(
            db, room_id, [uuid.UUID(i) for i in proposal["message_ids"]]
        )
        authors = await load_users_by_ids(db, {m.author_id for m in around})
        quoted = await preview_replies(db, around)
        proposal["messages"] = [
            serialize_message(m, authors.get(m.author_id), None, quoted.get(m.id)) for m in around
        ]
    return jsonify(proposal), 200


@promotions_bp.route("", methods=["POST"])
@require_auth
async def create_promotion():
    """Turn chosen messages of a room into a post. `message_ids` is what the
    promoter kept of the suggestion, in any order; the set is fixed from here
    on. `anchor_message_id`, if given, must be one of them; otherwise the most
    answered and reacted-to message is picked."""
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}

    title = str(payload.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title_required"}), 400
    if len(title) > TITLE_MAX:
        return jsonify({"error": "title_too_long"}), 400

    try:
        room_id = uuid.UUID(str(payload.get("room_id")))
        raw_ids = payload.get("message_ids")
        if not isinstance(raw_ids, list):
            raise TypeError("message_ids")
        message_ids = list(dict.fromkeys(uuid.UUID(str(m)) for m in raw_ids))
        raw_anchor = payload.get("anchor_message_id")
        anchor_choice = uuid.UUID(str(raw_anchor)) if raw_anchor else None
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_target"}), 400
    if not message_ids:
        return jsonify({"error": "messages_required"}), 400
    if len(message_ids) > service.MAX_PROMOTED:
        return jsonify({"error": "too_many_messages"}), 400
    if anchor_choice is not None and anchor_choice not in message_ids:
        return jsonify({"error": "invalid_anchor"}), 400

    tags = normalize_tags(payload.get("tags"))
    # Reach past the source group into the whole community's stream. Only
    # meaningful for a channel that belongs to a group — a main-space channel's
    # promotion is community-wide already.
    is_announcement = bool(payload.get("is_announcement"))

    async with async_session() as db:
        if not await service.can_read_room(db, room_id, user_id):
            return jsonify({"error": "forbidden"}), 403

        # Every message must be a live one in THIS room: otherwise a promotion
        # could lift words out of a room the promoter was never in.
        found = await db.scalar(
            select(func.count(Message.id)).where(
                Message.id.in_(message_ids),
                Message.room_id == room_id,
                Message.deleted_at.is_(None),
                # A reply on a post already has its home; it is not promoted
                # again from the channel it was never shown in.
                in_channel(),
            )
        )
        if found != len(message_ids):
            return jsonify({"error": "not_found"}), 404
        cfg = await load_engagement_config(db)
        anchor_id = anchor_choice or await service.pick_anchor(db, message_ids, cfg)

        body_json = _title_doc(title)
        built = await build_body(db, body_json)

        # A promotion inherits the audience of the room it came from. Leaving
        # group_id NULL would mean "community post", so naming a stretch of a
        # private group's chat would have republished the transcript to
        # everyone. Promotions from a main-space standing room still
        # have no group, and stay community posts exactly as before.
        source_room = await db.get(Room, room_id)
        group_id = source_room.group_id if source_room else None

        # Reaching the whole community is an INSTANCE-wide act, so it takes
        # instance-level authority — not ownership of the group or the channel,
        # which anyone can hold by creating one.
        if is_announcement:
            if group_id is None:
                return jsonify({"error": "announcement_requires_group"}), 400
            if not await has_capability(db, user_id, "moderate_content"):
                return jsonify({"error": "announcement_requires_moderator"}), 403

        post = Post(
            author_id=user_id,
            group_id=group_id,
            body_json=body_json,
            body_html=built.body_html,
            is_announcement=is_announcement,
        )
        db.add(post)
        await db.flush()

        db.add(PostPromotion(post_id=post.id, room_id=room_id, anchor_message_id=anchor_id))
        db.add_all(PromotedMessage(post_id=post.id, message_id=m) for m in message_ids)
        await sync_post_tags(db, post.id, tags)
        await _notify_captured(db, post.id, message_ids, user_id)
        await db.commit()
        await db.refresh(post)

        result = await serialize_promotion_post(db, post, user_id, tags=tags)
        await publish(db, ["*"], {"type": "feed_post", "author_id": str(user_id)})
        # The channel marks the messages it promoted, so whoever has it open
        # sees the stretch become a post without reloading.
        await publish_room(db, room_id, {
            "type": "messages_promoted",
            "room_id": str(room_id),
            "post_id": str(post.id),
            "message_ids": [str(m) for m in message_ids],
        })
        await db.commit()

    return jsonify(result), 201


async def _notify_captured(db, post_id, message_ids, promoter_id) -> None:
    """Tell the people whose words were lifted into the stream.

    A promotion is the rare, deliberate act that says this conversation is worth
    a wider look — so being part of one is worth being told about, and unlike a
    reply it cannot happen by accident or in bulk.

    A reply notifies nobody: a reply is how you point at what you are answering
    in a cluttered channel, not how you address somebody. Being promoted is the
    notification instead.

    Rides the caller's transaction, like every other emit — a rollback takes the
    post and the telling together.
    """
    authors = await service.speakers(db, message_ids, exclude_id=promoter_id)
    if not authors:
        return
    # Points at the POST rather than at any one message: what happened is that a
    # STRETCH of conversation became a thread, and no single message is the
    # thing to land on.
    await notify_many(
        db, authors, kind="promoted", source_type="post", source_id=post_id, actor_id=promoter_id
    )


@promotions_bp.route("/<uuid:post_id>", methods=["PATCH"])
@require_auth
async def retitle(post_id):
    """Fix the title of your own promotion — the only editable thing it has.

    Its substance is the promoted messages, read live from the room, so there is
    no body to rewrite: a wrong message gets corrected in the room, where it lives.
    The title is the one part the promoter wrote themselves, so it is the one
    part they can take back. Labels ride along because they're the same act of
    describing.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}

    title = str(payload.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title_required"}), 400
    if len(title) > TITLE_MAX:
        return jsonify({"error": "title_too_long"}), 400

    async with async_session() as db:
        post = await db.get(Post, post_id)
        if post is None or post.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if str(post.author_id) != str(user_id):
            return jsonify({"error": "forbidden"}), 403
        # Scoped to promotions on purpose: this blueprint must not become a
        # back door for editing some other kind of post.
        promotion = await db.scalar(
            select(PostPromotion).where(PostPromotion.post_id == post.id)
        )
        if promotion is None:
            return jsonify({"error": "not_found"}), 404

        body_json = _title_doc(title)
        if post.body_json != body_json:
            await record_revision(
                db, "post", post.id, post.body_json, post.body_html, post.author_id
            )
        built = await build_body(db, body_json)
        post.body_json = body_json
        post.body_html = built.body_html
        now = datetime.now(timezone.utc)
        if now - post.created_at > EDIT_WINDOW:
            post.edited_at = now

        # Omitted key = leave labels alone; an empty list clears them.
        if "tags" in payload:
            await sync_post_tags(db, post.id, normalize_tags(payload.get("tags")))

        await db.commit()
        await db.refresh(post)
        tags = (await tags_for_posts(db, [post.id])).get(post.id, [])
        result = await serialize_promotion_post(db, post, user_id, tags=tags)
    return jsonify(result), 200


async def load_promotions(db, post_ids: list[uuid.UUID], viewer_id: uuid.UUID) -> dict:
    """Promotion blocks for a batch of posts, keyed by post id — the feed's entry
    point. Posts that aren't promotions simply don't appear in the result.

    Room labels, membership and anchors are prefetched for the whole page, so a
    page of promotions costs a few queries rather than several per card, and
    origin labels stay a cheap serialized field rather than a join per card.
    """
    if not post_ids:
        return {}
    caps = (
        await db.execute(select(PostPromotion).where(PostPromotion.post_id.in_(post_ids)))
    ).scalars().all()
    if not caps:
        return {}

    rooms, member_of, dm_names = await service.room_context(
        db, {c.room_id for c in caps}, viewer_id
    )
    held = await service.promoted_ids(db, [c.post_id for c in caps])
    tallies = await service.counts(db, held)
    reply_counts, latest = await _card_replies(db, [c.post_id for c in caps], viewer_id)

    anchor_ids = {c.anchor_message_id for c in caps if c.anchor_message_id}
    anchors: dict = {}
    if anchor_ids:
        rows = (
            await db.execute(
                select(Message, User)
                .outerjoin(User, User.id == Message.author_id)
                .where(Message.id.in_(anchor_ids))
            )
        ).all()
        # The card's reaction bar targets the anchor, so it needs the anchor's
        # real reactions — without these it renders empty however many the
        # message has in the room, and reacting from the stream looks like it
        # did nothing.
        summaries = await reaction_summaries(
            db, list(anchor_ids), viewer_id, target_type="message"
        )
        anchors = {m.id: (m, u, summaries.get(m.id, [])) for m, u in rows}

    page = _Page(rooms, member_of, dm_names, anchors, held, tallies, reply_counts, latest)
    return {cap.post_id: await _promotion_block(db, cap, page, viewer_id) for cap in caps}


@dataclass
class _Page:
    """What `load_promotions` prefetched for a whole page of cards."""

    rooms: dict
    member_of: set
    dm_names: dict
    anchors: dict
    held: dict
    tallies: dict
    reply_counts: dict
    latest: dict


async def _card_replies(db, post_ids: list, viewer_id) -> tuple[dict, dict]:
    """({post_id: reply count}, {post_id: [newest replies, oldest first]}) for a
    page of cards, in four queries however many cards there are."""
    if not post_ids:
        return {}, {}
    live = (Message.thread_post_id.in_(post_ids), Message.deleted_at.is_(None))
    counts = await service.reply_counts(db, post_ids)
    newest = (
        select(
            Message.id,
            func.row_number()
            .over(partition_by=Message.thread_post_id, order_by=Message.created_at.desc())
            .label("n"),
        )
        .where(*live)
        .subquery()
    )
    rows = (
        await db.execute(
            select(Message, User)
            .join(newest, newest.c.id == Message.id)
            .outerjoin(User, User.id == Message.author_id)
            .where(newest.c.n <= CARD_REPLIES)
            .order_by(Message.created_at)
        )
    ).all()
    messages = [m for m, _u in rows]
    reactions = await reaction_summaries(
        db, [m.id for m in messages], viewer_id, target_type="message"
    )
    quoted = await preview_replies(db, messages)
    latest: dict = {}
    for m, u in rows:
        latest.setdefault(m.thread_post_id, []).append(
            serialize_message(m, u, reactions.get(m.id, []), quoted.get(m.id))
        )
    return counts, latest


async def preview_replies(db, rows: list[Message]) -> dict:
    """{message.id: reply_to snapshot} for the previewed messages that answer
    another one. Batched in two queries for the whole card — the same reason
    chat's own reply map is batched, since a feed renders many of these."""
    parent_ids = {m.reply_to_id for m in rows if m.reply_to_id is not None}
    if not parent_ids:
        return {}
    parents = {
        p.id: p
        for p in (
            await db.execute(select(Message).where(Message.id.in_(parent_ids)))
        ).scalars().all()
    }
    authors = await load_users_by_ids(db, {p.author_id for p in parents.values()})
    out = {}
    for m in rows:
        parent = parents.get(m.reply_to_id) if m.reply_to_id is not None else None
        if parent is not None:
            out[m.id] = reply_snapshot(parent, authors.get(parent.author_id))
    return out


async def _promotion_block(db, cap: PostPromotion, page: _Page, viewer_id) -> dict:
    """The card payload: where it came from, who was in it, the anchor, and a
    preview of the exchange. Page-wide lookups arrive prefetched."""
    held = page.held.get(cap.post_id, [])
    rows = await service.transcript(db, held, PREVIEW_LIMIT)
    message_count, participants = page.tallies.get(cap.post_id, (0, 0))

    anchor, anchor_author, anchor_reactions = page.anchors.get(
        cap.anchor_message_id, (None, None, [])
    )
    # A poll asked inside the promoted messages is the substance of them.
    # Without this it serializes as a bare line and the card looks empty.
    live_rows = [m for m, _u in rows if m.deleted_at is None]
    poll_ids = [m.id for m in live_rows]
    if cap.anchor_message_id:
        poll_ids.append(cap.anchor_message_id)
    polls = await load_polls(db, poll_ids, viewer_id)
    # What each previewed message is answering. Without this a reply reads as
    # just the next thing said, which is the wrong shape for the exchange —
    # replies are most of what a promoted stretch collects.
    replies = await preview_replies(db, live_rows)

    return {
        "room_id": str(cap.room_id),
        # Origin label — which channel this landed from (the provenance axis).
        "room_label": service.room_label(
            page.rooms.get(cap.room_id), page.dm_names.get(cap.room_id)
        ),
        "message_ids": [str(m) for m in held],
        "message_count": message_count,
        "participants": participants,
        # Reactions from the stream target THIS message, so they land in the
        # conversation rather than beside it.
        "anchor_message_id": str(cap.anchor_message_id) if cap.anchor_message_id else None,
        "anchor": (
            serialize_message(
                anchor, anchor_author, anchor_reactions, None, None, polls.get(anchor.id)
            )
            if anchor is not None and anchor.deleted_at is None
            else None
        ),
        "preview": [
            serialize_message(m, u, None, replies.get(m.id), None, polls.get(m.id))
            for m, u in rows
            if m.deleted_at is None
        ],
        # Whether the viewer can open the room behind the card.
        "can_open": cap.room_id in page.member_of,
        # Replies live on the post. Answering is for members of the room it
        # came from, the people it was promoted out of; anyone who can read the
        # post reads them.
        "reply_count": page.reply_counts.get(cap.post_id, 0),
        "replies": page.latest.get(cap.post_id, []),
        "can_reply": cap.room_id in page.member_of,
    }


def origin_of(promotion: dict | None) -> dict | None:
    """The origin axis for a stream card, derived from the promotion block so it
    costs nothing extra. None means authored directly rather than landing from
    a channel."""
    if not promotion:
        return None
    return {"room_id": promotion["room_id"], "label": promotion["room_label"]}


async def serialize_promotion_post(db, post: Post, viewer_id: uuid.UUID, *, tags=None) -> dict:
    author = await db.get(User, post.author_id)
    blocks = await load_promotions(db, [post.id], viewer_id)
    block = blocks.get(post.id)
    # Everything past `author` is keyword-only. A freshly promoted post has no
    # reactions yet, so the default empty list is the honest answer.
    return serialize_post(
        post, author, tags=tags or [], promotion=block, origin=origin_of(block)
    )
