"""What an `@` can name: people, and the roles that accept being named.

A separate endpoint from `/api/users/search` rather than a widening of it. That
one also feeds the group member-add picker on Android, where a role in the
results would be a bug rather than a feature — the two pickers look alike and
are asking different questions.

**Roles come first in the list.** There are few of them and many people, so a
role would otherwise be pushed off the end by the eight names that matched, and
a feature nobody sees offered is a feature nobody knows exists. That
discoverability is the reason role mentions are worth having at all:
`@moderators` only helps if people find out they can type it.
"""
from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.blocks.service import blocked_ids
from roundtable.models import async_session
from roundtable.models.role import Role
from roundtable.models.user import User
from roundtable.users.loaders import like_pattern, name_match

mentions_bp = Blueprint("mentions", __name__, url_prefix="/api/mentions")

# Enough to choose from without covering the message being written.
PEOPLE_LIMIT = 8
ROLE_LIMIT = 4


@mentions_bp.route("/search", methods=["GET"])
@require_auth
async def search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"items": []}), 200

    async with async_session() as db:
        roles = (
            await db.execute(
                select(Role)
                .where(Role.mentionable.is_(True), Role.name.ilike(like_pattern(q), escape="\\"))
                .order_by(Role.position.desc(), Role.name)
                .limit(ROLE_LIMIT)
            )
        ).scalars().all()

        # Somebody you blocked shouldn't be offered as a person to address.
        # Roles are not filtered: a role is not a person, and its membership is
        # resolved at send time — where the block still applies, because
        # notify_many drops anyone who blocked the sender.
        hidden = await blocked_ids(db, current_user_id())
        stmt = select(User).where(name_match(q))
        if hidden:
            stmt = stmt.where(User.id.notin_(hidden))
        people = (
            await db.execute(stmt.order_by(User.display_name).limit(PEOPLE_LIMIT))
        ).scalars().all()

    return jsonify({
        "items": [
            {"type": "role", "id": str(r.id), "label": r.name, "color": r.color} for r in roles
        ] + [
            {
                "type": "user",
                "id": str(u.id),
                "label": u.display_name,
                "handle": u.handle,
                "avatar_path": u.avatar_path,
            }
            for u in people
        ],
    }), 200
