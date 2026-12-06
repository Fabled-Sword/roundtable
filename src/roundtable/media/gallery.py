"""A photo belongs to whoever uploaded it, and shows up where they can see it.

"anything they upload personal or otherwise should land in a steam of content
visible in a view of their profile".

Collection is automatic and needs no schema of its own: `media_assets.owner_id`
already records the uploader, so every asset is *already* in someone's gallery
the moment it exists. What this module decides is the only genuinely hard part —
**who else gets to see it there.**
"""
import uuid

from sqlalchemy import and_, func, or_, select

from roundtable.media.images import unlink_relpath
from roundtable.models.chat import Room, RoomMember
from roundtable.models.group import Group
from roundtable.models.media_asset import MediaAsset
from roundtable.models.photo_person import PhotoPerson
from roundtable.models.user import User

# A gallery shows photos. `media_assets` also holds audio clips now, and every
# query below filters on this — an asset's kind is not something a caller should
# have to remember, and a clip turning up in someone's photo grid is exactly the
# bug that only appears once somebody uploads one.
IMAGE = "image"
# The other kinds an asset can be, both deliberately absent from every query
# here. Soundboard clips are validated and stored by
# media/audio.py; attachments are kept verbatim by media/files.py, and a
# document has no business in a photo grid.
AUDIO = "audio"
FILE = "file"

# Gallery visibility, mirroring ck_media_visibility.
MEMBERS = "members"
PRIVATE = "private"
# How an asset entered the gallery, mirroring ck_media_source.
DIRECT = "direct"
SHARED = "shared"
# The bucket for photos that were never shared anywhere — `room_id IS NULL`.
# A reserved word rather than a room id, since there is no room to name.
UPLOADS = "uploads"
# Photos OTHER people posted that this member is in. Not an origin: every other
# bucket answers "where did they post this", this one answers "where do they
# appear", which is a claim made by others. Also a reserved word.
TAGGED = "tagged"

PAGE_SIZE = 60

# Mirrors media_assets.transcode_state — NULL for anything static, which is
# almost everything, and `ready` once an animation has actually landed.
TRANSCODE_READY = "ready"


def transcode_landed():
    """Photos the gallery may show: statics, and animations that finished.

    An animated upload whose transcode is queued or has failed is NOT a picture
    that happens to be missing an extra. It is a failed upload — "yes the
    failure disappears from their gallery" — and its
    still is deliberately withheld everywhere, not just in message bodies, for
    the same reason: a photograph sitting in a grid is the report that the
    upload worked.

    A `pending` one is hidden too, and for once that needs no separate argument.
    The state is transient by seconds, and appearing when it lands is exactly
    what a grid of finished pictures should do.
    """
    return or_(
        MediaAsset.transcode_state.is_(None),
        MediaAsset.transcode_state == TRANSCODE_READY,
    )


def parse_bucket(raw: str | None) -> tuple[str | None, bool]:
    """`(bucket, ok)` for a `?bucket=` value — a reserved word or a room id.

    An unparseable one is refused here rather than reaching SQL as
    `room_id = 'nonsense'`, which Postgres answers with a failed cast and the
    client with a 500. There is more than one reserved word, so a client can
    plausibly get it wrong, and it should be told so.

    Note this is validation, not access control: a viewer who names a room id
    they can't see still gets only the photos [visible_to] lets through.
    """
    bucket = (raw or "").strip()
    if not bucket:
        return None, True
    if bucket in (UPLOADS, TAGGED):
        return bucket, True
    try:
        uuid.UUID(bucket)
    except ValueError:
        return None, False
    return bucket, True


def room_reaches_community(room: Room | None) -> bool:
    """Is everything said here visible to the whole community?

    True for a main-space standing room and nothing else. A DM reaches two
    people. A group channel reaches that group — including a `public` group,
    whose visibility governs whether it can be *found*, not who can read it:
    "that membership-and-mute boundary is the group's entire reach"
    (models/group.py).
    """
    return room is not None and room.kind == "standing" and room.group_id is None


