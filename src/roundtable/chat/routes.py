import html
import re
import uuid
from datetime import datetime, timedelta, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import and_, func, or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError

from roundtable.auth.capabilities import has_capability
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.chat import alerts
from roundtable.chat.membership import add_listed_members, notifiable_members
from roundtable.chat.ordering import next_position
from roundtable.jobs import queue as jobs
from roundtable.media.gallery import collect_shared
from roundtable.models import async_session
from roundtable.models.chat import Message, Room, RoomMember, in_channel
from roundtable.models.group import Group
from roundtable.models.mention import Mention
from roundtable.notifications.emit import notify
from roundtable.notifications.levels import LEVELS
from roundtable.models.poll import Poll, PollOption
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion, PromotedMessage
from roundtable.conversations.service import promoted_in, reply_counts
from roundtable.models.user import User
from roundtable.posts.aggregate import reaction_summaries
from roundtable.content.bodies import validate_doc_body
from roundtable.content.cursor import decode_cursor, encode_cursor
from roundtable.users.loaders import load_users_by_ids
from roundtable.content.pins import active_pin_sql, parse_pin_window
from roundtable.content.revisions import record_revision
from roundtable.content.compose import build_body
from roundtable.chat.presence import online_user_ids
from roundtable.chat.realtime import changed_message_frame, frame_or_refresh, publish_room
from roundtable.blocks.service import blocked_ids, blocks_between
from roundtable.chat.serialize import reply_snapshot, serialize_message, serialize_room
from roundtable.notifications.push import schedule_push
from roundtable.engagement.config import load_engagement_config
from roundtable.polls.service import load_polls, parse_poll_spec, pin_expiry_for

chat_bp = Blueprint("chat", __name__, url_prefix="/api/chat")

PAGE_SIZE = 50
# The most an anchored fetch (`?until=`) will read back in one go. Ten ordinary
# pages: enough that every reply anyone actually taps is inside it, small enough
# that one tap can't ask for a year of a busy channel.
UNTIL_MAX = PAGE_SIZE * 10
# A client id is a UUID in practice; the cap is a bound on what reaches a unique
# index, not an opinion about format.
CLIENT_ID_MAX = 64
EDIT_WINDOW = timedelta(minutes=5)


async def _membership(db, room_id, user_id) -> RoomMember | None:
    return (
        await db.execute(
            select(RoomMember).where(RoomMember.room_id == room_id, RoomMember.user_id == user_id)
        )
    ).scalar_one_or_none()


async def _replay_send(db, message, user_id):
    """Answer a resend of an already-created message — and re-announce it.

    A client retries because it never saw a response, and the realtime frames
    may equally have been lost (the original request can die between committing
    the row and publishing). Re-publishing is safe — clients upsert by id — and
    it is what makes "retry until acknowledged" actually deliver to the room
    rather than only to the sender.
    """
    author = await db.get(User, user_id)
    result = serialize_message(
        message, author, [], await _one_reply(db, message), None,
        (await load_polls(db, [message.id], user_id)).get(message.id),
    )
    room_id = message.room_id
    await publish_room(db, room_id, frame_or_refresh(room_id,
                       {"type": "message", "room_id": str(room_id), "message": result}))
    await db.commit()
    return jsonify(result), 200


async def _reply_map(db, messages, hidden: set | None = None) -> dict:
    """{message.id: reply_to snapshot} for the messages that quote another one.

    [hidden] is the viewer's block list: a quoted message from someone they
    blocked degrades to a stub, or the excerpt would smuggle the words back in."""
    parent_ids = {m.reply_to_id for m in messages if m.reply_to_id is not None}
    if not parent_ids:
        return {}
    parents = {
        p.id: p
        for p in (await db.execute(select(Message).where(Message.id.in_(parent_ids)))).scalars().all()
    }
    author_ids = {p.author_id for p in parents.values()}
    authors = await load_users_by_ids(db, author_ids)
    out = {}
    for m in messages:
        parent = parents.get(m.reply_to_id) if m.reply_to_id is not None else None
        if parent is not None:
            out[m.id] = reply_snapshot(
                parent,
                authors.get(parent.author_id),
                blocked=bool(hidden) and parent.author_id in hidden,
            )
    return out


async def _reply_counts(db, messages) -> dict:
    """{message.id: live reply count} for a page of messages.

    The UPWARD edge (a reply → the message it quotes) has always been loaded;
    this is the downward one, which is what lets a message offer to gather its
    replies. Batched for the same reason `_reply_map` is: a page of 50 messages
    must not cost 50 queries.
    """
    ids = [m.id for m in messages]
    if not ids:
        return {}
    rows = await db.execute(
        select(Message.reply_to_id, func.count(Message.id))
        .where(Message.reply_to_id.in_(ids), Message.deleted_at.is_(None), in_channel())
        .group_by(Message.reply_to_id)
    )
    return {pid: n for pid, n in rows.all()}


async def _thread_post(db, post_id, room_id) -> Post | None:
    """The live post a reply may be sent to from this room: one promoted from
    it. A reply belongs to the room its post was promoted from, so its members
    are the ones who may answer."""
    return await db.scalar(
        select(Post)
        .join(PostPromotion, PostPromotion.post_id == Post.id)
        .where(Post.id == post_id, PostPromotion.room_id == room_id, Post.deleted_at.is_(None))
    )


async def _quotable_from(db, parent: Message, thread_post_id) -> bool:
    """Whether a message may quote `parent`. In the channel, only channel
    messages. On a post, its other replies and the messages it promoted: the
    conversation the post shows."""
    if thread_post_id is None:
        return parent.thread_post_id is None
    if parent.thread_post_id == thread_post_id:
        return True
    return (
        await db.scalar(
            select(PromotedMessage.message_id).where(
                PromotedMessage.post_id == thread_post_id,
                PromotedMessage.message_id == parent.id,
            )
        )
    ) is not None


