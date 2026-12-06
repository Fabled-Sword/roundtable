from quart import Blueprint, jsonify, request
from sqlalchemy import distinct, func, or_, select

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.blocks.service import blocked_scope
from roundtable.chat.serialize import serialize_message
from roundtable.models import async_session
from roundtable.models.chat import Message, Room, RoomMember, in_channel
from roundtable.models.event import Event
from roundtable.models.group import Group, GroupMember
from roundtable.models.post import Post
from roundtable.models.user import User
from roundtable.posts.audience import readable_by
from roundtable.posts.routes import serialize_feed
from roundtable.users.loaders import load_users_by_ids

search_bp = Blueprint("search", __name__, url_prefix="/api")

# Canonical result buckets. `types` (plural) selects a subset for the grouped
# typeahead; `type` (singular) picks one for the paginated "see all" view. Order
# here is the display order.
ALL_TYPES = ("posts", "people", "groups", "events", "messages")
# Grouped/typeahead mode: a few per bucket (typeahead default; see-all sends more).
DEFAULT_GROUP_LIMIT = 5
MAX_GROUP_LIMIT = 50
# Single-type "see all" page size.
DEFAULT_PAGE_LIMIT = 30
MAX_PAGE_LIMIT = 50


def _ilike_pattern(q: str) -> str:
    """Escape LIKE wildcards so user input can't inject % / _ patterns."""
    safe = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{safe}%"


def _my_group_ids(user_id):
    """Subquery: group ids the viewer belongs to (any role)."""
    return select(GroupMember.group_id).where(GroupMember.user_id == user_id)


def _visible_group_ids(user_id):
    """Subquery: group ids whose content the viewer may find — public groups plus
    their own memberships. The visibility boundary, NOT the home feed's curated
    membership+mute subset."""
    return select(Group.id).where(
        or_(Group.visibility == "public", Group.id.in_(_my_group_ids(user_id)))
    )


def _not_blocked(stmt, column, user_id):
    """Drop anything authored by somebody this viewer has blocked.

    In SQL rather than over the rows, because every builder here is both paged
    and counted: a page filtered afterwards comes back short of the size it
    promised, and `total` would advertise matches the reader can never reach.
    Blocking is the one predicate this file was missing entirely — see
    blocks/service.py, where the contract lives.

    Applied to what somebody SAID — posts and messages. Not to the people
    bucket, and not to groups or events: a community's calendar is not the
    property of whoever happened to create the row, and losing an event because
    you blocked its organiser is a different, worse surprise.
    """
    scope = blocked_scope(user_id)
    return stmt if scope is None else stmt.where(column.not_in(scope))


def _visible_posts_scope(user_id):
    """Which posts the viewer may find — the shared read-side ACL, not a copy of
    it. Search is where a leak is quietest, so it gets the same predicate the
    permalink and the group stream use.

    Was "community post, any announcement, or a post in a group they can SEE",
    where seeing meant public-or-joined. That arm outlived
    its premise: a post was authored content then, and since the promotion pivot
    it is a channel's transcript, which belongs to the people in the space.
   Finding a public group and reading what its members
    said in it are now different permissions.
    """
    return readable_by(user_id)


def _post_search_stmt(tsquery, user_id):
    """Base post query (shared by every posts mode): a post matches on its own
    body, scoped to what the viewer may see.

    Discussion is not searched here: it lives in the channels, which this same
    endpoint reaches under `type=messages`."""
    return _not_blocked(
        select(Post)
        .where(Post.deleted_at.is_(None))
        .where(_visible_posts_scope(user_id))
        .where(Post.body_search.op("@@")(tsquery)),
        Post.author_id,
        user_id,
    )


# --- per-type result builders (offset-paginated, ACL-scoped) -----------------

async def _query_posts(db, tsquery, user_id, offset, limit):
    stmt = (
        _post_search_stmt(tsquery, user_id)
        .order_by(Post.last_activity_at.desc(), Post.id.desc())
        .distinct()
        .offset(offset)
        .limit(limit)
    )
    posts = list((await db.execute(stmt)).scalars().all())
    return await serialize_feed(db, posts, user_id)


