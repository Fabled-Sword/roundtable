"""Groups (circles) — spaces within the community, joined by agreement.

A group is a SPACE: its own post feed (posts.group_id) plus one or more chat
channels (rooms.group_id, 0055), all kept in sync with membership. Flat, never
nested — a space holds channels, not other spaces. The instance's own standing
rooms and every DM have no group and make up the main space.

Two independent axes control access: `visibility` (public = in the directory /
private = hidden) says who can FIND it; `join_policy` (open / request / invite)
says who can GET IN.

**A `group_members` row means reach** — the group's posts land in that person's
main feed and they are in its chat room. So nothing writes one without the
person's agreement: an owner's invitation and a stranger's join request both
wait in their own table until answered (models/group_offer.py, migration 0053).

Any member can create a group; the creator is its owner — which is exactly why
group ownership confers no reach BEYOND the group. Announcing to the whole
community (posts.is_announcement) pierces both membership and mute, so it takes
the moderate_content capability, not ownership.
"""
import asyncio
import uuid
from datetime import datetime, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import delete, func, or_, select, update

from roundtable.auth.capabilities import has_capability, require_capability
from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.config import Config
from roundtable.groups import similar
from roundtable.groups.membership import add_member as _add_member
from roundtable.groups.membership import channel_ids as _channel_ids
from roundtable.groups.membership import remove_member as _remove_member
from roundtable.chat.ordering import apply_room_order, next_position, parse_room_ids
from roundtable.media.images import InvalidImageError, process_avatar, unlink_relpath
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.role import RoleCapability, UserRole
from roundtable.models.chat import Room, RoomMember
from roundtable.models.group import GROUP_JOIN_POLICY, Group, GroupMember
from roundtable.models.group_offer import MESSAGE_MAX, GroupInvitation, GroupJoinRequest
from roundtable.notifications.emit import notify, notify_many
from roundtable.models.user import User
from roundtable.notifications.push import schedule_push
from roundtable.users.loaders import load_users_by_ids

groups_bp = Blueprint("groups", __name__, url_prefix="/api/groups")

NAME_MAX = 80
DESCRIPTION_MAX = 500
CHANNEL_NAME_MAX = 60
# What a space's first channel is called. "general" is the convention people
# arrive already knowing, and a one-channel space then reads exactly like a
# group did before spaces existed.
DEFAULT_CHANNEL_NAME = "general"


async def _membership(db, group_id, user_id) -> GroupMember | None:
    return await db.scalar(
        select(GroupMember).where(
            GroupMember.group_id == group_id, GroupMember.user_id == user_id
        )
    )


async def _member_counts(db, group_ids) -> dict:
    if not group_ids:
        return {}
    rows = await db.execute(
        select(GroupMember.group_id, func.count(GroupMember.id))
        .where(GroupMember.group_id.in_(group_ids))
        .group_by(GroupMember.group_id)
    )
    return {gid: n for gid, n in rows.all()}


async def reviewer_ids(db) -> set:
    """Everyone who can answer a group proposal: admins ∪ `approve_groups`
    holders. Mirrors capabilities.moderator_ids, which does the same for
    reports — same shape, different power."""
    admins = (await db.execute(select(User.id).where(User.is_admin.is_(True)))).scalars().all()
    holders = (
        await db.execute(
            select(UserRole.user_id)
            .join(RoleCapability, RoleCapability.role_id == UserRole.role_id)
            .where(RoleCapability.capability == "approve_groups")
        )
    ).scalars().all()
    return set(admins) | set(holders)


async def _similar_to(db, name: str, description: str | None, exclude_id=None) -> list:
    """Active groups that plausibly already cover this one.

    Loads the whole active directory and ranks in Python. That is the right
    call at this scale — a few dozen rows — and it keeps the matching rules in
    one tested pure module instead of half in SQL. See groups/similar.py.
    """
    stmt = select(Group).where(Group.status == "active")
    if exclude_id is not None:
        stmt = stmt.where(Group.id != exclude_id)
    candidates = (await db.execute(stmt)).scalars().all()
    return similar.rank(name, description, candidates)


def _can_see(
    group: Group,
    membership: GroupMember | None,
    *,
    is_creator: bool = False,
    is_admin: bool = False,
) -> bool:
    """Whether a group exists as far as this caller is concerned.

    Status leads, because a group awaiting review must not be discoverable at
    all — not listed, no feed contribution, room unlisted — no matter how
    public it asked to be. Its creator still sees it so they can find out what
    happened to it. Reviewers go through the queue endpoint, which looks past
    this deliberately.

    `is_admin` opens a PRIVATE space's page, and nothing else. Without it an
    instance admin cannot reach a private space at all, so the one route that
    unsticks a space whose owner is suspended has no surface to be called from.
   What this shows them is the space's identity and its member
    list — enough to name a new owner. It is NOT a way into the space: the post
    feed checks membership on its own (posts/routes.py) and `get_group` hands
    out `channels` only to members, both untouched by this.
    """
    if group.status != "active":
        return is_creator
    return group.visibility == "public" or membership is not None or is_admin