async def _one_reply(db, message) -> dict | None:
    """Reply snapshot for a single message (send/edit paths)."""
    if message.reply_to_id is None:
        return None
    parent = await db.get(Message, message.reply_to_id)
    author = await db.get(User, parent.author_id) if parent else None
    return reply_snapshot(parent, author)


async def _can_moderate(db, room_id, user_id) -> bool:
    """Content moderators (capability) or this room's admins may pin/unpin."""
    if await has_capability(db, user_id, "moderate_content"):
        return True
    membership = await _membership(db, room_id, user_id)
    return membership is not None and membership.role == "admin"


async def _members_of(db, room_ids) -> dict:
    """{room_id: [User]} for the given rooms."""
    out: dict = {}
    if not room_ids:
        return out
    rows = (
        await db.execute(
            select(RoomMember.room_id, User)
            .join(User, User.id == RoomMember.user_id)
            .where(RoomMember.room_id.in_(room_ids))
        )
    ).all()
    for room_id, user in rows:
        out.setdefault(room_id, []).append(user)
    return out


# Message search is GET /api/search (posts/search_routes._message_stmt), which
# pages, reports a total, and drops authors the searcher has blocked.


@chat_bp.route("/presence", methods=["GET"])
@require_auth
async def presence():
    async with async_session() as db:
        ids = await online_user_ids(db)
    return jsonify({"online": ids}), 200


async def _unread_mentions(db, user_id, room_ids, last_read, hidden) -> dict:
    """How many messages in each room ADDRESSED this member and are still unread.

    The rail's second number, and a different question from `unread_count`: that
    one says a room is busy, this one says a room is waiting on you.

    Read from `mentions` rather than from notifications, though a mention writes
    both. A notification is cleared by reading IT — so keying the rail off that
    would empty a room's badge because someone glanced at the bell, and the two
    marks on one row would come and go on different actions. Here the threshold
    is the same `last_read_at` the unread count uses, so both clear together, on
    opening the room.

    `@role` needs no special case: the send path expands roles at build time and
    writes one row per person addressed, deduplicated across name-and-role — so
    being named twice is one mention, which is also what it feels like.

    One grouped query rather than one per room. The per-room unread count above
    is already a query in a loop; this is the rail's hot path and does not need
    a second one.
    """
    if not room_ids:
        return {}
    # Each room carries its own threshold, so the window is per-room rather than
    # one date across the list.
    windows = []
    for rid in room_ids:
        since = last_read.get(rid)
        windows.append(
            and_(Message.room_id == rid, Message.created_at > since)
            if since is not None
            else (Message.room_id == rid)
        )
    stmt = (
        select(Message.room_id, func.count())
        .select_from(Mention)
        .join(Message, Message.id == Mention.source_id)
        .where(
            Mention.source_type == "message",
            Mention.mentioned_user_id == user_id,
            Message.deleted_at.is_(None),
            # A mention in a reply on a post is reached from the bell, which
            # links to the post; the room it lives in would not show it.
            in_channel(),
            # Naming yourself is not being addressed by anyone.
            Message.author_id != user_id,
            or_(*windows),
        )
        .group_by(Message.room_id)
    )
    if hidden:
        # A block has to reach here too. Otherwise someone you have blocked can
        # still put a number on your sidebar by typing your name — the loudest
        # mark the rail has, from the one person you asked not to hear from.
        stmt = stmt.where(Message.author_id.notin_(hidden))
    return {rid: count for rid, count in (await db.execute(stmt)).all()}


@chat_bp.route("/rooms", methods=["GET"])
@require_auth
async def list_rooms():
    user_id = current_user_id()

    async with async_session() as db:
        memberships = (
            await db.execute(select(RoomMember).where(RoomMember.user_id == user_id))
        ).scalars().all()
        room_ids = [m.room_id for m in memberships]
        last_read = {m.room_id: m.last_read_at for m in memberships}
        membership_by_room = {m.room_id: m for m in memberships}
        if not room_ids:
            return jsonify({"items": []}), 200

        rooms = (
            await db.execute(
                select(Room)
                .where(Room.id.in_(room_ids))
                # Places in the order the community arranged; DMs, which all sit
                # at 0, fall through to recency among themselves. One ORDER BY
                # says both rules because they never apply to the same row.
                .order_by(Room.position, Room.updated_at.desc())
            )
        ).scalars().all()
        members_by_room = await _members_of(db, room_ids)

        # Latest non-deleted message per room (DISTINCT ON).
        latest_rows = (
            await db.execute(
                select(Message)
                .where(Message.room_id.in_(room_ids), Message.deleted_at.is_(None), in_channel())
                .order_by(Message.room_id, Message.created_at.desc())
                .distinct(Message.room_id)
            )
        ).scalars().all()
        latest_by_room = {m.room_id: m for m in latest_rows}

        # Space names for any group channels on this page, one query — several
        # spaces will each have a `general`, so the rail needs to tell them apart.
        group_ids = {r.group_id for r in rooms if r.group_id}
        spaces = (
            {
                gid: (gname, avatar)
                for gid, gname, avatar in (
                    await db.execute(
                        select(Group.id, Group.name, Group.avatar_path).where(
                            Group.id.in_(group_ids)
                        )
                    )
                ).all()
            }
            if group_ids
            else {}
        )

        # The rail's preview line quotes the last message verbatim, so it is a
        # place a blocked member reaches you without you opening anything.
        hidden = await blocked_ids(db, user_id)
        mentions_by_room = await _unread_mentions(db, user_id, room_ids, last_read, hidden)
        items = []
        for room in rooms:
            members = members_by_room.get(room.id, [])
            author_map = {u.id: u for u in members}
            last_msg = latest_by_room.get(room.id)
            last_payload = (
                serialize_message(
                    last_msg,
                    author_map.get(last_msg.author_id),
                    blocked=last_msg.author_id in hidden,
                )
                if last_msg
                else None
            )
            # Unread = others' messages newer than my last_read_at.
            threshold = last_read.get(room.id)
            unread_q = select(func.count()).select_from(Message).where(
                Message.room_id == room.id,
                Message.deleted_at.is_(None),
                Message.author_id != user_id,
                in_channel(),
            )
            if threshold is not None:
                unread_q = unread_q.where(Message.created_at > threshold)
            unread = (await db.execute(unread_q)).scalar_one()
            items.append(
                serialize_room(
                    room,
                    members,
                    last_message=last_payload,
                    unread_count=unread,
                    mention_count=mentions_by_room.get(room.id, 0),
                    membership=membership_by_room.get(room.id),
                    group_name=spaces.get(room.group_id, (None, None))[0],
                    group_avatar_path=spaces.get(room.group_id, (None, None))[1],
                )
            )

    return jsonify({"items": items}), 200


