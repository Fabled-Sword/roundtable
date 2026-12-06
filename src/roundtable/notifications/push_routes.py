from quart import Blueprint, jsonify, request
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.models import async_session
from roundtable.models.push_subscription import PushSubscription
from roundtable.notifications.push import application_server_key

push_bp = Blueprint("push", __name__, url_prefix="/api/push")


@push_bp.route("/vapid_public_key", methods=["GET"])
async def vapid_public_key():
    return jsonify({"key": await application_server_key()}), 200


@push_bp.route("/subscribe", methods=["POST"])
@require_auth
async def subscribe():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    endpoint = payload.get("endpoint")
    keys = payload.get("keys") or {}
    if not endpoint or not keys.get("p256dh") or not keys.get("auth"):
        return jsonify({"error": "invalid_subscription"}), 400

    values = {
        "user_id": user_id,
        "channel": "webpush",
        "endpoint": endpoint,
        "p256dh": keys["p256dh"],
        "auth_key": keys["auth"],
        "user_agent": request.headers.get("User-Agent"),
    }
    # Re-subscribing the same endpoint refreshes its keys (uq_push_user_endpoint).
    stmt = pg_insert(PushSubscription).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "endpoint"],
        set_={"p256dh": values["p256dh"], "auth_key": values["auth_key"], "channel": "webpush"},
    )
    async with async_session() as db:
        await db.execute(stmt)
        await db.commit()
    return jsonify({"status": "ok"}), 201


@push_bp.route("/unsubscribe", methods=["POST"])
@require_auth
async def unsubscribe():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    endpoint = payload.get("endpoint")
    if not endpoint:
        return jsonify({"error": "missing_endpoint"}), 400
    async with async_session() as db:
        await db.execute(
            delete(PushSubscription).where(
                PushSubscription.user_id == user_id, PushSubscription.endpoint == endpoint
            )
        )
        await db.commit()
    return jsonify({"status": "ok"}), 200
