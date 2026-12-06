"""Member-facing community rules. The ordered rule list is readable by any
authenticated member; /ack records that the caller has seen the current version
so the on-change resurface banner can stand down."""
from quart import Blueprint, jsonify
from sqlalchemy import select

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.community_rule import CommunityRule
from roundtable.models.user import User

rules_bp = Blueprint("rules", __name__, url_prefix="/api/rules")


@rules_bp.route("", methods=["GET"])
@require_auth
async def list_rules():
    user_id = current_user_id()
    async with async_session() as db:
        rules = (
            await db.execute(
                select(CommunityRule).order_by(CommunityRule.position, CommunityRule.created_at)
            )
        ).scalars().all()
        settings = await get_settings(db)
        user = await db.get(User, user_id)
        needs_ack = bool(user and user.rules_ack_version < settings.rules_version)
        return jsonify({
            "items": [r.to_dict() for r in rules],
            "version": settings.rules_version,
            "needs_ack": needs_ack,
        }), 200


@rules_bp.route("/ack", methods=["POST"])
@require_auth
async def ack_rules():
    user_id = current_user_id()
    async with async_session() as db:
        settings = await get_settings(db)
        user = await db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        user.rules_ack_version = settings.rules_version
        await db.commit()
        return jsonify({"version": settings.rules_version, "needs_ack": False}), 200
