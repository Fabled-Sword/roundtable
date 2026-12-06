import asyncio
from datetime import datetime, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import func, select

from roundtable.auth.capabilities import capabilities_for, moderator_ids
from roundtable.auth.handles import is_handle_taken, normalize_handle
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.blocks.service import blocked_ids
from roundtable.chat.realtime import publish
from roundtable.config import Config
from roundtable.content.citation import self_body
from roundtable.engagement import badges as badge_rules
from roundtable.engagement import scoring
from roundtable.engagement.config import load_engagement_config
from roundtable.engagement.streaks import touch_active_day
from roundtable.invites.service import get_settings
from roundtable.media.images import InvalidImageError, process_avatar, unlink_relpath
from roundtable.models import async_session
from roundtable.models.badge import Badge
from roundtable.models.chat import Message, Room, RoomMember, in_channel
from roundtable.models.group import Group
from roundtable.models.handle_change_request import HandleChangeRequest
from roundtable.models.member_stats import MemberStats
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion, PromotedMessage
from roundtable.posts.audience import readable_by
from roundtable.posts.routes import serialize_feed
from roundtable.notifications.emit import notify_many
from roundtable.models.user import User
from roundtable.models.user_badge import UserBadge
from roundtable.notifications.push import schedule_push
from roundtable.users.loaders import name_match

users_bp = Blueprint("users", __name__, url_prefix="/api/users")

# Mention-picker autocomplete result cap.
SEARCH_LIMIT = 10
# Phase 1 profile customization is minimum (spec open question #2): bio + avatar
# + display name. These bound the editable text fields.
DISPLAY_NAME_MAX = 80
BIO_MAX = 2000
STATUS_MAX = 140
# The profile's shared-ground section is a glance, not a browsable list: a
# member you share thirty channels with should read "and 24 more" rather than
# fill the page. The total rides along so the client can say how many more.
SHARED_ROOMS_LIMIT = 8


@users_bp.route("/search", methods=["GET"])
@require_auth
async def search():
    # Feeds the composer @mention picker — matches display_name or
    # handle. Authenticated (no public directory).
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"items": []}), 200
    async with async_session() as session_db:
        # Someone you blocked should not be offered as a person to @mention.
        # The DIRECTORY below is deliberately NOT filtered: that one feeds
        # administrative pickers (assigning a room manager), where a silently
        # short list is a functional bug rather than a kindness.
        hidden = await blocked_ids(session_db, current_user_id())
        stmt = select(User).where(name_match(q))
        if hidden:
            stmt = stmt.where(User.id.notin_(hidden))
        rows = (
            await session_db.execute(stmt.order_by(User.display_name).limit(SEARCH_LIMIT))
        ).scalars().all()
    return jsonify({"items": [u.to_public_dict() for u in rows]}), 200


@users_bp.route("/directory", methods=["GET"])
@require_auth
async def directory():
    """Read-only member list (public fields only) for member pickers. Any signed-in
    member may read it — the same membership the home roster already exposes — so a
    delegated room manager can assign members without the super-admin user list."""
    async with async_session() as session_db:
        rows = (
            await session_db.execute(select(User).order_by(User.display_name))
        ).scalars().all()
    return jsonify({"items": [u.to_public_dict() for u in rows]}), 200


@users_bp.route("/me", methods=["GET"])
@require_auth
async def me():
    user_id = current_user_id()
    async with async_session() as session_db:
        user = await session_db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        # Touch the activity marker (cheap, opportunistic) for digest eligibility,
        # and advance the presence streak — loading the app is a "visit" (once/day).
        user.last_seen_at = datetime.now(timezone.utc)
        await touch_active_day(session_db, user_id)
        await session_db.commit()
        # Same shape login returns, so the router guard reads the same field
        # whether it just signed in or is rehydrating a session.
        result = await self_body(session_db, user)
        # Effective capabilities drive which inline moderation affordances show.
        result["capabilities"] = await capabilities_for(session_db, user)
    # Self view exposes email + verification state; the public view (below) does not.
    return jsonify(result)