def _people_stmt(pattern):
    """Members matching the query. Blocked ones INCLUDED, deliberately.

    A block hides what somebody says, not that they exist.
    Hiding the person too would make the block the one action in
    the app you cannot walk back by looking for the person you took it against
    — you would have to already know where the block list lives to undo one.

    So this differs from the composer's @mention picker (users/routes `search`,
    which does drop them), and for a reason the two surfaces do not share:
    picking a name there ADDRESSES that person, which is the thing a block is
    for. Finding them here only shows you a profile.

    Shared with the counter below so the header cannot advertise a different
    number from the one the pages return.
    """
    return select(User).where(
        User.display_name.ilike(pattern, escape="\\") | User.handle.ilike(pattern, escape="\\")
    )


async def _query_people(db, pattern, offset, limit):
    rows = (
        await db.execute(
            _people_stmt(pattern).order_by(User.display_name).offset(offset).limit(limit)
        )
    ).scalars().all()
    return [u.to_public_dict() for u in rows]


async def _query_groups(db, pattern, user_id, offset, limit):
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
            .where(or_(Group.visibility == "public", Group.id.in_(list(mine))))
            .where(Group.name.ilike(pattern, escape="\\") | Group.description.ilike(pattern, escape="\\"))
            .order_by(Group.name)
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    counts = await _member_counts(db, [g.id for g in rows])
    return [g.to_dict(role=mine.get(g.id), member_count=counts.get(g.id, 0)) for g in rows]


async def _member_counts(db, group_ids):
    if not group_ids:
        return {}
    rows = (
        await db.execute(
            select(GroupMember.group_id, func.count())
            .where(GroupMember.group_id.in_(group_ids))
            .group_by(GroupMember.group_id)
        )
    ).all()
    return {gid: n for gid, n in rows}