@chat_bp.route("/rooms", methods=["POST"])
@require_auth
async def create_room():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    kind = payload.get("kind")

    if kind == "dm":
        try:
            other_id = uuid.UUID(str(payload.get("user_id")))
        except (ValueError, AttributeError, TypeError):
            return jsonify({"error": "invalid_user_id"}), 400
        if str(other_id) == str(user_id):
            return jsonify({"error": "cannot_dm_self"}), 400
        async with async_session() as db:
            other = await db.get(User, other_id)
            if other is None:
                return jsonify({"error": "user_not_found"}), 404
            # EITHER direction stops a NEW private channel. The block is one-way
            # for reading, but "I don't want to hear from you" has to survive the
            # other person picking a different room, or it is a rule they can
            # ignore at will. The wording is deliberately about the conversation
            # rather than the person: the blocked member is never told a block
            # exists (models/block.py), and this is the one place they can feel
            # its edge.
            if await blocks_between(db, user_id, other_id):
                return jsonify({
                    "error": "conversation_unavailable",
                    "detail": "You can't start a conversation with that member.",
                }), 403
            # Find-or-create the unique DM between the two users.
            existing = (
                await db.execute(
                    select(Room.id)
                    .join(RoomMember, RoomMember.room_id == Room.id)
                    .where(Room.kind == "dm", RoomMember.user_id.in_([user_id, other_id]))
                    .group_by(Room.id)
                    .having(func.count(func.distinct(RoomMember.user_id)) == 2)
                )
            ).scalars().first()
            if existing is not None:
                room = await db.get(Room, existing)
            else:
                room = Room(kind="dm", created_by=user_id)
                db.add(room)
                await db.flush()
                db.add(RoomMember(room_id=room.id, user_id=user_id))
                db.add(RoomMember(room_id=room.id, user_id=other_id))
                await db.commit()
                await db.refresh(room)
            members = (await _members_of(db, [room.id])).get(room.id, [])
            result = serialize_room(room, members)
        return jsonify(result), 201

    if kind == "standing":
        name = (payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name_required"}), 400
        member_ids = payload.get("member_ids") or []
        async with async_session() as db:
            room = Room(
                kind="standing", name=name, created_by=user_id,
                position=await next_position(db, None),
            )
            db.add(room)
            await db.flush()
            # Creator is an admin member; listed members join as members.
            db.add(RoomMember(room_id=room.id, user_id=user_id, role="admin"))
            await add_listed_members(db, room, user_id, member_ids)
            await db.commit()
            await db.refresh(room)
            members = (await _members_of(db, [room.id])).get(room.id, [])
            result = serialize_room(room, members)
        return jsonify(result), 201

    return jsonify({"error": "invalid_kind"}), 400


@chat_bp.route("/rooms/<uuid:room_id>/messages", methods=["GET"])
@require_auth
async def list_messages(room_id):
    user_id = current_user_id()

    cursor_raw = request.args.get("cursor")
    cursor = decode_cursor(cursor_raw) if cursor_raw else None
    # "Page back far enough to include this message, in one request." What a
    # jump-to-message needs: the reply quote above a message names a parent that
    # may be any distance back, and walking there a page at a time is five round
    # trips for something two screens up.
    until_raw = request.args.get("until")

    async with async_session() as db:
        if await _membership(db, room_id, user_id) is None:
            return jsonify({"error": "not_a_member"}), 403

        anchor = None
        if until_raw:
            try:
                anchor_id = uuid.UUID(until_raw)
            except ValueError:
                return jsonify({"error": "invalid_until"}), 400
            anchor = (
                await db.execute(
                    select(Message.created_at, Message.id).where(
                        Message.id == anchor_id, Message.room_id == room_id, in_channel()
                    )
                )
            ).first()
            if anchor is None:
                return jsonify({"error": "no_such_message"}), 404

        # Deleted messages stay in the timeline as tombstones for everyone —
        # a silent hole reads as "nothing was ever here", which is false. The
        # BODY is another matter: only the author and moderators get it (for
        # review/restore); serialize redacts it for everyone else.
        is_mod = await _can_moderate(db, room_id, user_id)
        stmt = select(Message).where(Message.room_id == room_id, in_channel())
        if cursor is not None:
            cts, cid = cursor
            stmt = stmt.where(tuple_(Message.created_at, Message.id) < tuple_(cts, cid))
        # An anchored fetch reads DOWN to the named message instead of taking one
        # page. Bounded all the same: a jump to something a year back would
        # otherwise ship the year. Past the bound the client gets a large
        # ordinary page and `reached: false`, which is its cue to say the message
        # is further back than a jump goes rather than to scroll nowhere.
        limit = UNTIL_MAX if anchor is not None else PAGE_SIZE
        if anchor is not None:
            stmt = stmt.where(tuple_(Message.created_at, Message.id) >= tuple_(anchor.created_at, anchor.id))
        stmt = stmt.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1)
        messages = list((await db.execute(stmt)).scalars().all())

        has_more = len(messages) > limit
        messages = messages[:limit]
        # With an anchor the window stops AT it, so running out of rows means the
        # anchor was reached, not that the room has no more history — keep a
        # cursor so "Load earlier" still works from there.
        if anchor is not None and messages:
            next_cursor = encode_cursor(messages[-1].created_at, messages[-1].id)
        else:
            next_cursor = encode_cursor(messages[-1].created_at, messages[-1].id) if has_more and messages else None
        reached = anchor is not None and any(m.id == anchor.id for m in messages)

        user_ids = {m.author_id for m in messages}
        user_ids |= {m.deleted_by_id for m in messages if m.deleted_at is not None and m.deleted_by_id}
        users = await load_users_by_ids(db, user_ids)
        msg_ids = [m.id for m in messages if m.deleted_at is None]
        reactions = await reaction_summaries(db, msg_ids, user_id, target_type="message")
        # Asked once for the page. A blocked author's message becomes a tombstone
        # rather than disappearing, so the replies around it still make sense.
        hidden = await blocked_ids(db, user_id)
        replies = await _reply_map(db, [m for m in messages if m.deleted_at is None], hidden)
        polls = await load_polls(db, msg_ids, user_id)
        reply_counts = await _reply_counts(db, messages)
        promoted = await promoted_in(db, msg_ids)
        items = [
            serialize_message(
                m, users.get(m.author_id), reactions.get(m.id, []), replies.get(m.id),
                users.get(m.deleted_by_id), polls.get(m.id), reply_counts.get(m.id, 0),
                redact_removed=not (is_mod or m.author_id == user_id),
                blocked=m.author_id in hidden,
                promoted_in=promoted.get(m.id),
            )
            for m in messages
        ]
    # Newest-first page; client reverses for display and pages older via cursor.
    # `reached` is only meaningful for an anchored fetch — see `until` above.
    return jsonify({"items": items, "next_cursor": next_cursor, "reached": reached}), 200