@users_bp.route("/me", methods=["PATCH"])
@require_auth
async def update_me():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}

    async with async_session() as session_db:
        user = await session_db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404

        if "display_name" in payload:
            name = (payload.get("display_name") or "").strip()
            if not name or len(name) > DISPLAY_NAME_MAX:
                return jsonify({"error": "invalid_display_name"}), 400
            # NOTE: a display-name change should sync to Matrix once the user is
            # provisioned — handled in Track B (MAS), not here.
            user.display_name = name
        if "bio" in payload:
            bio = payload.get("bio")
            if bio is not None and len(bio) > BIO_MAX:
                return jsonify({"error": "bio_too_long"}), 400
            user.bio = bio or None
        if "status_text" in payload:
            status = payload.get("status_text")
            if status is not None and len(status) > STATUS_MAX:
                return jsonify({"error": "status_too_long"}), 400
            user.status_text = (status or "").strip() or None
        if "email_digest_enabled" in payload:
            user.email_digest_enabled = bool(payload["email_digest_enabled"])
        if "web_push_enabled" in payload:
            user.web_push_enabled = bool(payload["web_push_enabled"])

        await session_db.commit()
        await session_db.refresh(user)
        result = user.to_self_dict()
        # Status rides the already-open realtime socket so the member rail
        # updates instantly for everyone (rare event; negligible added load).
        if "status_text" in payload:
            await publish(
                session_db,
                ["*"],
                {"type": "status", "user_id": str(user.id), "status_text": user.status_text},
            )
            await session_db.commit()
    return jsonify(result), 200


# --- Handle changes (request → admin approval) ----------------------------
# The handle is a unique public identifier, so members can't change it freely;
# they file a request an admin approves/rejects (see admin/routes.py). No
# cooldown — the approval step is the abuse gate.


@users_bp.route("/me/handle-request", methods=["GET"])
@require_auth
async def get_handle_request():
    """The caller's current pending request (so the profile can show its state),
    or null when there's none open."""
    user_id = current_user_id()
    async with async_session() as db:
        req = await db.scalar(
            select(HandleChangeRequest).where(
                HandleChangeRequest.user_id == user_id,
                HandleChangeRequest.status == "pending",
            )
        )
        return jsonify({"request": req.to_dict() if req else None}), 200


@users_bp.route("/me/handle-request", methods=["POST"])
@require_auth
async def request_handle_change():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    handle = normalize_handle(payload.get("handle") or "")
    if handle is None:
        return jsonify({"error": "invalid_handle"}), 400
    note = (payload.get("note") or "").strip() or None

    async with async_session() as db:
        user = await db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        if handle == user.handle:
            return jsonify({"error": "handle_unchanged"}), 400
        if await is_handle_taken(db, handle):
            return jsonify({"error": "handle_taken", "handle": handle}), 409

        # Re-submitting while one's open edits it (the partial-unique index allows
        # only one pending request per user).
        req = await db.scalar(
            select(HandleChangeRequest).where(
                HandleChangeRequest.user_id == user_id,
                HandleChangeRequest.status == "pending",
            )
        )
        if req is None:
            req = HandleChangeRequest(user_id=user_id, requested_handle=handle, note=note)
            db.add(req)
        else:
            req.requested_handle = handle
            req.note = note
        await db.flush()

        # Notify moderators so the queue isn't silent (mirrors report/appeal).
        mods = [m for m in await moderator_ids(db) if str(m) != str(user_id)]
        await notify_many(db, mods, kind="handle_request",
                          source_type="handle_request", source_id=req.id, actor_id=user.id)
        await db.commit()
        await db.refresh(req)
        out = req.to_dict()
    schedule_push(
        [str(m) for m in mods],
        "Handle change requested",
        f"@{user.handle} → @{handle}",
        "/admin?tab=handles",
    )
    return jsonify(out), 201


