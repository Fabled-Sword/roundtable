"""Burst endpoints: what you missed, and what's worth promoting.

Both read from `chat_bursts`, which the engagement job maintains — nothing here
computes anything expensive, and nothing here writes. Promotion stays a human
act through `POST /api/promotions`; these routes only ever point at a stretch of
conversation and say "this one."
"""
import uuid

from quart import Blueprint, jsonify, request

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.bursts import service
from roundtable.conversations import service as convo_service
from roundtable.engagement.config import load_engagement_config
from roundtable.models import async_session

bursts_bp = Blueprint("bursts", __name__, url_prefix="/api/bursts")

DEFAULT_LIMIT = 6
MAX_LIMIT = 25


@bursts_bp.route("/missed", methods=["GET"])
@require_auth
async def missed():
    """Conversations worth catching up on, ranked for this viewer.

    Deliberately not paginated: the answer to "I don't have time to catch up" is
    a short, honest list, not an infinite one. If it doesn't fit on a screen it
    has stopped solving the problem it exists for.
    """
    user_id = current_user_id()
    try:
        limit = min(MAX_LIMIT, max(1, int(request.args.get("limit", DEFAULT_LIMIT))))
    except (ValueError, TypeError):
        limit = DEFAULT_LIMIT

    async with async_session() as db:
        cfg = await load_engagement_config(db)
        items = await service.ranked_bursts(db, user_id, cfg, limit)
    return jsonify({"items": items}), 200


@bursts_bp.route("/nomination", methods=["GET"])
@require_auth
async def nomination():
    """The one conversation in a room worth offering to promote, if any."""
    user_id = current_user_id()
    try:
        room_id = uuid.UUID(str(request.args.get("room", "")))
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_room"}), 400

    async with async_session() as db:
        # Same gate as reading the room: a burst is a window onto it.
        if not await convo_service.can_read_room(db, room_id, user_id):
            return jsonify({"error": "forbidden"}), 403
        cfg = await load_engagement_config(db)
        item = await service.top_nomination(db, user_id, room_id, cfg)
    return jsonify({"item": item}), 200