# How many recent messages to scan when building a room's shared-links index, and
# how many distinct links to return — bounded so the scan stays cheap.
LINKS_SCAN = 1000
LINKS_LIMIT = 40
# Anchor + its inner text from the persisted body_html (link marks render as <a>).
_HREF_RE = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


@chat_bp.route("/rooms/<uuid:room_id>/links", methods=["GET"])
@require_auth
async def room_links(room_id):
    """Links shared in a room, server-side across its history (not just the
    client's loaded page) — deduped by URL, newest occurrence first."""
    user_id = current_user_id()
    async with async_session() as db:
        if await _membership(db, room_id, user_id) is None:
            return jsonify({"error": "not_a_member"}), 403
        rows = list(
            (
                await db.execute(
                    select(Message)
                    .where(Message.room_id == room_id, Message.deleted_at.is_(None), in_channel())
                    .order_by(Message.created_at.desc(), Message.id.desc())
                    .limit(LINKS_SCAN)
                )
            ).scalars().all()
        )
        authors = await load_users_by_ids(db, {m.author_id for m in rows})
        seen: set[str] = set()
        items: list[dict] = []
        for m in rows:  # already newest-first
            for raw_href, inner in _HREF_RE.findall(m.body_html or ""):
                href = html.unescape(raw_href).strip()
                if not href or href in seen:
                    continue
                seen.add(href)
                text = html.unescape(_TAG_RE.sub("", inner)).strip() or href
                author = authors.get(m.author_id)
                items.append({
                    "href": href,
                    "text": text,
                    "message_id": str(m.id),
                    "created_at": m.created_at.isoformat(),
                    "author": author.to_public_dict() if author else None,
                })
                if len(items) >= LINKS_LIMIT:
                    break
            if len(items) >= LINKS_LIMIT:
                break
    return jsonify({"items": items}), 200