@users_bp.route("/me/handle-request", methods=["DELETE"])
@require_auth
async def cancel_handle_request():
    user_id = current_user_id()
    async with async_session() as db:
        req = await db.scalar(
            select(HandleChangeRequest).where(
                HandleChangeRequest.user_id == user_id,
                HandleChangeRequest.status == "pending",
            )
        )
        if req is None:
            return jsonify({"error": "not_found"}), 404
        req.status = "cancelled"
        await db.commit()
    return jsonify({"status": "cancelled"}), 200


@users_bp.route("/me/avatar", methods=["POST"])
@require_auth
async def upload_avatar():
    user_id = current_user_id()

    files = await request.files
    file = files.get("file")
    if file is None or not file.filename:
        return jsonify({"error": "no_file"}), 400
    data = file.read()
    if not data:
        return jsonify({"error": "empty_file"}), 400

    # One 320-wide WebP, not the responsive pipeline — an avatar has no srcset to
    # feed, and asking process_image for one wrote an 800 and a 1600 that nothing
    # referenced and no reap could find.
    try:
        avatar_rel = await asyncio.get_event_loop().run_in_executor(
            None, process_avatar, data, Config.MEDIA_ROOT
        )
    except InvalidImageError:
        return jsonify({"error": "invalid_image"}), 400

    async with async_session() as session_db:
        user = await session_db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        previous = user.avatar_path
        user.avatar_path = avatar_rel
        await session_db.commit()
        await session_db.refresh(user)
        out = user.to_self_dict()
    # After the commit, never before: if the write had failed the member would
    # still be wearing `previous`, and deleting it first would have left them
    # with a broken image instead of an unchanged one.
    if previous and previous != avatar_rel:
        unlink_relpath(previous, Config.MEDIA_ROOT)
    return jsonify(out), 200


@users_bp.route("/by-handle/<handle>", methods=["GET"])
@require_auth
async def by_handle(handle):
    async with async_session() as session_db:
        user = (
            await session_db.execute(select(User).where(User.handle == handle))
        ).scalar_one_or_none()
        if user is None:
            return jsonify({"error": "not_found"}), 404
    return jsonify(user.to_public_dict())


@users_bp.route("/<uuid:user_id>", methods=["GET"])
async def by_id(user_id):
    async with async_session() as session_db:
        user = await session_db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
    return jsonify(user.to_public_dict())


@users_bp.route("/<uuid:user_id>/achievements", methods=["GET"])
@require_auth
async def achievements(user_id):
    """A member's visible game layer: level (+ progress to next), streaks, and
    earned badges. No raw scores are exposed — the system is personal progression,
    not a leaderboard. Recomputed by the engagement job; absent stats read as a
    fresh level-1 member."""
    async with async_session() as db:
        user = await db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        stats = await db.get(MemberStats, user_id)
        rows = (
            await db.execute(
                select(Badge, UserBadge.awarded_at)
                .join(UserBadge, UserBadge.badge_id == Badge.id)
                .where(UserBadge.user_id == user_id)
                .order_by(UserBadge.awarded_at.desc())
            )
        ).all()
        # Progress uses the admin-configured level curve so it matches stored levels.
        cfg = await load_engagement_config(db)
        # Optional features' tracks (gold stars) only show while the owner has
        # the feature on.
        features = badge_rules.site_features(await get_settings(db))

    standing = stats.standing_score if stats else 0.0
    awarded_at = {b.id: aw for b, aw in rows}
    # A track shows once, at the highest tier held; one-off badges as they are.
    shown = badge_rules.highest_per_track([b for b, _aw in rows])
    top = {b.track: b for b in shown if b.track}
    held_by_id = {b.id: b for b, _aw in rows}
    # A pin on an older rung is a pin on the track: report it as the tier the
    # member now sees, or the chip they pinned would read as unpinned.
    pinned = []
    for bid in stats.pinned_badge_ids if stats else []:
        b = held_by_id.get(bid)
        if b is not None:
            shown_id = str(top[b.track].id if b.track else b.id)
            if shown_id not in pinned:
                pinned.append(shown_id)
    body = {
        "level": stats.level if stats else 1,
        "current_streak": stats.current_streak if stats else 0,
        "longest_streak": stats.longest_streak if stats else 0,
        "progress": scoring.level_progress(standing, cfg.level_thresholds, cfg.level_growth),
        "badges": [{**badge_rules.public(b), "awarded_at": awarded_at[b.id].isoformat()} for b in shown],
        # For the owner's pin UI; harmless to others.
        "pinned_badge_ids": pinned,
    }
    if current_user_id() == user_id:
        # Where you are on every track and what comes next — your own numbers,
        # so never part of anybody else's view of you.
        held = {key: b.tier for key, b in top.items()}
        body["tracks"] = badge_rules.progress(stats, held, cfg, features)
    return jsonify(body)