def collect_shared(assets, room: Room | None, author_id) -> None:
    """Promote the author's own images to gallery-visible after a community post.

    Called on message create and edit with ``BuiltBody.media_assets``. Mutates in
    the caller's session; the surrounding commit carries it.

    Two constraints, both load-bearing:

    **Only the author's own assets.** ``media_assets`` holds whatever the
    document *references*, and a document can reference any asset id. Without
    the owner check, writing ``<img mediaId=...>`` pointing at someone else's
    private photo would publish it to their profile — an escalation dressed up
    as a message.

    **Only ever widens.** There is no path here that turns `members` back into
    `private`; hiding a photo stays the owner's decision. The widening itself
    reveals nothing new — everyone in a community-wide room is already looking
    at the image — which is why re-sharing a photo the owner had hidden brings
    it back. They just showed it to everyone again.

    `source` is deliberately untouched: it records how an asset *entered* the
    gallery, so a direct upload that later gets shared stays `direct`.

    **Origin is recorded for every room, visibility only for community-wide
    ones.** These two do different jobs and must not share a guard: a DM photo
    still belongs to the "shared in that DM" bucket of its owner's own gallery,
    it just isn't shown to anybody else. Gating the origin on
    `room_reaches_community` too would leave every private photo uncategorised.
    """
    if room is None:
        return
    community = room_reaches_community(room)
    for asset in assets:
        if str(asset.owner_id) != str(author_id):
            continue
        # First-wins, so re-sharing an old picture doesn't move it out of the
        # bucket people already found it in. One asset stays one gallery entry.
        if asset.room_id is None:
            asset.room_id = room.id
        if community and asset.visibility != MEMBERS:
            asset.visibility = MEMBERS


def visible_to(viewer_id):
    """SQL predicate for "this viewer may see this photo in a gallery".

    Members-visible to anyone signed in, private to its owner. Enforced in the
    query rather than by hiding tiles client-side — a filter that only
    exists in the UI is not a permission, it is a suggestion.
    """
    return or_(
        MediaAsset.visibility == MEMBERS,
        MediaAsset.owner_id == viewer_id,
    )


def can_see_photo(viewer_id):
    """SQL predicate for "this viewer may lay eyes on this photo *at all*".

    A different question from [visible_to], and the two must not be merged.
    `visible_to` asks whether a photo belongs in a **gallery**; this asks whether
    the viewer has any business seeing the picture. A group member who saw it in
    their channel qualifies here without it being gallery-visible anywhere —
    which is exactly the case `visible_to` is right to exclude and this one is
    wrong to.

    Three clauses:

    - **yours** — the owner always sees their own;
    - **published** — `members` means the whole signed-in community already;
    - **you were in the room** — membership of the room it was first shared into.

    The third is what makes tagging possible inside a private group at all, and
    it is also the clause that leaks if it is loosened: `room_id` is the room the
    photo was shared into, and a NULL one (never shared) matches nobody, leaving
    such a photo to its owner alone.

    Used by every people-related check — who may tag, who may be tagged, whose
    "In photos" entries a viewer is shown — so that they cannot disagree.
    """
    return or_(
        MediaAsset.owner_id == viewer_id,
        MediaAsset.visibility == MEMBERS,
        select(RoomMember.id)
        .where(
            RoomMember.room_id == MediaAsset.room_id,
            RoomMember.user_id == viewer_id,
        )
        .exists(),
    )


async def who_can_see(db, asset_id, user_ids) -> set:
    """Which of `user_ids` may lay eyes on one photo.

    Shaped as a query joining the candidate users against the single asset row so
    it can run [can_see_photo] itself, rather than restating the rule in Python.
    Tagging checks two people at once — the tagger and the person being added —
    and a second implementation of the rule is exactly how one of them would
    eventually be checked against a stale copy of it.

    An unknown `asset_id` yields the empty set: no row, no permission.
    """
    ids = {u for u in user_ids if u is not None}
    if not ids:
        return set()
    rows = (
        await db.execute(
            select(User.id)
            .select_from(User, MediaAsset)
            .where(
                MediaAsset.id == asset_id,
                User.id.in_(ids),
                can_see_photo(User.id),
            )
        )
    ).scalars().all()
    return set(rows)


def _page(query, cursor, limit):
    """Apply the shared keyset window and ordering to a photo listing.

    Keyset on `(created_at, id)`: two photos uploaded in the same batch share a
    timestamp, and ordering by time alone would drop or repeat one of them at the
    page boundary. One helper because three listings page identically, and a
    fourth that got the tiebreak subtly wrong would only misbehave on batches.
    """
    if cursor is not None:
        ts, row_id = cursor
        query = query.where(
            or_(
                MediaAsset.created_at < ts,
                and_(MediaAsset.created_at == ts, MediaAsset.id < row_id),
            )
        )
    return query.order_by(MediaAsset.created_at.desc(), MediaAsset.id.desc()).limit(limit + 1)


