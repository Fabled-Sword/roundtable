"""Public edit-history endpoint for any of the four content types.

The version chain = past revisions (oldest first) + the current live body. It's
readable by any member while the content is live; once deleted, the history is
hidden from everyone but the author and moderators."""
from quart import Blueprint, jsonify
from sqlalchemy import select

from roundtable.auth.capabilities import has_capability
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.models import async_session
from roundtable.models.chat import Message
from roundtable.models.post import Post
from roundtable.models.revision import ContentRevision
from roundtable.models.user import User
from roundtable.posts.audience import can_read_target
from roundtable.users.loaders import load_users_by_ids
from roundtable.conversations.service import announce_promotion

content_bp = Blueprint("content", __name__, url_prefix="/api")

_TARGET_MODELS = {
    "post": Post,
    "message": Message,
}


# Reading something's history needs the same standing as reading the thing —
# a promotion's history is its titles, a message's history is its bodies. Both
# arms were missing entirely once (an id was enough), and the rule now lives in
# posts.audience.can_read_target so reactions answer to the same one.


@content_bp.route("/history/<target_type>/<uuid:target_id>", methods=["GET"])
@require_auth
async def history(target_type, target_id):
    user_id = current_user_id()
    model = _TARGET_MODELS.get(target_type)
    if model is None:
        return jsonify({"error": "invalid_target_type"}), 404

    async with async_session() as db:
        target = await db.get(model, target_id)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        if not await can_read_target(db, target_type, target, user_id):
            return jsonify({"error": "not_found"}), 404
        # Deletion hides the content — and its history — from everyone but the
        # author and moderators.
        if target.deleted_at is not None:
            is_mod = await has_capability(db, user_id, "moderate_content")
            if str(target.author_id) != str(user_id) and not is_mod:
                return jsonify({"error": "forbidden"}), 403

        revs = (
            await db.execute(
                select(ContentRevision)
                .where(
                    ContentRevision.target_type == target_type,
                    ContentRevision.target_id == target_id,
                )
                .order_by(ContentRevision.created_at.asc())
            )
        ).scalars().all()

        author_ids = {target.author_id} | {r.author_id for r in revs}
        authors = await load_users_by_ids(db, author_ids)

        def version(body_html, ts, author_id, current):
            a = authors.get(author_id)
            return {
                "body_html": body_html,
                "at": ts.isoformat() if ts else None,
                "author": a.to_public_dict() if a else None,
                "current": current,
            }

        items = [version(r.body_html, r.created_at, r.author_id, False) for r in revs]
        live_ts = getattr(target, "edited_at", None) or target.created_at
        items.append(version(target.body_html, live_ts, target.author_id, True))

    return jsonify({"items": items}), 200


@content_bp.route("/restore/<target_type>/<uuid:target_id>", methods=["POST"])
@require_auth
async def restore(target_type, target_id):
    """Undelete soft-deleted content. A moderator can restore anything; an author
    can restore only content they removed themselves (a mod's removal stays)."""
    user_id = current_user_id()
    model = _TARGET_MODELS.get(target_type)
    if model is None:
        return jsonify({"error": "invalid_target_type"}), 404

    async with async_session() as db:
        target = await db.get(model, target_id)
        if target is None or target.deleted_at is None:
            return jsonify({"error": "not_found"}), 404
        is_mod = await has_capability(db, user_id, "moderate_content")
        own_self_delete = (
            str(target.author_id) == str(user_id)
            and target.deleted_by_id is not None
            and str(target.deleted_by_id) == str(user_id)
        )
        if not (is_mod or own_self_delete):
            return jsonify({"error": "forbidden"}), 403

        target.deleted_at = None
        target.deleted_by_id = None
        if target_type == "post":
            await announce_promotion(db, target.id, live=True)
        await db.commit()
    return jsonify({"status": "restored"}), 200
