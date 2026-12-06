"""The stream: reading posts, and removing your own.

There is no authoring here. A post is not something you write — it is a chat
message someone promoted, so the only way one comes into existence is
`POST /api/promotions`. This blueprint is read-only apart
from the author's own delete.
"""
from datetime import datetime, timezone

import uuid

from quart import Blueprint, jsonify, request
from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.dialects.postgresql import INTERVAL

from roundtable.auth.capabilities import has_capability
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.content.cursor import decode_cursor, encode_cursor
from roundtable.blocks.service import blocked_ids
from roundtable.models import async_session
from roundtable.models.chat import Message, RoomMember
from roundtable.models.content_score import ContentScore
from roundtable.engagement.config import load_engagement_config
from roundtable.models.group import Group, GroupMember
from roundtable.models.post import Post
from roundtable.models.tag import PostTag, Tag
from roundtable.models.user import User
from roundtable.promotions.routes import load_promotions, origin_of, preview_replies
from roundtable.models.post_promotion import PostPromotion
from roundtable.posts.aggregate import reaction_summaries
from roundtable.posts.audience import can_read_post, pushable_to
from roundtable.chat.serialize import serialize_message
from roundtable.posts.serialize import serialize_post
from roundtable.tags.service import normalize_tag, tags_for_posts
from roundtable.users.loaders import load_users_by_ids
from roundtable.conversations.service import announce_promotion

posts_bp = Blueprint("posts", __name__, url_prefix="/api/posts")

# Feed page size; we fetch PAGE_SIZE+1 to detect whether more rows follow.
PAGE_SIZE = 30


def _rank_expr(cfg):
    """Where a thread sits in the stream: its own recency, nudged FORWARD by how
    much the community is resonating with it.

    Deliberately a shift in time rather than a separate score column, for three
    reasons. It keeps the ordering key a timestamp, so keyset pagination still
    works on `(key, id)` exactly as before. It bounds the effect — the boost is
    capped, so a resonating thread can outrank a quiet one from this morning but
    a genuinely new post still leads, and the stream keeps feeling live rather
    than frozen around whatever peaked yesterday. And it never moves anything
    backward, so ranking cannot bury a thread: it changes order, never
    inclusion.

    Not indexed. The community is small and the feed page is 30 rows, so the
    planner's sort is cheaper than maintaining an expression index whose value
    every row changes on each engagement recompute anyway.
    """
    hot = func.coalesce(ContentScore.hot_score, 0.0)
    boost_seconds = func.least(
        hot * cfg.feed_boost_hours_per_point, cfg.feed_boost_max_hours
    ) * 3600.0
    # make_interval(years, months, weeks, days, hours, mins, secs) — seconds is
    # the only double-precision slot, so the boost goes there to keep it exact.
    # type_=INTERVAL matters: without it the function is NullType, `timestamptz
    # + NullType` doesn't resolve to a datetime, and the keyset comparison then
    # sends its bind params untyped for Postgres to guess at.
    boost = func.make_interval(0, 0, 0, 0, 0, 0, boost_seconds, type_=INTERVAL)
    return Post.last_activity_at + boost




