import uuid
from datetime import datetime, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import func, select, tuple_, update

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.content.cursor import decode_cursor, encode_cursor
from roundtable.models import async_session
from roundtable.models.badge import Badge
from roundtable.models.chat import Message, Room, RoomAutoRole
from roundtable.models.group import Group
from roundtable.models.member_stats import MemberStats
from roundtable.models.notification import Notification
from roundtable.models.role import Role
from roundtable.models.user import User
from roundtable.users.loaders import load_users_by_ids

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")
PAGE_SIZE = 30


async def _links(db, rows: list[Notification]) -> dict:
    """Resolve a click-through link per notification: posts → the post, chat
    messages → the MESSAGE inside its room (which needs a lookup for the room).

    Rows whose source_type is 'comment' resolve to None and simply mark read on
    tap: there is no comment left to open."""
    message_ids = [n.source_id for n in rows if n.source_type == "message"]
    message_room = {}
    message_post = {}
    if message_ids:
        found = (
            await db.execute(
                select(Message.id, Message.room_id, Message.thread_post_id).where(
                    Message.id.in_(message_ids)
                )
            )
        ).all()
        message_room = {mid: rid for mid, rid, _post in found}
        message_post = {mid: post for mid, _rid, post in found if post is not None}
    out = {}
    for n in rows:
        if n.source_type == "post":
            out[n.id] = f"/posts/{n.source_id}"
        elif n.source_type == "message":
            rid = message_room.get(n.source_id)
            post_id = message_post.get(n.source_id)
            # ?m= carries the message itself. Landing on the room alone left
            # somebody told "Alice mentioned you" at the bottom of a busy
            # channel, hunting for the thing they were notified about — and a
            # mention from 200 messages ago is not even on the first page.
            # A reply on a post lives on the post, not in the channel.
            if post_id is not None:
                out[n.id] = f"/posts/{post_id}?m={n.source_id}"
            else:
                out[n.id] = f"/rooms/{rid}?m={n.source_id}" if rid else None
        elif n.source_type == "report":
            out[n.id] = "/admin?tab=reports"
        elif n.source_type == "appeal":
            out[n.id] = "/admin?tab=appeals"
        elif n.source_type in ("badge", "level"):
            out[n.id] = "/profile"
        elif n.source_type == "handle_request":
            # The mod-queue notification goes to the admin tab; the
            # approved/rejected ones go to the member's own settings, which is
            # where the handle form lives now that /profile is identity only.
            out[n.id] = "/admin?tab=handles" if n.kind == "handle_request" else "/settings"
        elif n.source_type == "group":
            out[n.id] = f"/groups/{n.source_id}"
        elif n.source_type == "photo":
            # Their own "In photos" bucket, not the photo's owner's profile: the
            # notification says someone made a claim about YOU, and the place
            # that claim lives — and can be undone — is your own profile.
            out[n.id] = "/profile?bucket=tagged"
        elif n.source_type == "room":
            out[n.id] = f"/rooms/{n.source_id}"
        elif n.source_type == "role":
            # No link, deliberately. A member has no page for a role — and the
            # useful destinations are the CHANNELS it opened, which the context
            # below carries as their own links. One arbitrary room chosen out of
            # several would be worse than none.
            out[n.id] = None
        else:
            out[n.id] = None
    return out