@groups_bp.route("", methods=["POST"])
@require_auth
async def create_group():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name or len(name) > NAME_MAX:
        return jsonify({"error": "invalid_name"}), 400
    # Required since 0054: the description IS what a reviewer compares against
    # existing groups, so an empty one is an unreviewable proposal. Groups that
    # predate this keep their NULL descriptions — the rule isn't retroactive.
    description = (payload.get("description") or "").strip() or None
    if not description:
        return jsonify({"error": "description_required"}), 400
    if len(description) > DESCRIPTION_MAX:
        return jsonify({"error": "description_too_long"}), 400
    visibility = payload.get("visibility")
    if visibility not in ("public", "private"):
        return jsonify({"error": "invalid_visibility"}), 400
    # Defaults reproduce the old coupling, so a client that doesn't know about
    # join_policy yet creates exactly the group it used to.
    join_policy = payload.get("join_policy") or ("open" if visibility == "public" else "invite")
    if join_policy not in GROUP_JOIN_POLICY:
        return jsonify({"error": "invalid_join_policy"}), 400

    async with async_session() as db:
        settings = await get_settings(db)
        # Admins and reviewers aren't proposing — they're deciding — so the
        # policy that governs members doesn't apply to them.
        privileged = await has_capability(db, user_id, "approve_groups")
        if settings.group_creation == "off" and not privileged:
            return jsonify({"error": "group_creation_disabled"}), 403
        needs_review = settings.group_creation == "approval" and not privileged
        status = "pending" if needs_review else "active"

        group = Group(
            name=name,
            description=description,
            visibility=visibility,
            join_policy=join_policy,
            status=status,
            created_by=user_id,
        )
        db.add(group)
        await db.flush()
        db.add(GroupMember(group_id=group.id, user_id=user_id, role="owner"))

        # Every space opens with one channel, so a space with a single channel
        # looks and behaves exactly like a group did before 0055. More can be
        # added later; none is not an option, since a space with no channel has
        # nowhere to talk.
        room = Room(
            kind="standing", name=DEFAULT_CHANNEL_NAME, created_by=user_id, group_id=group.id
        )
        db.add(room)
        await db.flush()
        db.add(RoomMember(room_id=room.id, user_id=user_id, role="admin"))

        reviewers: list = []
        if needs_review:
            reviewers = list(await reviewer_ids(db))
            await notify_many(db, reviewers, kind="group_submitted",
                              source_type="group", source_id=group.id, actor_id=user_id)
        await db.commit()
        await db.refresh(group)
        out = group.to_dict(role="owner", member_count=1)
    if reviewers:
        schedule_push(
            [str(r) for r in reviewers], "New group to review", name, "/admin?tab=groups"
        )
    return jsonify(out), 201


@groups_bp.route("", methods=["GET"])
@require_auth
async def list_groups():
    """Groups visible to the caller: all public groups + private groups they're in."""
    user_id = current_user_id()
    async with async_session() as db:
        mine = {
            gid: role
            for gid, role in (
                await db.execute(
                    select(GroupMember.group_id, GroupMember.role).where(GroupMember.user_id == user_id)
                )
            ).all()
        }
        rows = (
            await db.execute(
                select(Group)
                .where(
                    or_(Group.visibility == "public", Group.id.in_(mine.keys())),
                    # A proposal isn't a group yet. Its creator still sees it —
                    # they need to know whether it was approved — but it is in
                    # nobody else's directory.
                    or_(Group.status == "active", Group.created_by == user_id),
                )
                .order_by(Group.name)
            )
        ).scalars().all()
        counts = await _member_counts(db, [g.id for g in rows])
        items = [g.to_dict(role=mine.get(g.id), member_count=counts.get(g.id, 0)) for g in rows]
    return jsonify({"items": items}), 200


@groups_bp.route("/similar", methods=["GET"])
@require_auth
async def similar_groups():
    """Groups that may already cover what the caller is about to propose.

    Called live from the create form. This is the cheap half of duplicate
    prevention: a group nobody proposes costs nobody a review, and someone who
    sees "Board Game Night already exists" usually joins it instead.
    """
    name = (request.args.get("name") or "").strip()
    if len(name) < 2:
        return jsonify({"items": []}), 200
    description = (request.args.get("description") or "").strip() or None
    async with async_session() as db:
        hits = await _similar_to(db, name, description)
        counts = await _member_counts(db, [g.id for g, _s in hits])
        items = [
            {**g.to_dict(member_count=counts.get(g.id, 0)), "similarity": round(s, 2)}
            for g, s in hits
        ]
    return jsonify({"items": items}), 200