async def _fetch_page(db, query, limit):
    """`(rows, next_cursor)` from a query already windowed by [_page]."""
    rows = (await db.execute(query)).scalars().all()
    if len(rows) > limit:
        rows = rows[:limit]
        return rows, (rows[-1].created_at, rows[-1].id)
    return rows, None


def _tagged_where(subject_id, viewer_id):
    """"Photos this member is in, that both they and the viewer may see."

    **Both** predicates, and the subject's is the interesting one. A tag is a
    claim made about someone by somebody else, and publishing one on their
    profile that they cannot even look at would be indefensible — they could not
    check it, and (since the remove is reached through this same bucket) could
    not act on it either. So losing access to the room a photo was shared in
    takes the entry off your profile for everyone, not just for you.

    The viewer's predicate is the ordinary one: this never shows anybody a
    picture they couldn't already see.
    """
    return (
        MediaAsset.kind == IMAGE,
        transcode_landed(),
        PhotoPerson.user_id == subject_id,
        PhotoPerson.removed_at.is_(None),
        can_see_photo(subject_id),
        can_see_photo(viewer_id),
    )


async def list_tagged_photos(db, subject_id, viewer_id, cursor=None, limit=PAGE_SIZE):
    """The "In photos" bucket: pictures other people posted that this member is in.

    Ordered by the PHOTO's date rather than the tag's, so it reads as one stream
    with the rest of the profile's buckets — a picture doesn't jump to the top
    because somebody belatedly noticed who was in it.
    """
    query = (
        select(MediaAsset)
        .join(PhotoPerson, PhotoPerson.media_asset_id == MediaAsset.id)
        .where(*_tagged_where(subject_id, viewer_id))
    )
    return await _fetch_page(db, _page(query, cursor, limit), limit)


async def count_tagged(db, subject_id, viewer_id) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(MediaAsset)
            .join(PhotoPerson, PhotoPerson.media_asset_id == MediaAsset.id)
            .where(*_tagged_where(subject_id, viewer_id))
        )
    ).scalar_one()


async def list_photos(db, owner_id, viewer_id, bucket=None, cursor=None, limit=PAGE_SIZE):
    """One member's photo stream, newest first, as `(assets, next_cursor)`.

    `bucket` narrows to where the photos were posted: a room id, or the string
    `uploads` for ones that were never shared anywhere. One stream with a filter
    over it, not several separate places — "that same sorting exists in their
    profile".

    The bucket is NOT access control. A viewer who names a room id they can't
    see still gets only photos `visible_to` lets through; the worst they learn
    is that a room they already guessed at may exist, which `rooms` would tell
    them anyway.
    """
    query = select(MediaAsset).where(
        MediaAsset.kind == IMAGE,
        transcode_landed(),
        MediaAsset.owner_id == owner_id,
        visible_to(viewer_id),
    )
    if bucket == UPLOADS:
        query = query.where(MediaAsset.room_id.is_(None))
    elif bucket is not None:
        query = query.where(MediaAsset.room_id == bucket)
    return await _fetch_page(db, _page(query, cursor, limit), limit)


async def list_room_photos(db, room_id, cursor=None, limit=PAGE_SIZE):
    """Everything posted in one channel, newest first, as `(assets, next_cursor)`.

    **`visibility` deliberately does not apply here.** It governs a member's
    profile gallery; this is the channel's own. Everyone reading the room
    already saw these pictures in the transcript, and hiding one from a profile
    was never a claim to have taken it back — the web copy says "Hidden from
    your profile" for exactly that reason.

    Access control is the room, and the caller checks it: if you can read the
    channel you can see what was posted in it.
    """
    query = select(MediaAsset).where(
        MediaAsset.kind == IMAGE, transcode_landed(), MediaAsset.room_id == room_id
    )
    return await _fetch_page(db, _page(query, cursor, limit), limit)