async def _query_events(db, pattern, user_id, offset, limit):
    rows = (
        await db.execute(
            select(Event)
            .where(or_(Event.group_id.is_(None), Event.group_id.in_(_visible_group_ids(user_id))))
            .where(_event_match(pattern))
            .order_by(Event.starts_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return [e.to_dict() for e in rows]


def _event_match(pattern):
    return (
        Event.title.ilike(pattern, escape="\\")
        | Event.description.ilike(pattern, escape="\\")
        | Event.location.ilike(pattern, escape="\\")
    )


def _message_stmt(tsquery, user_id):
    # Membership-scoped: only messages in rooms the viewer belongs to.
    #
    # A blocked author is DROPPED here rather than tombstoned. A tombstone earns
    # its place in a transcript, where the gap would break the thread of a
    # conversation; in a list of results it is a row saying only "someone you
    # blocked said something matching your search".
    return _not_blocked(
        select(Message)
        .join(RoomMember, RoomMember.room_id == Message.room_id)
        .where(
            RoomMember.user_id == user_id,
            Message.deleted_at.is_(None),
            # A channel message opens its place in the channel; a reply opens
            # its post, so only a reply on a post still up is a result.
            or_(
                in_channel(),
                Message.thread_post_id.in_(select(Post.id).where(Post.deleted_at.is_(None))),
            ),
            Message.body_search.op("@@")(tsquery),
        ),
        Message.author_id,
        user_id,
    )


async def _query_messages(db, tsquery, user_id, offset, limit):
    rows = (
        await db.execute(
            _message_stmt(tsquery, user_id)
            .order_by(Message.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    authors = await load_users_by_ids(db, {m.author_id for m in rows})
    room_ids = {m.room_id for m in rows}
    rooms = (
        {r.id: r for r in (await db.execute(select(Room).where(Room.id.in_(room_ids)))).scalars().all()}
        if room_ids
        else {}
    )
    out = []
    for m in rows:
        d = serialize_message(m, authors.get(m.author_id))
        room = rooms.get(m.room_id)
        # Chat results need their room for context ("in General") + navigation.
        d["room"] = {"id": str(m.room_id), "name": room.name if room else None, "kind": room.kind if room else None}
        out.append(d)
    return out


async def _fetch_type(db, t, tsquery, pattern, user_id, offset, limit):
    if t == "posts":
        return await _query_posts(db, tsquery, user_id, offset, limit)
    if t == "people":
        return await _query_people(db, pattern, offset, limit)
    if t == "groups":
        return await _query_groups(db, pattern, user_id, offset, limit)
    if t == "events":
        return await _query_events(db, pattern, user_id, offset, limit)
    if t == "messages":
        return await _query_messages(db, tsquery, user_id, offset, limit)
    return []


# --- per-type counts (for the see-all header) --------------------------------

async def _count_type(db, t, tsquery, pattern, user_id):
    if t == "posts":
        # Counts the same rows _post_search_stmt selects, block predicate
        # included — a total that outruns what the pages can reach is a "see
        # all" link promising results nobody can get to.
        stmt = _not_blocked(
            select(func.count(distinct(Post.id)))
            .select_from(Post)
            .where(Post.deleted_at.is_(None))
            .where(_visible_posts_scope(user_id))
            .where(Post.body_search.op("@@")(tsquery)),
            Post.author_id,
            user_id,
        )
    elif t == "people":
        stmt = select(func.count()).select_from(_people_stmt(pattern).subquery())
    elif t == "groups":
        stmt = (
            select(func.count())
            .select_from(Group)
            .where(or_(Group.visibility == "public", Group.id.in_(_my_group_ids(user_id))))
            .where(Group.name.ilike(pattern, escape="\\") | Group.description.ilike(pattern, escape="\\"))
        )
    elif t == "events":
        stmt = (
            select(func.count())
            .select_from(Event)
            .where(or_(Event.group_id.is_(None), Event.group_id.in_(_visible_group_ids(user_id))))
            .where(_event_match(pattern))
        )
    elif t == "messages":
        stmt = select(func.count()).select_from(_message_stmt(tsquery, user_id).subquery())
    else:
        return 0
    return (await db.execute(stmt)).scalar() or 0


# --- endpoint ----------------------------------------------------------------

@search_bp.route("/search", methods=["GET"])
@require_auth
async def search():
    user_id = current_user_id()
    q = (request.args.get("q") or "").strip()
    # `type` (singular) → paginated single-kind "see all"; anything else (an
    # explicit `types` list or a bare query) → the grouped multi-kind typeahead,
    # which defaults to all kinds when `types` is absent.
    if request.args.get("type") is not None:
        return await _search_single(user_id, q, request.args.get("type"))
    return await _search_grouped(user_id, q)


async def _search_grouped(user_id, q):
    requested = {t.strip() for t in (request.args.get("types") or "").split(",") if t.strip()}
    types = [t for t in ALL_TYPES if t in requested] or list(ALL_TYPES)
    limit = _clamp(request.args.get("limit"), DEFAULT_GROUP_LIMIT, MAX_GROUP_LIMIT)

    out: dict = {t: [] for t in ALL_TYPES}
    has_more = {t: False for t in ALL_TYPES}
    if not q:
        return jsonify({**out, "has_more": has_more}), 200

    tsquery = func.websearch_to_tsquery("english", q)
    pattern = _ilike_pattern(q)
    async with async_session() as db:
        for t in types:
            # Over-fetch by one to learn whether a "see all" is worth offering.
            items = await _fetch_type(db, t, tsquery, pattern, user_id, 0, limit + 1)
            has_more[t] = len(items) > limit
            out[t] = items[:limit]

    return jsonify({**out, "has_more": has_more}), 200


async def _search_single(user_id, q, t):
    if t not in ALL_TYPES:
        return jsonify({"error": "invalid_type"}), 400

    offset = max(0, _int_arg(request.args.get("offset"), 0))
    limit = _clamp(request.args.get("limit"), DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT)
    if not q:
        return jsonify({"items": [], "next_offset": None, "total": 0}), 200

    tsquery = func.websearch_to_tsquery("english", q)
    pattern = _ilike_pattern(q)
    async with async_session() as db:
        items = await _fetch_type(db, t, tsquery, pattern, user_id, offset, limit + 1)
        has_more = len(items) > limit
        items = items[:limit]
        total = await _count_type(db, t, tsquery, pattern, user_id)
        next_offset = offset + limit if has_more else None

    return jsonify({"items": items, "next_offset": next_offset, "total": total}), 200


def _int_arg(raw, default):
    try:
        return int(raw) if raw is not None else default
    except (ValueError, TypeError):
        return default


def _clamp(raw, default, maximum):
    return max(1, min(_int_arg(raw, default), maximum))