@posts_bp.route("", methods=["GET"])
@require_auth
async def feed():
    # No public/unauthenticated access in Phase 1 (spec): the feed requires login.
    user_id = current_user_id()

    cursor_raw = request.args.get("cursor")
    cursor = decode_cursor(cursor_raw) if cursor_raw else None
    group_param = request.args.get("group")
    tag_param = request.args.get("tag")
    room_param = request.args.get("room")

    async with async_session() as db:
        if group_param:
            # A single group's stream — members only, whatever its visibility.
            # Every post here is a promotion of one of the group's channels, and
            # a channel's conversation belongs to the people in the space. A
            # public group is listed in the directory; its transcripts are still
            # for its members.
            try:
                gid = uuid.UUID(group_param)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_group"}), 400
            group = await db.get(Group, gid)
            if group is None:
                return jsonify({"error": "not_found"}), 404
            member = await db.scalar(
                select(GroupMember.id).where(
                    GroupMember.group_id == gid, GroupMember.user_id == user_id
                )
            )
            if member is None:
                return jsonify({"error": "forbidden"}), 403
            scope = Post.group_id == gid
        else:
            # The main feed IS the push surface, so it uses the shared
            # membership-minus-mute predicate rather than its own copy.
            scope = pushable_to(user_id)

        # Author sees their own removed posts (muted); others don't. Moderators
        # review arbitrary removed posts via the reports queue, not the home feed.
        stmt = (
            select(Post)
            .where((Post.deleted_at.is_(None)) | (Post.author_id == user_id))
            .where(scope)
        )
        # Dropped, not tombstoned. The stream is a place you browse rather than a
        # conversation you follow, so a gap costs nothing to read — and a row
        # saying "someone you blocked promoted something" is the notification a
        # block exists to stop.
        hidden = await blocked_ids(db, user_id)
        if hidden:
            stmt = stmt.where(Post.author_id.notin_(hidden))
        # PURPOSE filter — intersects with the audience scope above.
        tag_label = normalize_tag(tag_param) if tag_param else None
        if tag_label:
            stmt = stmt.where(
                Post.id.in_(
                    select(PostTag.post_id)
                    .join(Tag, Tag.id == PostTag.tag_id)
                    .where(Tag.label == tag_label)
                )
            )
        # ORIGIN filter — only threads that landed from this channel. Gated on
        # membership so it can't be used to enumerate a room you're not in;
        # a non-member simply gets an empty stream, same as any other
        # filter that matches nothing.
        if room_param:
            try:
                room_uuid = uuid.UUID(room_param)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_room"}), 400
            in_room = await db.scalar(
                select(RoomMember.id).where(
                    RoomMember.room_id == room_uuid, RoomMember.user_id == user_id
                )
            )
            if in_room is None:
                return jsonify({"items": [], "next_cursor": None}), 200
            stmt = stmt.where(
                Post.id.in_(
                    select(PostPromotion.post_id).where(PostPromotion.room_id == room_uuid)
                )
            )
        # Resonance folded INTO the ordering rather than sitting in a sidecar
        # above it: density over curation. Ranking moves
        # a thread's position, never its inclusion — the stream still shows
        # everything in scope, in a different order.
        cfg = await load_engagement_config(db)
        rank_at = _rank_expr(cfg)
        stmt = stmt.outerjoin(
            ContentScore,
            and_(ContentScore.target_type == "post", ContentScore.target_id == Post.id),
        )
        if cursor is not None:
            cra, cid = cursor
            # Keyset pagination: strictly "after" the cursor in (rank_at, id)
            # DESC order. The expression is repeated rather than referenced by
            # label because Postgres doesn't allow a SELECT alias in WHERE.
            stmt = stmt.where(tuple_(rank_at, Post.id) < tuple_(cra, cid))
        stmt = stmt.order_by(rank_at.desc(), Post.id.desc()).limit(PAGE_SIZE + 1)
        # rank_at rides along so the cursor is the value actually ordered on;
        # deriving it again in Python would risk drifting from the SQL.
        rows = (await db.execute(stmt.add_columns(rank_at.label("rank_at")))).all()

        has_more = len(rows) > PAGE_SIZE
        rows = rows[:PAGE_SIZE]
        posts = [r[0] for r in rows]
        items = await serialize_feed(db, posts, user_id)
        next_cursor = encode_cursor(rows[-1].rank_at, posts[-1].id) if has_more and rows else None

    return jsonify({"items": items, "next_cursor": next_cursor}), 200


async def serialize_feed(db, posts: list[Post], viewer_id) -> list[dict]:
    """Batch-load authors / media / reactions for a page of posts."""
    if not posts:
        return []
    post_ids = [p.id for p in posts]
    author_ids = {p.author_id for p in posts}
    author_ids |= {p.deleted_by_id for p in posts if p.deleted_at is not None and p.deleted_by_id}

    authors = await load_users_by_ids(db, author_ids)
    reactions = await reaction_summaries(db, post_ids, viewer_id)
    # Group attribution for any group posts on this page (one query).
    group_ids = {p.group_id for p in posts if p.group_id}
    groups = (
        {g.id: g for g in (await db.execute(select(Group).where(Group.id.in_(group_ids)))).scalars().all()}
        if group_ids
        else {}
    )
    tags_map = await tags_for_posts(db, post_ids)
    # Promotion blocks (room slice + anchor + transcript preview). Every post
    # has one — a post IS a promoted message — so this is not filtered by
    # kind; load_promotions simply returns nothing for a row that lacks its
    # block, which would be a broken row rather than another kind of post.
    promotions = await load_promotions(db, post_ids, viewer_id)

    return [
        serialize_post(
            p,
            authors.get(p.author_id),
            reactions=reactions.get(p.id, []),
            removed_by=authors.get(p.deleted_by_id),
            group=groups.get(p.group_id),
            tags=tags_map.get(p.id, []),
            promotion=promotions.get(p.id),
            origin=origin_of(promotions.get(p.id)),
        )
        for p in posts
    ]