# --- Lifted ---------------------------------------------------------------
# What the community kept of what somebody said.
#
# A profile is the browsable home for what someone has shared. A post used to
# be something you AUTHORED; now it exists only as a
# promotion of a stretch of conversation, and promoting is something done TO
# you, usually by somebody else — so "what Ana pebbled" had no honest query
# behind it.
#
# So a member's contribution is their WORDS, LIFTED. Not what they filed, but
# what the community chose to keep of what they said. The framing does the
# attribution work the data cannot: it is passive on purpose.

# A profile section, not a feed. The stream and search are where you browse
# everything; this says "here is what has been kept", and forty of those is a
# page nobody reads to the end.
LIFTED_LIMIT = 20


@users_bp.route("/<uuid:user_id>/lifted", methods=["GET"])
@require_auth
async def lifted(user_id):
    """Promotions that hold something this member said.

    "Their words are in it" is a correlated EXISTS over the promotion's
    messages on author. EXISTS rather than a join to `messages` is also what
    dedupes: a promotion usually holds several messages of theirs, and a join would list the same
    promotion once per message. One row per post, structurally, with no DISTINCT
    to remember.

    Visibility is `readable_by`, which is not a precaution but the whole reason
    this reading was safe to build: a promotion inherits its room's space
    (promotions/routes.py sets `group_id = source_room.group_id`), so a private
    space's conversation is a group post and reaches that group's members only.
    Without this predicate a public profile would leak private rooms.
    """
    viewer_id = current_user_id()
    async with async_session() as db:
        if await db.get(User, user_id) is None:
            return jsonify({"error": "not_found"}), 404
        theirs = (
            select(Message.id)
            .join(PromotedMessage, PromotedMessage.message_id == Message.id)
            .where(
                PromotedMessage.post_id == PostPromotion.post_id,
                Message.author_id == user_id,
                Message.deleted_at.is_(None),
            )
            .exists()
        )
        posts = (
            await db.execute(
                select(Post)
                .join(PostPromotion, PostPromotion.post_id == Post.id)
                .where(Post.deleted_at.is_(None), readable_by(viewer_id), theirs)
                # Newest first, and only newest first. Whether a member's
                # most-reacted-to stretches should outrank recency is a ranking
                # question nobody has asked; the feed has one of those and this
                # does not need a second.
                .order_by(Post.created_at.desc())
                .limit(LIFTED_LIMIT)
            )
        ).scalars().all()
        items = await serialize_feed(db, list(posts), viewer_id)
    return jsonify({"items": items})


# --- Shared ground --------------------------------------------------------
# The middle question a member profile answers: not who they are, and not what
# you do about them, but where the two of you already overlap. It is the part
# that turns a stranger's page into a person you have context for.