async def _context(db, rows: list[Notification]) -> dict:
    """The nouns a notification needs in order to say anything.

    `notifications` carries no text — only a kind and a source pointer — so
    "you're now a Moderator, which opens #mods and #staff" has to be assembled
    from live rows at read time.

    DERIVED rather than frozen at write time, and that is the decision: read a
    week later this says what the role opens NOW, which is what the reader can
    act on. A list stored when the notification was written would age into a lie
    the first time somebody edited that room's audience.

    The same goes for "You earned a new badge" and "You reached a new level".
    Without the badge's name or the number, the reader learns that something
    happened and not what. The badge is the row the
    notification already points at. A level has no row of its own, and the
    notification's source is the member, so what it can say is the level they
    hold NOW. The client words it as that ("you're level 14 now") rather
    than pretending it is the number this notification was for.
    """
    role_ids = {n.source_id for n in rows if n.source_type == "role"}
    room_ids = {n.source_id for n in rows if n.source_type == "room"}
    badge_ids = {n.source_id for n in rows if n.source_type == "badge"}
    level_owners = {n.source_id for n in rows if n.source_type == "level"}
    group_ids = {n.source_id for n in rows if n.source_type == "group"}
    roles, rooms, opened, badges, levels, groups = {}, {}, {}, {}, {}, {}
    if group_ids:
        groups = dict(
            (await db.execute(select(Group.id, Group.name).where(Group.id.in_(group_ids)))).all()
        )
    if badge_ids:
        badges = {
            b.id: b
            for b in (
                await db.execute(select(Badge).where(Badge.id.in_(badge_ids)))
            ).scalars().all()
        }
    if level_owners:
        levels = dict(
            (
                await db.execute(
                    select(MemberStats.user_id, MemberStats.level).where(MemberStats.user_id.in_(level_owners))
                )
            ).all()
        )
    if role_ids:
        roles = {
            r.id: r
            for r in (
                await db.execute(select(Role).where(Role.id.in_(role_ids)))
            ).scalars().all()
        }
        # Which channels each of those roles is an audience for. Batched — a page
        # of thirty notifications must not become thirty queries.
        for rid, room in (
            await db.execute(
                select(RoomAutoRole.role_id, Room)
                .join(Room, Room.id == RoomAutoRole.room_id)
                .where(RoomAutoRole.role_id.in_(role_ids))
                .order_by(Room.position)
            )
        ).all():
            opened.setdefault(rid, []).append(room)
    if room_ids:
        rooms = {
            r.id: r
            for r in (
                await db.execute(select(Room).where(Room.id.in_(room_ids)))
            ).scalars().all()
        }
    out = {}
    for n in rows:
        if n.source_type == "role":
            role = roles.get(n.source_id)
            # A deleted role leaves its notifications readable rather than blank:
            # the kind still says what happened, and the client falls back to
            # "a role" when it has no name.
            out[n.id] = {
                "role": {"name": role.name, "color": role.color} if role else None,
                "rooms": [
                    {"id": str(r.id), "name": r.name}
                    for r in opened.get(n.source_id, [])
                ],
            }
        elif n.source_type == "room":
            room = rooms.get(n.source_id)
            out[n.id] = {"room": {"id": str(room.id), "name": room.name} if room else None}
        elif n.source_type == "badge":
            # A badge an admin later deleted reads as the bare sentence again.
            badge = badges.get(n.source_id)
            if badge:
                out[n.id] = {
                    "badge": {"name": badge.name, "icon": badge.icon, "description": badge.description},
                }
        elif n.source_type == "level" and n.source_id in levels:
            out[n.id] = {"level": levels[n.source_id]}
        elif n.source_type == "group" and n.source_id in groups:
            # The space's name, for "your pledge let you into …". A deleted
            # space leaves the bare sentence.
            out[n.id] = {"space": {"id": str(n.source_id), "name": groups[n.source_id]}}
    return out


def _serialize(n: Notification, actor: User | None, link: str | None, context: dict | None = None) -> dict:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "actor": actor.to_public_dict() if actor else None,
        "source_type": n.source_type,
        "source_id": str(n.source_id),
        "link": link,
        # Present only for the kinds whose text needs a noun the row cannot
        # carry: the role you gained and what it opened, the room you were
        # named into, the badge you earned, the level you are at. Absent
        # everywhere else rather than an empty object, so a client can branch
        # on its presence.
        **({"context": context} if context else {}),
        "read": n.read_at is not None,
        "created_at": n.created_at.isoformat(),
    }


@notifications_bp.route("", methods=["GET"])
@require_auth
async def list_notifications():
    user_id = current_user_id()

    cursor_raw = request.args.get("cursor")
    cursor = decode_cursor(cursor_raw) if cursor_raw else None

    async with async_session() as db:
        stmt = select(Notification).where(Notification.user_id == user_id)
        if cursor is not None:
            cts, cid = cursor
            stmt = stmt.where(tuple_(Notification.created_at, Notification.id) < tuple_(cts, cid))
        stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(PAGE_SIZE + 1)
        rows = list((await db.execute(stmt)).scalars().all())

        has_more = len(rows) > PAGE_SIZE
        rows = rows[:PAGE_SIZE]
        next_cursor = encode_cursor(rows[-1].created_at, rows[-1].id) if has_more and rows else None

        actor_ids = {n.actor_id for n in rows if n.actor_id is not None}
        actors = await load_users_by_ids(db, actor_ids)
        links = await _links(db, rows)
        context = await _context(db, rows)
        items = [
            _serialize(n, actors.get(n.actor_id), links.get(n.id), context.get(n.id))
            for n in rows
        ]
    return jsonify({"items": items, "next_cursor": next_cursor}), 200


@notifications_bp.route("/unread_count", methods=["GET"])
@require_auth
async def unread_count():
    user_id = current_user_id()
    async with async_session() as db:
        count = (
            await db.execute(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            )
        ).scalar_one()
    return jsonify({"count": count}), 200


@notifications_bp.route("/read", methods=["POST"])
@require_auth
async def mark_read():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    raw_ids = payload.get("ids")

    async with async_session() as db:
        stmt = (
            update(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            .values(read_at=datetime.now(timezone.utc))
        )
        if isinstance(raw_ids, list):
            ids = []
            for r in raw_ids:
                try:
                    ids.append(uuid.UUID(str(r)))
                except (ValueError, AttributeError, TypeError):
                    continue
            stmt = stmt.where(Notification.id.in_(ids))
        await db.execute(stmt)
        await db.commit()
    return jsonify({"status": "ok"}), 200