@posts_bp.route("/<uuid:post_id>", methods=["GET"])
@require_auth
async def get_post(post_id):
    async with async_session() as db:
        post = await db.get(Post, post_id)
        if post is None:
            return jsonify({"error": "not_found"}), 404
        viewer_id = current_user_id()
        # A promotion carries its channel's transcript, so reading one by id is
        # reading that conversation: a group's channel reaches that group's
        # members. This route had NO audience check at
        # all and no auth — a post id was enough for anyone, signed in or not,
        # to read a private group's exchange. 404 rather than 403 on purpose:
        # see can_read_post.
        if not await can_read_post(db, post, viewer_id):
            return jsonify({"error": "not_found"}), 404
        # A removed post is reviewable only by its author or a moderator.
        if post.deleted_at is not None:
            is_mod = await has_capability(db, viewer_id, "moderate_content") if viewer_id else False
            if viewer_id is None or (str(post.author_id) != str(viewer_id) and not is_mod):
                return jsonify({"error": "not_found"}), 404
        author = await db.get(User, post.author_id)
        removed_by = (
            await db.get(User, post.deleted_by_id)
            if post.deleted_at is not None and post.deleted_by_id
            else None
        )
        reactions = await reaction_summaries(db, [post.id], viewer_id)
        group = await db.get(Group, post.group_id) if post.group_id else None
        post_tags = await tags_for_posts(db, [post.id])
        promotions = await load_promotions(db, [post.id], viewer_id)
        result = serialize_post(
            post, author,
            reactions=reactions.get(post.id, []),
            removed_by=removed_by,
            group=group,
            tags=post_tags.get(post.id, []),
            promotion=promotions.get(post.id),
            origin=origin_of(promotions.get(post.id)),
        )
    return jsonify(result), 200


# Replies per page on the post page. Oldest first, so a page reads as the
# conversation went; the card shows the newest few.
REPLIES_PAGE = 50


@posts_bp.route("/<uuid:post_id>/replies", methods=["GET"])
@require_auth
async def list_post_replies(post_id):
    """The replies on a post, oldest first, paged with `cursor`.

    Readable by anyone who may read the post; answering is for members of the
    room it was promoted from (the send path checks that). A deleted reply is
    left out rather than tombstoned, as in a message's gathered replies; a
    blocked author's reply stays, marked, so the replies around it still make
    sense.
    """
    viewer_id = current_user_id()
    cursor_raw = request.args.get("cursor")
    cursor = decode_cursor(cursor_raw) if cursor_raw else None
    async with async_session() as db:
        post = await db.get(Post, post_id)
        if post is None or post.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if not await can_read_post(db, post, viewer_id):
            return jsonify({"error": "not_found"}), 404
        stmt = select(Message).where(
            Message.thread_post_id == post_id, Message.deleted_at.is_(None)
        )
        if cursor is not None:
            cts, cid = cursor
            stmt = stmt.where(tuple_(Message.created_at, Message.id) > tuple_(cts, cid))
        rows = list(
            (
                await db.execute(
                    stmt.order_by(Message.created_at, Message.id).limit(REPLIES_PAGE + 1)
                )
            ).scalars().all()
        )
        has_more = len(rows) > REPLIES_PAGE
        rows = rows[:REPLIES_PAGE]
        authors = await load_users_by_ids(db, {m.author_id for m in rows})
        reactions = await reaction_summaries(db, [m.id for m in rows], viewer_id, target_type="message")
        quoted = await preview_replies(db, rows)
        hidden = await blocked_ids(db, viewer_id)
        items = [
            serialize_message(
                m, authors.get(m.author_id), reactions.get(m.id, []), quoted.get(m.id),
                blocked=m.author_id in hidden,
            )
            for m in rows
        ]
        next_cursor = encode_cursor(rows[-1].created_at, rows[-1].id) if has_more else None
    return jsonify({"items": items, "next_cursor": next_cursor}), 200


@posts_bp.route("/<uuid:post_id>", methods=["DELETE"])
@require_auth
async def delete_post(post_id):
    """Author soft-deletes their own post. (Admin hard-delete is /api/admin/posts.)"""
    user_id = current_user_id()
    async with async_session() as db:
        post = await db.get(Post, post_id)
        if post is None or post.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if str(post.author_id) != str(user_id):
            return jsonify({"error": "forbidden"}), 403
        post.deleted_at = datetime.now(timezone.utc)
        post.deleted_by_id = user_id
        await announce_promotion(db, post.id, live=False)
        await db.commit()
    return jsonify({"status": "deleted"}), 200