async def origins_for(db, viewer_id, room_ids) -> dict:
    """`{room_id_str: origin}` for the rooms this viewer is allowed to be told about.

    **A room's name is information in its own right.** Private groups are hidden
    from the directory and a DM is a named person, so a photo its owner made
    visible must not arrive carrying "shared in #quiet-planning". Rooms the
    viewer isn't in are simply absent from this map, and the caller renders
    nothing — not "hidden", which would confirm the room exists.

    Membership is the whole test, and it already handles every case: auto-join
    puts everyone in the main rooms, group channels sync their members, and a
    DM's members are its participants.

    Resolved once per request rather than per photo.
    """
    ids = {r for r in room_ids if r is not None}
    if not ids:
        return {}

    visible = set(
        (
            await db.execute(
                select(RoomMember.room_id).where(
                    RoomMember.user_id == viewer_id, RoomMember.room_id.in_(ids)
                )
            )
        ).scalars().all()
    )
    if not visible:
        return {}

    rooms = (await db.execute(select(Room).where(Room.id.in_(visible)))).scalars().all()
    group_names = await _group_names(db, {r.group_id for r in rooms if r.group_id})
    dm_labels = await _dm_labels(db, viewer_id, [r.id for r in rooms if r.kind == "dm"])

    out = {}
    for room in rooms:
        out[str(room.id)] = {
            "room_id": str(room.id),
            "kind": room.kind,
            # A DM has no name of its own — it's whoever else is in it. Safe to
            # say here precisely because the viewer is one of the participants.
            "label": dm_labels.get(room.id, "Direct message") if room.kind == "dm" else room.name,
            # Several spaces will each have a `general`; a flat list of identical
            # labels is unusable (same reason serialize_room carries this).
            "group_name": group_names.get(room.group_id),
        }
    return out


async def _group_names(db, group_ids) -> dict:
    ids = {g for g in group_ids if g is not None}
    if not ids:
        return {}
    rows = (await db.execute(select(Group.id, Group.name).where(Group.id.in_(ids)))).all()
    return {gid: name for gid, name in rows}


async def _dm_labels(db, viewer_id, room_ids) -> dict:
    """{room_id: other participant's display name} for the viewer's own DMs."""
    if not room_ids:
        return {}
    rows = (
        await db.execute(
            select(RoomMember.room_id, User.display_name)
            .join(User, User.id == RoomMember.user_id)
            .where(RoomMember.room_id.in_(room_ids), RoomMember.user_id != viewer_id)
        )
    ).all()
    return {room_id: name for room_id, name in rows}


async def count_buckets(db, owner_id, viewer_id) -> tuple[int, list[dict]]:
    """`(total, buckets)` — the filter's options, counted under the listing's ACL.

    A bucket per place this member has posted photos the viewer may see, plus
    `uploads` for ones that were never shared. Sorted biggest first so the
    busiest channels lead.

    **The buckets need not sum to `total`.** A photo from a room the viewer
    can't see is still in the stream if its owner made it visible, but it has no
    bucket to belong to — naming one would be the leak this all avoids. `total`
    is the authoritative count. "In photos" doesn't sum either, for a different
    reason: those photos belong to other people and were never in this stream.

    Every bucket carries `key`, the value to send back as `?bucket=`. Clients
    used to derive it (`room_id ?? "uploads"`), which stops working the moment a
    second reserved word exists — `tagged` and `uploads` both have a null
    room_id and would collapse into each other.
    """
    rows = (
        await db.execute(
            select(MediaAsset.room_id, func.count())
            .where(
                MediaAsset.kind == IMAGE,
                transcode_landed(),
                MediaAsset.owner_id == owner_id,
                visible_to(viewer_id),
            )
            .group_by(MediaAsset.room_id)
        )
    ).all()
    total = sum(n for _room_id, n in rows)

    origins = await origins_for(db, viewer_id, [room_id for room_id, _n in rows])
    buckets = []
    for room_id, n in rows:
        if room_id is None:
            buckets.append(
                {"key": UPLOADS, "room_id": None, "label": "Uploads", "group_name": None, "count": n}
            )
        elif (origin := origins.get(str(room_id))) is not None:
            buckets.append({"key": str(room_id), **origin, "count": n})
    buckets.sort(key=lambda b: (-b["count"], b["label"] or ""))

    # Appended after the sort, so it always sits at the end of the row rather
    # than mixed in among the channels by size. It isn't a place this member
    # posted, and a chip row that reads "hiking · general · In photos" makes the
    # difference legible in a way sorting it into third position would not.
    if tagged := await count_tagged(db, owner_id, viewer_id):
        buckets.append(
            {"key": TAGGED, "room_id": None, "label": "In photos", "group_name": None, "count": tagged}
        )
    return total, buckets


def rendition_paths(asset) -> set[str]:
    """The distinct files backing an asset.

    A set, not a list: renditions larger than the source collapse onto the same
    file, so "800" and "1600" are routinely one path.
    """
    return set(asset.renditions.values())


def unlink_renditions(asset, media_root: str) -> None:
    """Remove an asset's files from disk, tolerating ones already gone.

    The multi-file case of `unlink_relpath`, which carries the reasoning for
    why a missing file is not an error.
    """
    for relpath in rendition_paths(asset):
        unlink_relpath(relpath, media_root)