@groups_bp.route("/pending", methods=["GET"])
@require_auth
async def pending_groups():
    """The review queue, each proposal beside what it resembles.

    The similar-groups list rides along per item on purpose: the question a
    reviewer is answering is "does this already exist", and making them go
    search for the answer is how that question turns into a rubber stamp.
    """
    async with async_session() as db:
        _reviewer, err = await require_capability(db, "approve_groups")
        if err:
            return err
        rows = (
            await db.execute(
                select(Group).where(Group.status == "pending").order_by(Group.created_at)
            )
        ).scalars().all()
        creators = await load_users_by_ids(db, [g.created_by for g in rows if g.created_by])
        items = []
        for g in rows:
            hits = await _similar_to(db, g.name, g.description, exclude_id=g.id)
            items.append({
                **g.to_dict(member_count=1),
                "created_by": (
                    creators[g.created_by].to_public_dict()
                    if g.created_by in creators
                    else None
                ),
                "similar": [
                    {"id": str(o.id), "name": o.name, "description": o.description,
                     "similarity": round(s, 2)}
                    for o, s in hits
                ],
            })
    return jsonify({"items": items}), 200


@groups_bp.route("/<uuid:group_id>/review", methods=["POST"])
@require_auth
async def review_group(group_id):
    """Approve or reject a proposed group. `{"approve": bool, "reason"?: str}`.

    A rejection carries its reason back to the creator — deliberately unlike a
    declined invitation (0053), which notifies nobody. There the asker
    initiated and silence spares them; here they put work into a proposal and
    silence would read as contempt.
    """
    payload = await request.get_json(silent=True) or {}
    approve = bool(payload.get("approve"))
    reason = (str(payload.get("reason") or "").strip() or None)

    async with async_session() as db:
        reviewer, err = await require_capability(db, "approve_groups")
        if err:
            return err
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        if group.status != "pending":
            return jsonify({"error": "not_pending"}), 409
        if not approve and not reason:
            # The whole point of a rejection notice is telling someone why.
            return jsonify({"error": "reason_required"}), 400

        group.status = "active" if approve else "rejected"
        group.rejection_reason = None if approve else reason[:DESCRIPTION_MAX]
        group.reviewed_by = reviewer.id
        group.reviewed_at = datetime.now(timezone.utc)
        if group.created_by:
            await notify(
                db, group.created_by,
                kind="group_approved" if approve else "group_rejected",
                source_type="group", source_id=group.id, actor_id=reviewer.id,
            )
        await db.commit()
        await db.refresh(group)
        out = group.to_dict(member_count=1)
        creator_id = group.created_by
    if creator_id:
        schedule_push(
            [str(creator_id)],
            "Your group was approved" if approve else "Your group wasn't approved",
            group.name,
            f"/groups/{group_id}" if approve else "/groups",
        )
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>", methods=["GET"])
@require_auth
async def get_group(group_id):
    user_id = current_user_id()
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        viewer = await db.get(User, user_id)
        # The creator can open their own proposal while it waits, and after a
        # rejection — that page is where the reason is.
        if not _can_see(
            group,
            membership,
            is_creator=group.created_by == user_id,
            is_admin=viewer is not None and viewer.is_admin,
        ):
            return jsonify({"error": "forbidden"}), 403
        member_rows = (
            await db.execute(
                select(GroupMember.user_id, GroupMember.role).where(GroupMember.group_id == group_id)
            )
        ).all()
        users = await load_users_by_ids(db, [uid for uid, _ in member_rows])
        members = [
            {**users[uid].to_public_dict(), "group_role": role}
            for uid, role in member_rows
            if uid in users
        ]
        out = group.to_dict(
            role=membership.role if membership else None,
            member_count=len(members),
            feed_muted=membership.feed_muted if membership else False,
        )
        out["members"] = members
        # Members see the channel list; a non-member browsing a public space
        # sees the space exists but not its rooms.
        out["channels"] = await _channels_of(db, group_id) if membership else []
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>", methods=["PATCH"])
@require_auth
async def update_group(group_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        if "name" in payload:
            name = (payload.get("name") or "").strip()
            if not name or len(name) > NAME_MAX:
                return jsonify({"error": "invalid_name"}), 400
            group.name = name
        if "description" in payload:
            desc = (payload.get("description") or "").strip() or None
            if desc and len(desc) > DESCRIPTION_MAX:
                return jsonify({"error": "description_too_long"}), 400
            group.description = desc
        if "visibility" in payload:
            if payload["visibility"] not in ("public", "private"):
                return jsonify({"error": "invalid_visibility"}), 400
            group.visibility = payload["visibility"]
        if "join_policy" in payload:
            if payload["join_policy"] not in GROUP_JOIN_POLICY:
                return jsonify({"error": "invalid_join_policy"}), 400
            group.join_policy = payload["join_policy"]
            # Tightening to invite-only doesn't retroactively reject people who
            # already asked — the owner still answers those in the queue.
        counts = await _member_counts(db, [group.id])
        await db.commit()
        await db.refresh(group)
        out = group.to_dict(
            role="owner", member_count=counts.get(group.id, 0), feed_muted=membership.feed_muted
        )
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>/avatar", methods=["POST"])
@require_auth
async def upload_group_avatar(group_id):
    """Give a space a picture.

    Deliberately the same shape as a member's avatar (`/api/users/me/avatar`) —
    same multipart field, same pipeline, same "store the small rendition's
    relpath" ending. A space's picture and a person's are the same kind of thing
    and inventing a second convention for one of them would be a second thing to
    keep working.

    Owner only. A space's picture is how it introduces itself in everybody's
    rail, so it is not something a member should be able to change.
    """
    user_id = current_user_id()

    # Who is asking, BEFORE what they sent. Reading and decoding an upload from
    # somebody who was never allowed to make one is work done on a stranger's
    # say-so; the answer is the same either way, so ask the cheap question first.
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403

    files = await request.files
    file = files.get("file")
    if file is None or not file.filename:
        return jsonify({"error": "no_file"}), 400
    data = file.read()
    if not data:
        return jsonify({"error": "empty_file"}), 400

    # Outside the session: decoding and re-encoding an image is slow enough that
    # holding a connection across it is worth avoiding, and nothing above needs
    # to still be true afterwards except the ownership, which is re-established
    # by the second session below.
    try:
        avatar_rel = await asyncio.get_event_loop().run_in_executor(
            None, process_avatar, data, Config.MEDIA_ROOT
        )
    except InvalidImageError:
        return jsonify({"error": "invalid_image"}), 400

    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        previous = group.avatar_path
        group.avatar_path = avatar_rel
        counts = await _member_counts(db, [group.id])
        await db.commit()
        await db.refresh(group)
        out = group.to_dict(
            role=membership.role,
            member_count=counts.get(group.id, 0),
            feed_muted=membership.feed_muted,
        )
    # Only once the row is committed — see the same guard on member avatars.
    if previous and previous != avatar_rel:
        unlink_relpath(previous, Config.MEDIA_ROOT)
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>", methods=["DELETE"])
@require_auth
async def delete_group(group_id):
    user_id = current_user_id()
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        # Posts, group_members AND the space's channels all cascade from the
        # group row now (rooms.group_id, 0055) — nothing to tear down by hand.
        await db.delete(group)
        await db.commit()
    return jsonify({"status": "deleted"}), 200


def _serialize_channel(room: Room) -> dict:
    """A channel as the space's page lists it. Deliberately thinner than
    chat's `serialize_room` — this is a directory entry, not the room itself.

    `position` rides along because the space's page is the only surface that can
    change it: the admin Rooms tab stops at the main space (2924), so if this
    entry didn't carry the order, nobody could see the order they were editing.
    """
    return {
        "id": str(room.id),
        "name": room.name,
        "position": room.position,
        "created_at": room.created_at.isoformat(),
    }


async def _channels_of(db, group_id) -> list:
    rows = (
        await db.execute(
            select(Room)
            .where(Room.group_id == group_id)
            # The same order the rail draws (chat.routes.list_rooms), so the
            # space's page and the sidebar can never disagree about which
            # channel comes first. `created_at` only breaks ties among rooms
            # that predate 0083's backfill.
            .order_by(Room.position, Room.created_at)
        )
    ).scalars().all()
    return [_serialize_channel(r) for r in rows]


@groups_bp.route("/<uuid:group_id>/channels", methods=["POST"])
@require_auth
async def create_channel(group_id):
    """Add a channel to a space. Owner only.

    Every current member is joined to it immediately: membership is of the
    SPACE, so a new channel appearing is not something people should have to
    opt into one by one.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name or len(name) > CHANNEL_NAME_MAX:
        return jsonify({"error": "invalid_name"}), 400

    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403

        settings = await get_settings(db)
        existing = await db.scalar(
            select(func.count(Room.id)).where(Room.group_id == group_id)
        )
        if (existing or 0) >= settings.group_max_channels:
            return jsonify({"error": "channel_limit_reached"}), 409

        room = Room(
            kind="standing", name=name, created_by=user_id, group_id=group_id,
            position=await next_position(db, group_id),
        )
        db.add(room)
        await db.flush()
        # Everyone already in the space, plus the owner as its admin.
        member_ids = (
            await db.execute(
                select(GroupMember.user_id).where(GroupMember.group_id == group_id)
            )
        ).scalars().all()
        for member_id in member_ids:
            db.add(RoomMember(
                room_id=room.id,
                user_id=member_id,
                role="admin" if member_id == user_id else "member",
            ))
        await db.commit()
        await db.refresh(room)
        out = _serialize_channel(room)
    return jsonify(out), 201


@groups_bp.route("/channels/<uuid:room_id>", methods=["PATCH"])
@require_auth
async def rename_channel(room_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name or len(name) > CHANNEL_NAME_MAX:
        return jsonify({"error": "invalid_name"}), 400

    async with async_session() as db:
        room = await db.get(Room, room_id)
        if room is None or room.group_id is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, room.group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        room.name = name
        await db.commit()
        await db.refresh(room)
        out = _serialize_channel(room)
    return jsonify(out), 200


@groups_bp.route("/channels/<uuid:room_id>", methods=["DELETE"])
@require_auth
async def delete_channel(room_id):
    """Remove a channel and its messages. Owner only.

    A space must keep at least one: with none there is nowhere to talk, and
    "empty space" is a state nothing else in the product knows how to render.
    """
    user_id = current_user_id()
    async with async_session() as db:
        room = await db.get(Room, room_id)
        if room is None or room.group_id is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, room.group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        remaining = await db.scalar(
            select(func.count(Room.id)).where(Room.group_id == room.group_id)
        )
        if (remaining or 0) <= 1:
            return jsonify({"error": "last_channel"}), 409
        await db.delete(room)
        await db.commit()
    return jsonify({"status": "deleted"}), 200


@groups_bp.route("/<uuid:group_id>/channels/order", methods=["PATCH"])
@require_auth
async def reorder_channels(group_id):
    """Rewrite this space's channel order. Owner only.

    The counterpart to admin's `PATCH /api/admin/rooms/order`, which handles the
    main space and refuses everything else. Neither route can reach the other's
    rooms, which is the whole point: a flat list where a private space's
    `#general` sits beside the community's is how the two kinds of room got
    confused in the first place (2924).

    Takes the WHOLE list rather than one channel and an index — see
    chat.ordering.apply_room_order for why. An id that is not a channel of THIS
    space is refused rather than skipped: silently dropping it would answer 200
    with an order the caller never asked for, and they cannot tell the two
    apart.
    """
    user_id = current_user_id()
    room_ids, bad = parse_room_ids(await request.get_json(silent=True) or {})
    if bad:
        return jsonify({"error": bad}), 400

    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        known = set(
            (
                await db.execute(
                    select(Room.id).where(Room.id.in_(room_ids), Room.group_id == group_id)
                )
            ).scalars().all()
        )
        if len(known) != len(set(room_ids)):
            return jsonify({"error": "unknown_room"}), 404
        rooms = await apply_room_order(db, group_id, room_ids)
        # Serialized before the commit: `commit()` expires every loaded
        # attribute, and reading one back afterwards would fetch outside the
        # greenlet the async session runs in.
        out = [_serialize_channel(r) for r in rooms]
        await db.commit()
    return jsonify({"items": out}), 200


@groups_bp.route("/<uuid:group_id>/join", methods=["POST"])
@require_auth
async def join_group(group_id):
    """Join outright. Only `open` groups allow it — `request` wants
    POST /<id>/requests, `invite` wants the owner to start."""
    user_id = current_user_id()
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        # Gated on join_policy, not visibility: a group can be listed in the
        # directory and still want to be asked first.
        if not _can_see(group, membership):
            return jsonify({"error": "forbidden"}), 403
        if group.join_policy != "open":
            return jsonify({"error": "invite_only"}), 403
        if membership is None:
            await _add_member(db, group.id, user_id)
            # An outstanding offer either way is moot once they're in.
            await db.execute(
                delete(GroupInvitation).where(
                    GroupInvitation.group_id == group_id, GroupInvitation.user_id == user_id
                )
            )
            await db.execute(
                delete(GroupJoinRequest).where(
                    GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user_id
                )
            )
            await db.commit()
        counts = await _member_counts(db, [group_id])
        await db.refresh(group)
        out = group.to_dict(role="member", member_count=counts.get(group_id, 0))
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>/membership", methods=["PATCH"])
@require_auth
async def update_membership(group_id):
    """A member tunes their own membership — currently just `feed_muted` (whether
    this group's posts show in their main feed). Announcements still pierce a mute."""
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None:
            return jsonify({"error": "not_a_member"}), 404
        if "feed_muted" in payload:
            membership.feed_muted = bool(payload["feed_muted"])
        counts = await _member_counts(db, [group_id])
        await db.commit()
        await db.refresh(group)
        out = group.to_dict(
            role=membership.role, member_count=counts.get(group_id, 0), feed_muted=membership.feed_muted
        )
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>/membership", methods=["DELETE"])
@require_auth
async def leave_group(group_id):
    user_id = current_user_id()
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None:
            return jsonify({"error": "not_a_member"}), 404
        if membership.role == "owner":
            # The owner can't orphan the group; they delete it instead.
            return jsonify({"error": "owner_cannot_leave"}), 400
        await _remove_member(db, group.id, user_id)
        await db.commit()
    return jsonify({"status": "left"}), 200


def _offer_message(payload) -> str | None:
    raw = payload.get("message")
    return (str(raw).strip()[:MESSAGE_MAX] or None) if raw else None


@groups_bp.route("/<uuid:group_id>/invitations", methods=["POST"])
@require_auth
async def invite_member(group_id):
    """Owner invites someone. Creates an OFFER, not a membership.

    Replaces the old `POST /members`, which wrote the membership outright and so
    let anyone put their posts in a stranger's feed by adding them to a group
    they never agreed to join.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    try:
        target_id = uuid.UUID(str(payload.get("user_id")))
    except (ValueError, TypeError, AttributeError):
        return jsonify({"error": "invalid_user"}), 400

    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        target = await db.get(User, target_id)
        if target is None:
            return jsonify({"error": "user_not_found"}), 404
        if await _membership(db, group_id, target_id) is not None:
            return jsonify({"error": "already_a_member"}), 409

        # Two checks rather than one unique index: pending invitations are kept
        # out of group_members, so the two tables are checked separately.
        existing = await db.scalar(
            select(GroupInvitation.id).where(
                GroupInvitation.group_id == group_id, GroupInvitation.user_id == target_id
            )
        )
        if existing is not None:
            return jsonify({"error": "already_invited"}), 409

        # They already asked and the owner is now asking back — that's a yes
        # from both sides, so don't make anyone click twice.
        their_request = await db.scalar(
            select(GroupJoinRequest).where(
                GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == target_id
            )
        )
        if their_request is not None:
            await _add_member(db, group.id, target_id)
            await db.delete(their_request)
            await notify(db, target_id, kind="group_join_approved",
                         source_type="group", source_id=group_id, actor_id=user_id)
            await db.commit()
            schedule_push([str(target_id)], "You're in", group.name, f"/groups/{group_id}")
            return jsonify({"status": "joined"}), 200

        db.add(GroupInvitation(
            group_id=group_id, user_id=target_id, invited_by=user_id,
            message=_offer_message(payload),
        ))
        await notify(db, target_id, kind="group_invite",
                     source_type="group", source_id=group_id, actor_id=user_id)
        await db.commit()
        schedule_push([str(target_id)], "Invitation to a group", group.name, "/groups")
    return jsonify({"status": "invited"}), 201


@groups_bp.route("/invitations", methods=["GET"])
@require_auth
async def my_invitations():
    """What the caller is being asked to join.

    Carries enough of each group to decide on — name, description, size — since
    a private group is otherwise invisible to them and "accept?" with no context
    is not a real choice.
    """
    user_id = current_user_id()
    async with async_session() as db:
        rows = (
            await db.execute(
                select(GroupInvitation, Group)
                .join(Group, Group.id == GroupInvitation.group_id)
                .where(GroupInvitation.user_id == user_id)
                .order_by(GroupInvitation.created_at.desc())
            )
        ).all()
        counts = await _member_counts(db, [g.id for _i, g in rows])
        inviters = await load_users_by_ids(
            db, [i.invited_by for i, _g in rows if i.invited_by]
        )
        items = [
            {
                "id": str(inv.id),
                "group": g.to_dict(member_count=counts.get(g.id, 0)),
                "message": inv.message,
                "created_at": inv.created_at.isoformat(),
                "invited_by": (
                    inviters[inv.invited_by].to_public_dict()
                    if inv.invited_by in inviters
                    else None
                ),
            }
            for inv, g in rows
        ]
    return jsonify({"items": items}), 200


@groups_bp.route("/invitations/<uuid:invitation_id>", methods=["POST"])
@require_auth
async def answer_invitation(invitation_id):
    """Accept or decline. `{"accept": true|false}`.

    A decline notifies nobody. Telling an owner they were turned down invites
    them to ask again, and the quiet no is the kinder default.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    accept = bool(payload.get("accept"))

    async with async_session() as db:
        invitation = await db.get(GroupInvitation, invitation_id)
        # Scoped to the caller: an invitation is answerable only by its subject.
        if invitation is None or invitation.user_id != user_id:
            return jsonify({"error": "not_found"}), 404
        group = await db.get(Group, invitation.group_id)
        if group is None:
            await db.delete(invitation)
            await db.commit()
            return jsonify({"error": "not_found"}), 404

        if accept and await _membership(db, group.id, user_id) is None:
            await _add_member(db, group.id, user_id)
        await db.delete(invitation)
        await db.commit()

        if not accept:
            return jsonify({"status": "declined"}), 200
        counts = await _member_counts(db, [group.id])
        await db.refresh(group)
        out = group.to_dict(role="member", member_count=counts.get(group.id, 0))
    return jsonify(out), 200


@groups_bp.route("/<uuid:group_id>/requests", methods=["POST"])
@require_auth
async def request_join(group_id):
    """Ask to be let into a `request`-policy group — the mirror of an invitation."""
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if not _can_see(group, membership):
            return jsonify({"error": "forbidden"}), 403
        if membership is not None:
            return jsonify({"error": "already_a_member"}), 409
        if group.join_policy != "request":
            # `open` needs no request and `invite` isn't the caller's to start.
            return jsonify({"error": "not_requestable"}), 409

        # An outstanding invitation means the owner already said yes.
        invitation = await db.scalar(
            select(GroupInvitation).where(
                GroupInvitation.group_id == group_id, GroupInvitation.user_id == user_id
            )
        )
        if invitation is not None:
            await _add_member(db, group.id, user_id)
            await db.delete(invitation)
            await db.commit()
            counts = await _member_counts(db, [group_id])
            await db.refresh(group)
            return jsonify(group.to_dict(role="member", member_count=counts.get(group_id, 0))), 200

        existing = await db.scalar(
            select(GroupJoinRequest.id).where(
                GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user_id
            )
        )
        if existing is not None:
            return jsonify({"error": "already_requested"}), 409

        db.add(GroupJoinRequest(
            group_id=group_id, user_id=user_id, requested_by=user_id,
            message=_offer_message(payload),
        ))
        owners = (
            await db.execute(
                select(GroupMember.user_id).where(
                    GroupMember.group_id == group_id, GroupMember.role == "owner"
                )
            )
        ).scalars().all()
        await notify_many(db, owners, kind="group_join_request",
                          source_type="group", source_id=group_id, actor_id=user_id)
        await db.commit()
        schedule_push(
            [str(o) for o in owners], "Someone wants to join", group.name, f"/groups/{group_id}"
        )
    return jsonify({"status": "requested"}), 201


@groups_bp.route("/<uuid:group_id>/requests", methods=["GET"])
@require_auth
async def list_requests(group_id):
    """Pending join requests for an owner to answer."""
    user_id = current_user_id()
    async with async_session() as db:
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        rows = (
            await db.execute(
                select(GroupJoinRequest)
                .where(GroupJoinRequest.group_id == group_id)
                .order_by(GroupJoinRequest.created_at)
            )
        ).scalars().all()
        users = await load_users_by_ids(db, [r.user_id for r in rows])
        items = [
            {
                "id": str(r.id),
                "user": users[r.user_id].to_public_dict(),
                "message": r.message,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
            if r.user_id in users
        ]
    return jsonify({"items": items}), 200


@groups_bp.route("/requests/<uuid:request_id>", methods=["POST"])
@require_auth
async def answer_request(request_id):
    """Owner approves or rejects a join request. `{"accept": true|false}`.

    An approval notifies the asker; a rejection doesn't — same reasoning as a
    declined invitation, and it keeps a rejection from reading as a rebuke.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    accept = bool(payload.get("accept"))

    async with async_session() as db:
        join_request = await db.get(GroupJoinRequest, request_id)
        if join_request is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, join_request.group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        group = await db.get(Group, join_request.group_id)
        if group is None:
            await db.delete(join_request)
            await db.commit()
            return jsonify({"error": "not_found"}), 404

        target_id = join_request.user_id
        if accept and await _membership(db, group.id, target_id) is None:
            await _add_member(db, group.id, target_id)
            await notify(db, target_id, kind="group_join_approved",
                         source_type="group", source_id=group.id, actor_id=user_id)
        await db.delete(join_request)
        await db.commit()
        if accept:
            schedule_push([str(target_id)], "You're in", group.name, f"/groups/{group.id}")
    return jsonify({"status": "accepted" if accept else "rejected"}), 200


@groups_bp.route("/<uuid:group_id>/members/<uuid:target_id>", methods=["DELETE"])
@require_auth
async def remove_member(group_id, target_id):
    user_id = current_user_id()
    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404
        membership = await _membership(db, group_id, user_id)
        if membership is None or membership.role != "owner":
            return jsonify({"error": "forbidden"}), 403
        target = await _membership(db, group_id, target_id)
        if target is None:
            return jsonify({"error": "not_a_member"}), 404
        if target.role == "owner":
            return jsonify({"error": "cannot_remove_owner"}), 400
        await _remove_member(db, group.id, target_id)
        await db.commit()
    return jsonify({"status": "removed"}), 200


@groups_bp.route("/<uuid:group_id>/owner", methods=["POST"])
@require_auth
async def transfer_ownership(group_id):
    """Hand a space to somebody already in it.

    A space had exactly one owner, forever. `leave_group` refuses an owner —
    *"the owner can't orphan the group; they delete it instead"* — and
    `remove_member` refuses to remove one, so the only exit was DELETE, which
    takes every message and post with it. An owner who wanted out had to burn
    the place down, and a suspended owner froze their space permanently: nobody
    could rename it, manage its channels, or close it.

    Two callers, one route:

    - **The owner**, handing it on. Succession, and the common case.
    - **An instance admin**, unsticking a space whose owner is gone or
      suspended. `is_admin` rather than a delegatable capability, deliberately:
      capabilities.py keeps privilege-granting powers off the capability list so
      a granted role can never escalate, and naming somebody the owner of a
      private space is exactly that.

    The new owner must ALREADY BE A MEMBER, which is the whole privacy story
    here. Transferring between members moves a power that is already inside the
    space; letting an admin appoint an outsider (themselves, say) would hand
    somebody reach into a private space's content, which is a different decision
    and nobody has asked for it. A one-member space whose only member is
    suspended therefore stays stuck — noted rather than solved, because the fix
    for that one is deletion, not transfer.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    raw = payload.get("user_id")
    try:
        target_id = uuid.UUID(str(raw))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"error": "user_id_required"}), 400

    async with async_session() as db:
        group = await db.get(Group, group_id)
        if group is None:
            return jsonify({"error": "not_found"}), 404

        actor = await db.get(User, user_id)
        membership = await _membership(db, group_id, user_id)
        by_admin = actor is not None and actor.is_admin
        if not ((membership is not None and membership.role == "owner") or by_admin):
            return jsonify({"error": "forbidden"}), 403

        target = await _membership(db, group_id, target_id)
        if target is None:
            # Not "add them and promote them": being made owner of a space you
            # never joined is an event that should start with an invitation.
            return jsonify({"error": "not_a_member"}), 404
        if target.role == "owner":
            return jsonify({"error": "already_owner"}), 409

        previous = await db.scalar(
            select(GroupMember).where(
                GroupMember.group_id == group_id, GroupMember.role == "owner"
            )
        )
        if previous is not None:
            previous.role = "member"
        target.role = "owner"

        # Room admin travels with ownership. Leaving it behind would let an
        # owner removed FOR CAUSE keep pinning and moderating in every channel
        # they created, which is the one case this route exists to answer.
        room_ids = await _channel_ids(db, group_id)
        if room_ids:
            await db.execute(
                update(RoomMember)
                .where(RoomMember.room_id.in_(room_ids), RoomMember.user_id == target_id)
                .values(role="admin")
            )
            if previous is not None and previous.user_id != target_id:
                await db.execute(
                    update(RoomMember)
                    .where(
                        RoomMember.room_id.in_(room_ids),
                        RoomMember.user_id == previous.user_id,
                    )
                    .values(role="member")
                )

        # Only when somebody ELSE moved it. Telling an owner they handed their
        # own space on is a notification about something they just did.
        displaced = (
            previous.user_id
            if previous is not None and previous.user_id not in (target_id, user_id)
            else None
        )

        await notify(db, target_id, kind="group_owner_granted",
                     source_type="group", source_id=group_id, actor_id=user_id)
        if displaced is not None:
            await notify(db, displaced, kind="group_owner_revoked",
                         source_type="group", source_id=group_id, actor_id=user_id)

        # Read before the commit, which expires every loaded attribute — reading
        # one back afterwards fetches outside the greenlet the async session
        # runs in, which is the MissingGreenlet the rest of this module dodges
        # with an explicit refresh.
        name = group.name
        recipients = [str(target_id)] + ([str(displaced)] if displaced else [])
        await db.commit()
    schedule_push(recipients, "A space changed hands", name, f"/groups/{group_id}")
    return jsonify({"status": "transferred", "owner_id": str(target_id)}), 200
