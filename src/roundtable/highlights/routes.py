"""Highlight endpoints — vouch for a post, take a vouch back, read the surface.

Write access follows the post's audience (`service.can_highlight`); read access
follows the shared push predicate, so a highlight never travels further than an
ordinary post from the same place. Promoted material reaches people only through spaces they are in.
"""
import uuid

from quart import Blueprint, jsonify, request
from sqlalchemy import delete, select

from roundtable.auth.capabilities import has_capability
from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.engagement.config import load_engagement_config
from roundtable.highlights import service
from roundtable.models import async_session
from roundtable.models.group import GroupMember
from roundtable.models.post import Post
from roundtable.models.post_highlight import PostHighlight
from roundtable.models.user import User
from roundtable.posts.routes import serialize_feed

highlights_bp = Blueprint("highlights", __name__, url_prefix="/api")

# The review surface is meant to be finishable. The cap on active highlights
# already bounds this; the limit is here so a misconfigured cap can't turn the
# surface into a scroll.
DEFAULT_LIMIT = 5
MAX_LIMIT = 20


@highlights_bp.route("/posts/<uuid:post_id>/highlight", methods=["POST"])
@require_auth
async def create(post_id: uuid.UUID):
    """Vouch for a post: put it in the review surface of everyone it reaches."""
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    reason = payload.get("reason")
    if reason is not None and not isinstance(reason, str):
        return jsonify({"error": "invalid_reason"}), 400

    async with async_session() as db:
        post = await db.get(Post, post_id)
        if post is None or post.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if not await service.can_highlight(db, user_id, post):
            return jsonify({"error": "forbidden"}), 403

        now = service.now_utc()
        if await service.active_for_post(db, post_id, now) is not None:
            return jsonify({"error": "already_highlighted"}), 409

        cfg = await load_engagement_config(db)
        if await service.active_count(db, now) >= cfg.highlight_max_active:
            # A hard stop rather than evicting the oldest: which highlight to
            # drop is a judgment call, and silently un-vouching for someone
            # else's pick is not this endpoint's to make.
            return jsonify({"error": "highlight_cap_reached"}), 409

        # A lapsed highlight on this post still occupies the unique constraint,
        # so clear it before inserting rather than colliding on re-highlight.
        await db.execute(delete(PostHighlight).where(PostHighlight.post_id == post_id))
        row = service.highlight(db, post, user_id, reason, cfg, now)
        await db.commit()
        await db.refresh(row)

        posts = await serialize_feed(db, [post], user_id)
        by = await db.get(User, user_id)
        item = service.serialize(row, by, posts[0])
        # Whoever could set it can take it back, so the card renders complete
        # straight from this response — same shape the listing returns.
        item["can_remove"] = True
    return jsonify(item), 201


@highlights_bp.route("/posts/<uuid:post_id>/highlight", methods=["DELETE"])
@require_auth
async def remove(post_id: uuid.UUID):
    """Take a highlight down.

    Open to anyone who could have set it, NOT only to whoever did — teardown
    should be one click by whoever notices, not a hunt for the person
    responsible. Idempotent: removing an absent highlight is a success.
    """
    user_id = current_user_id()
    async with async_session() as db:
        post = await db.get(Post, post_id)
        if post is None:
            return jsonify({"error": "not_found"}), 404
        if not await service.can_highlight(db, user_id, post):
            return jsonify({"error": "forbidden"}), 403
        await db.execute(delete(PostHighlight).where(PostHighlight.post_id == post_id))
        await db.commit()
    return jsonify({"ok": True}), 200


@highlights_bp.route("/highlights", methods=["GET"])
@require_auth
async def listing():
    """Live highlights for this viewer, for the review surface.

    Unpaginated, like `/api/bursts/missed` and for the same reason: the answer
    to "I don't have time to catch up" is a short honest list, not an endless
    one. Each item carries `can_remove` so a moderator can act inline.
    """
    user_id = current_user_id()
    try:
        limit = min(MAX_LIMIT, max(1, int(request.args.get("limit", DEFAULT_LIMIT))))
    except (ValueError, TypeError):
        limit = DEFAULT_LIMIT

    async with async_session() as db:
        rows = await service.visible_highlights(db, user_id, service.now_utc(), limit)
        if not rows:
            return jsonify({"items": []}), 200

        posts = await serialize_feed(db, [post for _h, post, _u in rows], user_id)
        by_id = {p["id"]: p for p in posts}
        # One capability check for the page: a content moderator can clear any
        # of these. Group owners get the affordance on their own group's items.
        is_mod = await has_capability(db, user_id, "moderate_content")
        owned_groups = set()
        if not is_mod:
            owned_groups = {
                gid
                for gid in (
                    await db.execute(
                        select(GroupMember.group_id).where(
                            GroupMember.user_id == user_id, GroupMember.role == "owner"
                        )
                    )
                ).scalars().all()
            }

        items = []
        for row, post, by in rows:
            serialized = by_id.get(str(post.id))
            if serialized is None:
                continue
            item = service.serialize(row, by, serialized)
            item["can_remove"] = is_mod or (
                post.group_id is not None and post.group_id in owned_groups
            )
            items.append(item)
    return jsonify({"items": items}), 200