@chat_bp.route("/rooms/<uuid:room_id>/messages", methods=["POST"])
@require_auth
async def send_message(room_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    body_json, error = validate_doc_body(payload)
    if error:
        return error

    # Optional poll. Validated before anything is written so a malformed one
    # can't leave a bare message behind.
    poll_spec, poll_err = parse_poll_spec(payload.get("poll"))
    if poll_err:
        return poll_err

    # The sender's own id for this message, if it kept one. Bounded because it
    # reaches a unique index, and a client with an opinion about how long an id
    # should be is not one this endpoint has to accommodate.
    client_id = (str(payload.get("client_id")) or "").strip() if payload.get("client_id") else None
    if client_id is not None and len(client_id) > CLIENT_ID_MAX:
        return jsonify({"error": "invalid_client_id"}), 400

    # Optional quote-reply target — must be a live message in this same room.
    reply_to_raw = payload.get("reply_to_id")
    reply_to_id = None
    if reply_to_raw:
        try:
            reply_to_id = uuid.UUID(str(reply_to_raw))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_reply_to"}), 400

    # Optional: this is a reply on a post promoted from this room, not a message
    # in the channel. It is written to the same room, so who may send it is the
    # same question as for the channel: its members.
    thread_raw = payload.get("thread_post_id")
    thread_post_id = None
    if thread_raw:
        try:
            thread_post_id = uuid.UUID(str(thread_raw))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_thread"}), 400
        # A poll pins itself in the channel; on a post it would pin nowhere.
        if poll_spec is not None:
            return jsonify({"error": "poll_not_allowed_on_post"}), 400

    async with async_session() as db:
        if await _membership(db, room_id, user_id) is None:
            return jsonify({"error": "not_a_member"}), 403

        # Idempotency. A retry after a response that never arrived gets the
        # message the first attempt actually created, rather than a second copy
        # of it. Checked before any work so a resend is cheap, and backstopped
        # by the unique index for two attempts racing each other.
        if client_id is not None:
            existing = await db.scalar(
                select(Message).where(
                    Message.author_id == user_id, Message.client_id == client_id
                )
            )
            if existing is not None:
                return await _replay_send(db, existing, user_id)

        thread_post = None
        if thread_post_id is not None:
            thread_post = await _thread_post(db, thread_post_id, room_id)
            if thread_post is None:
                return jsonify({"error": "thread_not_found"}), 404

        if reply_to_id is not None:
            parent = await db.get(Message, reply_to_id)
            if parent is None or parent.room_id != room_id or parent.deleted_at is not None:
                return jsonify({"error": "reply_target_not_found"}), 400
            if not await _quotable_from(db, parent, thread_post_id):
                return jsonify({"error": "reply_target_not_found"}), 400

        built = await build_body(db, body_json, forwarder_id=user_id)
        # Bound once: the gallery rule below needs it, and so does the
        # notification audience (a DM interrupts you whatever your level, and a
        # push says which room it came from).
        room = await db.get(Room, room_id)
        # Sharing a picture into the main space puts it in front of everyone, so
        # its gallery entry may show there too. Anywhere narrower — a DM, any
        # group channel — it stays private to the owner rather than being lifted
        # onto a community-visible profile.
        collect_shared(built.media_assets.values(), room, user_id)
        message = Message(
            room_id=room_id,
            author_id=user_id,
            reply_to_id=reply_to_id,
            thread_post_id=thread_post_id,
            client_id=client_id,
            body_json=body_json,
            body_html=built.body_html,
        )
        db.add(message)
        await db.flush()

        now = datetime.now(timezone.utc)

        if poll_spec is not None:
            poll = Poll(
                message_id=message.id,
                multiple_choice=poll_spec["multiple_choice"],
                closes_at=poll_spec["closes_at"],
            )
            db.add(poll)
            await db.flush()
            for i, opt in enumerate(poll_spec["options"]):
                db.add(
                    PollOption(
                        poll_id=poll.id,
                        text=opt["text"],
                        ordinal=i,
                        starts_at=opt["starts_at"],
                        all_day=opt["all_day"],
                    )
                )
            # Asking pins. A poll scrolls out of a busy channel in minutes
            # otherwise, and an unanswered question nobody sees is the failure
            # mode this whole feature exists to avoid. The asker pins their own
            # — wider than the room-admin pin beside it, and safe because the
            # pin has a clock on it and cannot squat.
            cfg = await load_engagement_config(db)
            message.pinned_at = now
            message.pinned_by = user_id
            message.pin_expires_at = pin_expiry_for(
                poll_spec["closes_at"], cfg.poll_results_window_hours
            )
        if thread_post is not None:
            # A reply is activity on the post: it moves up the stream's "new
            # activity" order and reads as active. The channel is untouched —
            # it neither floats up the rail nor marks the sender caught up.
            thread_post.last_activity_at = now
        else:
            # Bump the room so it floats to the top of the list (cheap ordering key).
            await db.execute(update(Room).where(Room.id == room_id).values(updated_at=now))
            # Sender has implicitly read their own message.
            await db.execute(
                update(RoomMember)
                .where(RoomMember.room_id == room_id, RoomMember.user_id == user_id)
                .values(last_read_at=now)
            )

        # Who this message is allowed to interrupt. One decision for the bell row
        # AND the push, so a muted room lights neither. levels.should_notify owns
        # the rule.
        # `@role` counts as being mentioned by name — that is the whole point
        # of it, and it is why the expansion happens at build time: `mentions`
        # level members hear it, `none` still hear nothing.
        mention_ids = built.notify_user_ids
        audience = await notifiable_members(
            db, room_id, mention_ids=mention_ids, is_dm=(room.kind == "dm"), exclude=user_id
        )
        if thread_post is not None:
            # Replying on a post notifies nobody but the people it @mentions,
            # and their room's notification level still applies.
            audience = [uid for uid in audience if uid in mention_ids]

        # One pass over everyone addressed, however they were addressed —
        # someone both named AND in a mentioned role is one person, not two
        # rows and two pings.
        for uid in mention_ids:
            db.add(Mention(source_type="message", source_id=message.id, mentioned_user_id=uid))
            # The row is for being NAMED. A member at `all` gets pushed about
            # every message but their inbox stays a list of things addressed to
            # them, not a copy of the transcript.
            if uid in audience and str(uid) != str(user_id):
                await notify(db, uid, kind="mention", source_type="message",
                             source_id=message.id, actor_id=user_id)

        # Queued in the SAME transaction as the content: if the write commits,
        # so does the intent to unfurl it, with no window in between where a
        # crash could leave a post whose links nothing remembers to resolve.
        await jobs.enqueue(db, "unfurl", "message", message.id)

        try:
            await db.commit()
        except IntegrityError:
            # uq_messages_client_id. Two retries of the same send racing each
            # other — both passed the check above, one won. The loser returns
            # the winner's message, which is the same answer either way and the
            # whole point of the key.
            await db.rollback()
            existing = await db.scalar(
                select(Message).where(
                    Message.author_id == user_id, Message.client_id == client_id
                )
            )
            if existing is None:
                raise
            return await _replay_send(db, existing, user_id)
        await db.refresh(message)
        author = await db.get(User, user_id)
        result = serialize_message(
            message, author, [], await _one_reply(db, message), None,
            (await load_polls(db, [message.id], user_id)).get(message.id),
        )
        if thread_post is not None:
            # Its own frame type, so a channel view never mistakes it for a
            # message of the channel. Room members get it, as for any message
            # of the room; someone reading the post who is not a member sees
            # it on their next load.
            await publish_room(db, room_id, frame_or_refresh(room_id, {
                "type": "post_reply",
                "room_id": str(room_id),
                "post_id": str(thread_post_id),
                "message": result,
                # The post's count now, so the channel's "Promoted · N replies"
                # chip on its messages can be set rather than guessed at.
                "reply_count": (await reply_counts(db, [thread_post_id])).get(thread_post_id, 0),
            }))
        else:
            # Broadcast to every member (incl. sender's other devices; client dedupes by id).
            await publish_room(db, room_id, frame_or_refresh(room_id,
                               {"type": "message", "room_id": str(room_id), "message": result}))
            # The phones of everyone this message may interrupt re-read their
            # conversation list (chat/alerts.py). The sender's too: sending marked
            # the room read for them, so their other devices clear it.
            await alerts.nudge(db, [*audience, user_id])
        await db.commit()
        # The same audience the rows went to. A member at `all` is in it for a
        # message that never names them — which is the point of the setting.
        named_push = [str(uid) for uid in audience if uid in mention_ids]
        plain_push = [str(uid) for uid in audience if uid not in mention_ids]
        room_label = room.name or "a conversation"
        # Read inside the session. expire_on_commit is False here so it would
        # survive, but a push link is not the place to depend on that.
        sent_id = str(message.id)
    # The room AND the message: landing on the room alone leaves someone
    # hunting for what they were told about. A reply on a post opens the post.
    link = (
        f"/posts/{thread_post_id}?m={sent_id}"
        if thread_post_id is not None
        else f"/rooms/{room_id}?m={sent_id}"
    )
    if named_push:
        schedule_push(named_push, f"{author.display_name} mentioned you", "", link)
    if plain_push:
        schedule_push(plain_push, f"{author.display_name} in {room_label}", "", link)
    # The job is already committed with the write; this just drains it now
    # instead of at the next poll.
    jobs.kick()
    return jsonify(result), 201


@chat_bp.route("/messages/<uuid:message_id>", methods=["PUT"])
@require_auth
async def edit_message(message_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    body_json, error = validate_doc_body(payload)
    if error:
        return error

    async with async_session() as db:
        message = await db.get(Message, message_id)
        if message is None or message.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if str(message.author_id) != str(user_id):
            return jsonify({"error": "forbidden"}), 403

        # The editor is the author (checked above), so they are the forwarder for
        # anything they ADD. The stored body goes with it: quotations already in
        # this message are restored from it verbatim, which is what stops an edit
        # from either refreshing a quotation or rewriting one.
        built = await build_body(
            db, body_json, forwarder_id=user_id, previous=message.body_json
        )
        # An edit can ADD a picture, so it collects on the same terms as a send.
        # Removing one doesn't take it back out: the image was already seen, and
        # hiding it in the gallery is the owner's call to make explicitly.
        collect_shared(built.media_assets.values(), await db.get(Room, message.room_id), user_id)
        if message.body_json != body_json:
            await record_revision(db, "message", message.id, message.body_json, message.body_html, message.author_id)
        message.body_json = body_json
        message.body_html = built.body_html
        now = datetime.now(timezone.utc)
        if now - message.created_at > EDIT_WINDOW:
            message.edited_at = now

        # Queued in the SAME transaction as the edit, for the same reason as
        # the create path: no window where the content exists and the job does not.
        await jobs.enqueue(db, "unfurl", "message", message_id)

        await db.commit()
        await db.refresh(message)
        author = await db.get(User, message.author_id)
        reactions = await reaction_summaries(db, [message.id], user_id, target_type="message")
        result = serialize_message(
            message, author, reactions.get(message.id, []), await _one_reply(db, message)
        )
        await publish_room(db, message.room_id, changed_message_frame(message.room_id, result))
        await db.commit()
    # The job is already committed with the write; this just drains it now
    # instead of at the next poll.
    jobs.kick()
    return jsonify(result), 200


@chat_bp.route("/messages/<uuid:message_id>", methods=["DELETE"])
@require_auth
async def delete_message(message_id):
    user_id = current_user_id()
    async with async_session() as db:
        message = await db.get(Message, message_id)
        if message is None or message.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if str(message.author_id) != str(user_id):
            return jsonify({"error": "forbidden"}), 403
        room_id = message.room_id
        message.deleted_at = datetime.now(timezone.utc)
        message.deleted_by_id = user_id
        # A deleted message can't stay pinned.
        message.pinned_at = None
        message.pinned_by = None
        await db.commit()
        if message.thread_post_id is not None:
            post_id = message.thread_post_id
            await publish_room(db, room_id, {
                "type": "post_reply_deleted",
                "room_id": str(room_id),
                "post_id": str(post_id),
                "message_id": str(message_id),
                "reply_count": (await reply_counts(db, [post_id])).get(post_id, 0),
            })
        else:
            await publish_room(db, room_id,
                               {"type": "message_deleted", "room_id": str(room_id),
                                "message_id": str(message_id)})
        await db.commit()
    return jsonify({"status": "deleted"}), 200


@chat_bp.route("/messages/<uuid:message_id>/pin", methods=["POST"])
@require_auth
async def set_message_pin(message_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    pinned = bool(payload.get("pinned"))
    try:
        starts_at, expires_at = parse_pin_window(payload)
    except ValueError:
        return jsonify({"error": "invalid_pin_window"}), 400
    async with async_session() as db:
        message = await db.get(Message, message_id)
        if message is None or message.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if not await _can_moderate(db, message.room_id, user_id):
            return jsonify({"error": "forbidden"}), 403
        # A pin lives in the channel's rail, which never shows a reply on a post.
        if message.thread_post_id is not None:
            return jsonify({"error": "not_in_channel"}), 400
        if pinned:
            message.pinned_at = datetime.now(timezone.utc)
            message.pinned_by = user_id
            message.pin_starts_at = starts_at
            message.pin_expires_at = expires_at
        else:
            message.pinned_at = None
            message.pinned_by = None
            message.pin_starts_at = None
            message.pin_expires_at = None
        await db.commit()
        await db.refresh(message)
        author = await db.get(User, message.author_id)
        reactions = await reaction_summaries(db, [message.id], user_id, target_type="message")
        result = serialize_message(
            message, author, reactions.get(message.id, []), await _one_reply(db, message)
        )
        # Broadcast on the *active* state: a pin scheduled for later stays
        # invisible to others until its window opens (they pick it up on reload).
        if result["pinned"]:
            await publish_room(db, message.room_id, frame_or_refresh(message.room_id,
                               {"type": "message_pinned", "room_id": str(message.room_id),
                                "message": result}))
        else:
            await publish_room(db, message.room_id,
                               {"type": "message_unpinned", "room_id": str(message.room_id),
                                "message_id": str(message.id)})
        await db.commit()
    return jsonify(result), 200


@chat_bp.route("/rooms/<uuid:room_id>/pinned", methods=["GET"])
@require_auth
async def list_pinned(room_id):
    user_id = current_user_id()
    async with async_session() as db:
        if await _membership(db, room_id, user_id) is None:
            return jsonify({"error": "not_a_member"}), 403
        msgs = (
            await db.execute(
                select(Message)
                .where(
                    Message.room_id == room_id,
                    Message.deleted_at.is_(None),
                    in_channel(),
                    active_pin_sql(Message.pinned_at, Message.pin_starts_at, Message.pin_expires_at),
                )
                .order_by(Message.pinned_at.desc())
            )
        ).scalars().all()
        author_ids = {m.author_id for m in msgs}
        authors = await load_users_by_ids(db, author_ids)
        replies = await _reply_map(db, msgs)
        # A pinned poll is the reason most pins exist now — without its options
        # the rail shows the question and no way to answer it.
        polls = await load_polls(db, [m.id for m in msgs], user_id)
        reply_counts = await _reply_counts(db, msgs)
        promoted = await promoted_in(db, [m.id for m in msgs])
        hidden = await blocked_ids(db, user_id)
        items = [
            serialize_message(
                m, authors.get(m.author_id), [], replies.get(m.id), None,
                polls.get(m.id), reply_counts.get(m.id, 0),
                blocked=m.author_id in hidden,
                promoted_in=promoted.get(m.id),
            )
            for m in msgs
        ]
    return jsonify({"items": items}), 200


@chat_bp.route("/messages/<uuid:message_id>/replies", methods=["GET"])
@require_auth
async def list_replies(message_id):
    """Every live reply that quotes this message, oldest first.

    A LENS, not a container. These same rows stay in the room's timeline where
    they were said — this endpoint only gathers them under what they answer, so
    a long exchange can be read either way round. Nothing moves, which is why a
    reply is never lost to a thread nobody opened.

    One level deep on purpose. `reply_to_id` permits arbitrary nesting, but a
    chat stream that also nests is unreadable on a phone — and a reply-to-a-reply
    is still a first-class message in the timeline, so nothing is hidden by not
    recursing here.
    """
    user_id = current_user_id()
    async with async_session() as db:
        parent = await db.get(Message, message_id)
        if parent is None:
            return jsonify({"error": "not_found"}), 404
        # Scoped by the PARENT's room: every reply is in that room by
        # construction, so one membership check covers the whole set.
        if await _membership(db, parent.room_id, user_id) is None:
            return jsonify({"error": "not_a_member"}), 403

        msgs = list(
            (
                await db.execute(
                    select(Message)
                    .where(
                        Message.reply_to_id == message_id,
                        Message.deleted_at.is_(None),
                        # Gathered under a channel message: the replies the
                        # channel holds. One quoting it from a post lives there.
                        in_channel(),
                    )
                    .order_by(Message.created_at, Message.id)
                )
            ).scalars().all()
        )
        authors = await load_users_by_ids(db, {m.author_id for m in msgs})
        ids = [m.id for m in msgs]
        reactions = await reaction_summaries(db, ids, user_id, target_type="message")
        polls = await load_polls(db, ids, user_id)
        reply_counts = await _reply_counts(db, msgs)
        promoted = await promoted_in(db, ids)
        hidden = await blocked_ids(db, user_id)
        items = [
            serialize_message(
                m, authors.get(m.author_id), reactions.get(m.id, []), None, None,
                polls.get(m.id), reply_counts.get(m.id, 0),
                blocked=m.author_id in hidden,
                promoted_in=promoted.get(m.id),
            )
            for m in msgs
        ]
    return jsonify({"items": items}), 200


@chat_bp.route("/rooms/<uuid:room_id>/receipts", methods=["GET"])
@require_auth
async def room_receipts(room_id):
    """Other members' read-up-to markers for the room, so the client can render
    "Seen" on the viewer's own latest message at load time (live `read` events
    keep it fresh afterward). Self is excluded."""
    user_id = current_user_id()
    async with async_session() as db:
        if await _membership(db, room_id, user_id) is None:
            return jsonify({"error": "not_a_member"}), 403
        rows = (
            await db.execute(
                select(RoomMember.user_id, RoomMember.last_read_at).where(
                    RoomMember.room_id == room_id,
                    RoomMember.user_id != user_id,
                    RoomMember.last_read_at.isnot(None),
                )
            )
        ).all()
        receipts = {str(uid): ts.isoformat() for uid, ts in rows}
    return jsonify({"receipts": receipts}), 200


@chat_bp.route("/rooms/<uuid:room_id>/read", methods=["POST"])
@require_auth
async def mark_read(room_id):
    user_id = current_user_id()
    async with async_session() as db:
        now = datetime.now(timezone.utc)
        result = await db.execute(
            update(RoomMember)
            .where(RoomMember.room_id == room_id, RoomMember.user_id == user_id)
            .values(last_read_at=now)
        )
        if result.rowcount == 0:
            return jsonify({"error": "not_a_member"}), 403
        # Let other members see the read receipt advance.
        await publish_room(db, room_id,
                           {"type": "read", "room_id": str(room_id), "user_id": str(user_id),
                            "last_read_at": now.isoformat()},
                           exclude=[str(user_id)])
        # Read on one device clears the conversation's notification on the others.
        await alerts.nudge(db, [user_id])
        await db.commit()
    return jsonify({"status": "ok"}), 200


@chat_bp.route("/rooms/alerts", methods=["GET"])
@require_auth
async def conversation_alerts():
    """The unread conversations this member's phone shows in its notification
    shade, with their newest messages (chat/alerts.py)."""
    user_id = current_user_id()
    async with async_session() as db:
        items = await alerts.conversation_alerts(db, user_id)
    return jsonify({"items": items}), 200


@chat_bp.route("/rooms/read", methods=["POST"])
@require_auth
async def mark_all_read():
    """Clear every unread in one go.

    With unread-first ordering, one channel nobody will ever open sits at the top
    of the rail forever. Reading it to dismiss it is a chore the rail invented;
    this is the way out.

    Only memberships with something actually unread are stamped — same
    definition the rail's own count uses (others' non-deleted messages newer than
    my `last_read_at`) — so the returned number is the number of conversations
    that really went quiet, not the number of rooms I am in.

    No `read` frame is published, unlike the single-room path. This is
    housekeeping on my own rail, and fanning one frame per room would turn one
    click into a burst that wakes every member of every room I belong to. A
    receipt that lags until somebody reopens the room is the cheaper cost, and it
    heals itself.
    """
    user_id = current_user_id()
    async with async_session() as db:
        now = datetime.now(timezone.utc)
        unread_here = (
            select(Message.id)
            .where(
                Message.room_id == RoomMember.room_id,
                Message.deleted_at.is_(None),
                Message.author_id != user_id,
                in_channel(),
                or_(
                    RoomMember.last_read_at.is_(None),
                    Message.created_at > RoomMember.last_read_at,
                ),
            )
            .correlate(RoomMember)
            .exists()
        )
        result = await db.execute(
            update(RoomMember)
            .where(RoomMember.user_id == user_id, unread_here)
            .values(last_read_at=now)
        )
        await alerts.nudge(db, [user_id])
        await db.commit()
    return jsonify({"status": "ok", "rooms": result.rowcount or 0}), 200


# ---------------------------------------------------------------- per-user prefs

@chat_bp.route("/rooms/<uuid:room_id>/pin", methods=["POST"])
@require_auth
async def set_pin(room_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    pinned = bool(payload.get("pinned"))
    async with async_session() as db:
        membership = await _membership(db, room_id, user_id)
        if membership is None:
            return jsonify({"error": "not_a_member"}), 403
        if pinned:
            if membership.pin_order is None:
                # Append after the user's current pins.
                top = await db.scalar(
                    select(func.max(RoomMember.pin_order)).where(
                        RoomMember.user_id == user_id, RoomMember.pin_order.isnot(None)
                    )
                )
                membership.pin_order = (top or 0) + 1
        else:
            membership.pin_order = None
        await db.commit()
    return jsonify({"status": "ok", "pinned": pinned}), 200


@chat_bp.route("/rooms/pins/reorder", methods=["POST"])
@require_auth
async def reorder_pins():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    ordered = payload.get("ordered_ids") or []
    async with async_session() as db:
        # Restrict to the caller's actually-pinned rooms (ignore anything else).
        pinned = (
            await db.execute(
                select(RoomMember).where(
                    RoomMember.user_id == user_id, RoomMember.pin_order.isnot(None)
                )
            )
        ).scalars().all()
        by_room = {str(m.room_id): m for m in pinned}
        idx = 0
        for rid in ordered:
            m = by_room.get(str(rid))
            if m is not None:
                m.pin_order = idx
                idx += 1
        await db.commit()
    return jsonify({"status": "ok"}), 200


@chat_bp.route("/rooms/<uuid:room_id>/notify-level", methods=["POST"])
@require_auth
async def set_notify_level(room_id):
    """How much this room may interrupt this member: all | mentions | none.

    Replaced POST /mute outright (no compatibility shim is kept): `none` is
    what `muted: true` used to mean, and the other two are the settings a
    boolean could not express."""
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    level = str(payload.get("level") or "")
    if level not in LEVELS:
        return jsonify({"error": "invalid_level"}), 400
    async with async_session() as db:
        membership = await _membership(db, room_id, user_id)
        if membership is None:
            return jsonify({"error": "not_a_member"}), 403
        membership.notify_level = level
        await db.commit()
    return jsonify({"status": "ok", "notify_level": level}), 200


@chat_bp.route("/rooms/<uuid:room_id>/membership", methods=["DELETE"])
@require_auth
async def leave_room(room_id):
    user_id = current_user_id()
    async with async_session() as db:
        room = await db.get(Room, room_id)
        if room is None:
            return jsonify({"error": "not_found"}), 404
        # You leave the thing you joined, never a room that came with it.
        #
        # Two ways a room can have come with something, and neither of them is
        # a room this member was ever asked about. Letting either one be left
        # individually is destructive AND one-way: nothing re-adds anybody, so
        # the room is gone for good and no surface anywhere offers a way back.
        # It also makes the granting mechanism a lie — a space membership is
        # supposed to be the whole answer to "who is in here", and a per-room
        # opt-out turns that into the set minus an invisible subtraction.
        #
        # `notify_level` is the real control, and it is the one people actually
        # want: "stop interrupting me" without "stop belonging".
        if room.auto_join:
            return jsonify({
                "error": "mandatory_room",
                "detail": "Everyone's in this one. You can silence it instead.",
            }), 403
        if room.group_id is not None:
            space = await db.scalar(select(Group.name).where(Group.id == room.group_id))
            return jsonify({
                "error": "channel_of_space",
                "detail": (
                    f"This channel comes with {space or 'the space'}. "
                    f"Leave the space to leave its channels, or silence this one."
                ),
                "group_id": str(room.group_id),
                "group_name": space,
            }), 403
        membership = await _membership(db, room_id, user_id)
        if membership is None:
            return jsonify({"error": "not_a_member"}), 403
        await db.delete(membership)
        await db.commit()
    return jsonify({"status": "left"}), 200
