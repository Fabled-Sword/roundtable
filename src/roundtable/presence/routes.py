"""Member roster for the home right-rail.

One endpoint: the full member directory annotated with presence — who is online
now, and for everyone else how long ago they were last seen. Online is derived
from the same heartbeat window as the chat presence dots (chat.presence), so the
two surfaces never disagree. Ordered online-first, then most-recently-seen, so
the client can paint it directly; it re-sorts live as presence events land.
"""
from datetime import datetime, timezone

from quart import Blueprint, jsonify
from sqlalchemy import case, nullslast, select

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.chat.presence import ONLINE_WINDOW
from roundtable.models import async_session
from roundtable.models.user import User

presence_bp = Blueprint("presence", __name__, url_prefix="/api/presence")


@presence_bp.route("/roster", methods=["GET"])
@require_auth
async def roster():
    cutoff = datetime.now(timezone.utc) - ONLINE_WINDOW
    online_flag = case((User.last_seen_at > cutoff, 1), else_=0)
    async with async_session() as db:
        users = (
            await db.execute(
                select(User)
                .where(User.suspended_at.is_(None))
                .order_by(
                    online_flag.desc(),
                    nullslast(User.last_seen_at.desc()),
                    User.display_name.asc(),
                )
            )
        ).scalars().all()
        items = [
            {
                "id": str(u.id),
                "display_name": u.display_name,
                "handle": u.handle,
                "avatar_path": u.avatar_path,
                "status_text": u.status_text,
                "last_seen_at": u.last_seen_at.isoformat() if u.last_seen_at else None,
                "online": u.last_seen_at is not None and u.last_seen_at > cutoff,
            }
            for u in users
        ]
    return jsonify({"users": items}), 200