def _shared_room_ids(viewer_id, other_id):
    """The intersection of two members' room memberships, as a subquery.

    BOTH halves are membership sets, so the result cannot contain a room the
    VIEWER is not in. That is the entire safety property of this endpoint, and
    it is why the intersection IS the query rather than a filter applied
    afterwards to "the rooms the other person is in": this is the one part of
    the profile whose wrong answer is invisible on screen — a leaked room
    renders exactly like a legitimate one, and the person reading it has no way
    to know.

    Correct, it discloses nothing new: the viewer can already open any of these
    rooms and read its member list.
    """
    mine = select(RoomMember.room_id).where(RoomMember.user_id == viewer_id)
    theirs = select(RoomMember.room_id).where(RoomMember.user_id == other_id)
    return select(Room.id).where(
        Room.id.in_(mine),
        Room.id.in_(theirs),
        # A DM is a conversation, not common ground — and the only DM the two of
        # you can share is the one with each other, so including them would put
        # "You're both in: Ana" on Ana's own page.
        Room.kind != "dm",
    )


async def _space_names(db, group_ids: set) -> dict:
    """Space names for a page of channels, in one query. Several spaces will
    each have a `general`, so "# design" alone does not say which one."""
    if not group_ids:
        return {}
    rows = await db.execute(select(Group.id, Group.name).where(Group.id.in_(group_ids)))
    return {gid: name for gid, name in rows.all()}


@users_bp.route("/<uuid:user_id>/shared-rooms", methods=["GET"])
@require_auth
async def shared_rooms(user_id):
    """The channels the viewer and this member are both in.

    Deliberately NOT filtered by blocks: a block hides what somebody *says*, not
    that they exist. Shared ground is not
    something they said, and the viewer arrived on this page on purpose.
    """
    viewer_id = current_user_id()
    async with async_session() as db:
        if await db.get(User, user_id) is None:
            return jsonify({"error": "not_found"}), 404
        # Your own profile has no common ground to report: the intersection with
        # yourself is every room you are in, listed under a heading that would
        # then be a lie.
        if user_id == viewer_id:
            return jsonify({"items": [], "total": 0}), 200

        shared = _shared_room_ids(viewer_id, user_id)
        total = await db.scalar(select(func.count()).select_from(shared.subquery()))
        # When each shared room last had something said in it. Ordering by the
        # room record's own updated_at (what the rail sorts by) would be
        # creation order here, because nothing about a room row changes when a
        # message lands in it — and the liveliest shared place is the whole
        # point of the section. Alphabetical would bury the room you both
        # actually live in under a channel neither has opened in a month.
        spoke = (
            select(Message.room_id, func.max(Message.created_at).label("at"))
            .where(Message.room_id.in_(shared), Message.deleted_at.is_(None), in_channel())
            .group_by(Message.room_id)
            .subquery()
        )
        rooms = (
            await db.execute(
                select(Room)
                .outerjoin(spoke, spoke.c.room_id == Room.id)
                .where(Room.id.in_(shared))
                # A room nobody has spoken in yet sorts by when it was made,
                # rather than falling to the bottom forever.
                .order_by(func.coalesce(spoke.c.at, Room.created_at).desc())
                .limit(SHARED_ROOMS_LIMIT)
            )
        ).scalars().all()
        names = await _space_names(db, {r.group_id for r in rooms if r.group_id})

    return jsonify(
        {
            "items": [
                {
                    "id": str(r.id),
                    "kind": r.kind,
                    "name": r.name,
                    # Nested, rather than the rail's flat group_id/group_name
                    # pair: a client drawing this section asks one question —
                    # which space, if any — and two parallel nullable fields are
                    # two chances to disagree.
                    "group": (
                        {"id": str(r.group_id), "name": names.get(r.group_id)}
                        if r.group_id
                        else None
                    ),
                }
                for r in rooms
            ],
            "total": total,
        }
    ), 200
