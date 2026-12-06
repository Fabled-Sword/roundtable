"""Suspension appeals — a suspended member asking to be let back in.

Filed from a real session. A suspended member signs in like anybody else and is
confined to their own profile (see auth.exile), so a cookie proves who is
asking and the appeal form sits directly under the decision it argues with.

A session rather than an email and password, because an SSO-only member has no
password, and the way out of a suspension must be open to them too.

A valid appeal notifies moderators, who review it from the admin Appeals tab.
"""
from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.capabilities import moderator_ids
from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.auth.suspension import is_suspended
from roundtable.models import async_session
from roundtable.models.appeal import Appeal
from roundtable.notifications.emit import notify_many
from roundtable.models.user import User
from roundtable.notifications.push import schedule_push

appeal_bp = Blueprint("appeal", __name__, url_prefix="/api")

MESSAGE_MAX = 2000


@appeal_bp.route("/appeal", methods=["POST"])
@require_auth
async def submit_appeal():
    payload = await request.get_json(silent=True) or {}
    message = (payload.get("message") or "").strip()
    if not message:
        return jsonify({"error": "message_required"}), 400
    if len(message) > MESSAGE_MAX:
        return jsonify({"error": "message_too_long"}), 413

    async with async_session() as db:
        user = await db.get(User, current_user_id())
        if user is None:
            return jsonify({"error": "not_found"}), 404
        # Still checked, even though only a suspended session can normally
        # reach here: this is the one write the exile gate lets through, so it
        # is the one that must not become a way for anybody else to file.
        if not is_suspended(user.suspended_at, user.suspended_until):
            return jsonify({"error": "not_suspended"}), 400
        # One open appeal at a time — re-filing returns the existing one.
        existing = await db.scalar(
            select(Appeal).where(Appeal.user_id == user.id, Appeal.status == "open").limit(1)
        )
        if existing is not None:
            return jsonify({"status": "already_submitted"}), 200

        appeal = Appeal(user_id=user.id, message=message)
        db.add(appeal)
        await db.flush()
        recipients = [m for m in await moderator_ids(db) if str(m) != str(user.id)]
        await notify_many(db, recipients, kind="appeal", source_type="appeal",
                          source_id=appeal.id, actor_id=user.id)
        await db.commit()
    schedule_push([str(m) for m in recipients], "Suspension appeal", "", "/admin?tab=appeals")
    return jsonify({"status": "submitted"}), 201
