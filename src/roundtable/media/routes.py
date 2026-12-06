import asyncio
import os
import uuid
from datetime import datetime, timezone

from quart import Blueprint, jsonify, request, send_from_directory
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from roundtable.auth.capabilities import has_capability
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.config import Config
from roundtable.content.cursor import decode_cursor, encode_cursor
from roundtable.media.gallery import (
    AUDIO,
    DIRECT,
    FILE,
    IMAGE,
    MEMBERS,
    PRIVATE,
    SHARED,
    TAGGED,
    count_buckets,
    list_photos,
    list_room_photos,
    list_tagged_photos,
    origins_for,
    parse_bucket,
    unlink_renditions,
    who_can_see,
)
from roundtable.media.audio import InvalidAudioError, process_audio
from roundtable.media.files import (
    # Aliased: media.images exports a constant of the same name, and whichever
    # import came second silently won — which would have served every download
    # as image/webp.
    OUTPUT_MIME as FILE_MIME,
    InvalidFileError,
    parse_extensions,
    process_file,
    safe_filename,
)
from roundtable.jobs.queue import enqueue, kick
from roundtable.media.images import OUTPUT_MIME, InvalidImageError, is_animated, process_image
from roundtable.media.transcode import FAILED, PENDING, stage, staging_path, unstage
from roundtable.media.people import (
    candidates_query,
    entry_query,
    is_tombstoned,
    live_people_query,
    may_remove,
    person_dict,
)
from roundtable.models import async_session
from roundtable.models.chat import RoomMember
from roundtable.models.media_asset import MediaAsset
from roundtable.invites.service import get_settings
from roundtable.notifications.emit import notify
from roundtable.models.photo_person import PhotoPerson
from roundtable.models.user import User
from roundtable.notifications.push import schedule_push
from roundtable.users.loaders import load_users_by_ids

media_bp = Blueprint("media", __name__)


@media_bp.route("/api/media/upload", methods=["POST"])
@require_auth
async def upload():
    user_id = current_user_id()

    files = await request.files
    form = await request.form
    file = files.get("file")
    if file is None or not file.filename:
        return jsonify({"error": "no_file"}), 400

    data = file.read()
    if not data:
        return jsonify({"error": "empty_file"}), 400
    # MAX_CONTENT_LENGTH rejects oversize bodies before we get here; this is a
    # defensive second check against the configured cap.
    if len(data) > Config.MAX_UPLOAD_BYTES:
        return jsonify({"error": "file_too_large"}), 413

    # What the caller says it is sending. Explicit rather than sniffed, because
    # the two validators are strict either way — the claim only decides which
    # one runs, and a wrong claim is rejected by the validator it selected.
    # Defaults to image, which is every existing caller.
    kind = (form.get("kind") or "").strip() or IMAGE
    if kind not in (IMAGE, AUDIO, FILE):
        return jsonify({"error": "invalid_kind"}), 400

    if kind == FILE:
        return await _store_file(user_id, data, file.filename)

    if kind == AUDIO:
        try:
            clip = await asyncio.get_event_loop().run_in_executor(
                None, process_audio, data, Config.MEDIA_ROOT
            )
        except InvalidAudioError as exc:
            return jsonify({"error": "invalid_audio", "detail": str(exc)}), 400
        return await _store_clip(user_id, clip)

    # Pillow work is CPU-bound — keep it off the event loop.
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None, process_image, data, Config.MEDIA_ROOT
        )
    except InvalidImageError:
        return jsonify({"error": "invalid_image"}), 400

    # An upload headed straight for the profile gallery says so. Everything else
    # is composer-bound and stays `shared` — it becomes gallery-visible only if
    # the message actually lands somewhere community-wide (media/gallery.py).
    direct = (form.get("source") or "").strip() == DIRECT
    # Choosing to put a photo on your own profile IS the explicit act that earns
    # `members`, so a direct upload defaults to visible — but the client may say
    # otherwise for something personal, and "personal or otherwise" was the
    # operator's phrasing for what the gallery holds.
    visibility = PRIVATE
    if direct:
        visibility = PRIVATE if (form.get("visibility") or "").strip() == PRIVATE else MEMBERS

    # A header read, not a decode — cheap enough to do inline, and it has to be
    # done here: `animated` must be true before the member can send, because the
    # body HTML is built at send time and then persisted. Deferring the FLAG
    # (rather than just the frames) would make a quickly-sent message
    # permanently static with nothing to notice. See media/transcode.py.
    moving = is_animated(data)

    async with async_session() as session_db:
        asset = MediaAsset(
            owner_id=user_id,
            kind="image",
            mime=OUTPUT_MIME,
            byte_size=len(data),
            width=result["width"],
            height=result["height"],
            renditions=result["renditions"],
            source=DIRECT if direct else SHARED,
            visibility=visibility,
            animated=moving,
            transcode_state=PENDING if moving else None,
        )
        session_db.add(asset)
        if moving:
            await session_db.flush()  # the staging file and the job need the id
            # BEFORE the commit, deliberately. Another worker can claim the job
            # the instant it is visible, and a claim that finds no source marks
            # the asset failed — so the bytes must already be on disk by the
            # time the row exists. A commit that then fails leaves an orphan
            # staging file, which retention sweeps; the reverse order would
            # produce a false failure the member actually sees.
            #
            # Staged outside MEDIA_ROOT: these are the only bytes in the system
            # that have not been decoded and re-encoded, and /media/ serves that
            # directory by path.
            await asyncio.get_event_loop().run_in_executor(None, stage, asset.id, data)
            # Queued inside the transaction that creates the asset: if the asset
            # exists, so does the intent to transcode it, across a crash or a
            # deploy in between.
            await enqueue(session_db, "transcode", "media_asset", asset.id)
        await session_db.commit()
        await session_db.refresh(asset)
        payload = asset.to_dict()
    if moving:
        kick()
    return jsonify(payload), 201


async def _store_file(user_id, data: bytes, filename: str):
    """Keep an arbitrary file, if this instance carries that sort.

    The allowlist and the cap are the operator's (site_settings); the refusal
    of anything runnable is not (media/files.py). Never given a room or a
    visibility: those are the photo gallery's vocabulary and a document has no
    business in a profile grid — the same call _store_clip makes.
    """
    async with async_session() as db:
        settings = await get_settings(db)
        allowed = parse_extensions(settings.attachment_extensions)
        max_bytes = settings.attachment_max_mb * 1024 * 1024
        await db.commit()  # persist the singleton if get_settings had to create it

    try:
        stored = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: process_file(
                data, filename, Config.MEDIA_ROOT, allowed=allowed, max_bytes=max_bytes
            ),
        )
    except InvalidFileError as exc:
        return jsonify({"error": "invalid_file", "detail": str(exc)}), 400

    async with async_session() as db:
        asset = MediaAsset(
            owner_id=user_id,
            kind=FILE,
            mime=stored["mime"],
            filename=stored["filename"],
            byte_size=stored["byte_size"],
            renditions={"source": stored["relpath"]},
            source=DIRECT,
            visibility=PRIVATE,
        )
        db.add(asset)
        await db.commit()
        await db.refresh(asset)
        payload = asset.to_dict()
    return jsonify(payload), 201


async def _store_clip(user_id, clip: dict):
    """Write the row for a validated audio clip.

    Always `private`, and never given a room: `visibility` and `room_id` are the
    photo gallery's vocabulary, and a clip has no business appearing in one.
    Whatever ends up pointing at a soundboard clip will be the soundboard, not a
    profile grid.
    """
    async with async_session() as db:
        asset = MediaAsset(
            owner_id=user_id,
            kind=AUDIO,
            mime=clip["mime"],
            byte_size=clip["byte_size"],
            duration_ms=clip["duration_ms"],
            # One entry, because a clip is stored as uploaded. Same column as an
            # image's renditions so unlinking and serving stay one code path.
            renditions={"source": clip["relpath"]},
            source=DIRECT,
            visibility=PRIVATE,
        )
        db.add(asset)
        await db.commit()
        await db.refresh(asset)
        payload = asset.to_dict()
    return jsonify(payload), 201


@media_bp.route("/api/users/<uuid:user_id>/photos", methods=["GET"])
@require_auth
async def gallery(user_id):
    """A member's photo stream — "a view of their profile", not a file manager.

    The viewer's own private photos come back in their own stream; nobody
    else's do. That filtering happens in SQL, so a client that forgets to hide
    something never had it in the first place.

    `bucket=tagged` is the one bucket that isn't this member's own photos: it is
    pictures OTHER people posted that they're in. Same endpoint rather than a
    parallel one, because from the profile's point of view it is one more filter
    over one stream — which is also why every item carries its `owner`.
    """
    viewer_id = current_user_id()
    bucket, ok = parse_bucket(request.args.get("bucket"))
    if not ok:
        return jsonify({"error": "invalid_bucket"}), 400
    raw_cursor = request.args.get("cursor")
    cursor = decode_cursor(raw_cursor) if raw_cursor else None

    async with async_session() as db:
        if await db.get(User, user_id) is None:
            return jsonify({"error": "not_found"}), 404
        if bucket == TAGGED:
            rows, next_key = await list_tagged_photos(db, user_id, viewer_id, cursor=cursor)
        else:
            rows, next_key = await list_photos(db, user_id, viewer_id, bucket=bucket, cursor=cursor)
        origins = await origins_for(db, viewer_id, [a.room_id for a in rows])
        owners = await load_users_by_ids(db, {a.owner_id for a in rows})
        items = [
            {
                **a.gallery_dict(origins.get(str(a.room_id))),
                # Redundant on a member's own buckets and essential on `tagged`,
                # where the photos are someone else's. Carried on all of them so
                # a gallery item is one shape whichever filter produced it.
                "owner": owners[a.owner_id].to_public_dict() if a.owner_id in owners else None,
            }
            for a in rows
        ]
        # Only on the first page — the buckets don't change as you scroll, and
        # recounting per page would be work spent to produce the same numbers.
        total, buckets = (None, None) if cursor else await count_buckets(db, user_id, viewer_id)
    return jsonify({
        "items": items,
        "next_cursor": encode_cursor(*next_key) if next_key else None,
        "total": total,
        "buckets": buckets,
    }), 200


@media_bp.route("/api/chat/rooms/<uuid:room_id>/photos", methods=["GET"])
@require_auth
async def room_gallery(room_id):
    """Everything posted in one channel.

    Access control is the channel itself — read the room, see its pictures — so
    membership is the only check. Per-photo `visibility` is not consulted: it
    governs a member's profile gallery, and everyone here already saw these in
    the transcript.
    """
    viewer_id = current_user_id()
    raw_cursor = request.args.get("cursor")
    cursor = decode_cursor(raw_cursor) if raw_cursor else None

    async with async_session() as db:
        membership = (
            await db.execute(
                select(RoomMember).where(
                    RoomMember.room_id == room_id, RoomMember.user_id == viewer_id
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            # Same answer whether the room is missing or merely not yours — a
            # 403 here would confirm a private channel exists.
            return jsonify({"error": "not_found"}), 404

        rows, next_key = await list_room_photos(db, room_id, cursor=cursor)
        owners = await load_users_by_ids(db, {a.owner_id for a in rows})
        items = [
            {
                **a.to_dict(),
                # Who posted it — the thing a channel gallery is missing without
                # it, since one room's photos come from many people.
                "owner": owners[a.owner_id].to_public_dict() if a.owner_id in owners else None,
            }
            for a in rows
        ]
    return jsonify({
        "items": items,
        "next_cursor": encode_cursor(*next_key) if next_key else None,
    }), 200


async def _owned_asset(db, asset_id, user_id):
    """`(asset, None)` when `user_id` owns the asset, else `(None, response)`:
    404 when there is no such asset, 403 when it is somebody else's."""
    asset = await db.get(MediaAsset, asset_id)
    if asset is None:
        return None, (jsonify({"error": "not_found"}), 404)
    if str(asset.owner_id) != str(user_id):
        return None, (jsonify({"error": "forbidden"}), 403)
    return asset, None


@media_bp.route("/api/media/<uuid:asset_id>/transcode", methods=["POST"])
@require_auth
async def retry_transcode(asset_id):
    """Try again to convert a failed upload.

    Offered for `failed`, and only to the owner. `failed` is every way a
    transcode can end badly, including a size refusal, which is retryable
    because the wall it hits is an admin setting: raise the ceiling and the
    same file goes through. That is the point of telling the member to ask an
    admin.

    The source can also have been swept — a failed transcode keeps its original
    for a week (retention.py), and after that there is nothing left to work
    from. That is a 409 with a reason rather than a job that fails silently.
    """
    user_id = current_user_id()
    async with async_session() as db:
        asset, err = await _owned_asset(db, asset_id, user_id)
        if err:
            return err
        if asset.transcode_state != FAILED:
            return jsonify({"error": "not_retryable", "state": asset.transcode_state}), 409
        if not os.path.exists(staging_path(asset_id)):
            return jsonify({"error": "source_expired"}), 409
        asset.transcode_state = PENDING
        asset.transcode_error = None
        await enqueue(db, "transcode", "media_asset", asset_id)
        await db.commit()
        payload = asset.to_dict()
    kick()
    return jsonify(payload), 200


@media_bp.route("/api/media/<uuid:asset_id>/transcode", methods=["GET"])
@require_auth
async def transcode_reason(asset_id):
    """Why this upload did not go through. Owner only.

    An endpoint rather than an attribute in the body, and that is the whole
    reason it exists: `body_html` is rendered once and read by everybody in the
    room. A decoder's complaint about somebody's file is that person's
    business, and a size refusal names the operator's ceiling, which is nobody
    else's either.

    404 rather than 403 for someone else's asset — the id is in a body they can
    read, so confirming it exists tells them nothing, but the reason is still
    not theirs and the flat answer is the simpler contract.

    `retryable` is the server's answer, not the client's to derive: it depends
    on whether the staged original survived retention, which only this side
    knows. Three clients deriving one rule is how they come to disagree.
    """
    user_id = current_user_id()
    async with async_session() as db:
        asset = await db.get(MediaAsset, asset_id)
        if asset is None or str(asset.owner_id) != str(user_id):
            return jsonify({"error": "not_found"}), 404
        state = asset.transcode_state
        error = asset.transcode_error
    return jsonify(
        {
            "id": str(asset_id),
            "state": state,
            "error": error,
            "retryable": state == FAILED and os.path.exists(staging_path(asset_id)),
        }
    ), 200


@media_bp.route("/api/media/<uuid:asset_id>/transcode", methods=["DELETE"])
@require_auth
async def discard_failed_transcode(asset_id):
    """Remove an upload that failed to convert. Owner only.

    The still is never shown for an unlanded animation, so merely dismissing
    the failure would leave a blank space with nothing to act on. There are two
    honest things to do with a failed upload — try again, or be rid of it — and
    this is the second.

    Refuses on anything but `failed`. A `ready` asset is a working picture and
    has an ordinary delete of its own; a `pending` one has not finished failing.
    """
    user_id = current_user_id()
    async with async_session() as db:
        asset, err = await _owned_asset(db, asset_id, user_id)
        if err:
            return err
        if asset.transcode_state != FAILED:
            return jsonify({"error": "not_failed", "state": asset.transcode_state}), 409
        created_at = asset.created_at
        # Files first: a row with no files reads as a broken photo the owner can
        # try to delete again, where files with no row are invisible litter.
        unlink_renditions(asset, Config.MEDIA_ROOT)
        await db.delete(asset)
        await db.commit()
    # Nothing will read the original again.
    unstage(asset_id)
    await _rerender_after_discard(asset_id, created_at)
    return "", 204


async def _rerender_after_discard(asset_id, created_at) -> None:
    """Repaint the bodies that were showing the failure.

    Without this the member removes the upload, the server agrees, and the
    message in front of them keeps its failure notice until a reload — which
    reads as the button not working.

    The asset is already gone, which is why `_rerender` takes an id and a
    timestamp: there is no row left to read either off.
    """
    from roundtable.media.transcode import _rerender

    async with async_session() as db:
        await _rerender(db, asset_id, created_at)


@media_bp.route("/api/media/<uuid:asset_id>", methods=["PATCH"])
@require_auth
async def set_visibility(asset_id):
    """Show or hide a photo on your profile.

    This governs the GALLERY only. Hiding a photo you shared into a room does
    not retract it from that room — the picture was already seen, and pretending
    otherwise would be a privacy promise the server cannot keep.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    visibility = payload.get("visibility")
    if visibility not in (MEMBERS, PRIVATE):
        return jsonify({"error": "invalid_visibility"}), 400

    async with async_session() as db:
        asset, err = await _owned_asset(db, asset_id, user_id)
        if err:
            return err
        asset.visibility = visibility
        await db.commit()
        await db.refresh(asset)
        result = asset.to_dict()
    return jsonify(result), 200


@media_bp.route("/api/media/<uuid:asset_id>", methods=["DELETE"])
@require_auth
async def delete_photo(asset_id):
    """Delete a photo everywhere, files included.

    Deliberately stronger than hiding it: the renditions go, so any message that
    shared this image is left with a broken picture. The bodies bake `/media/...`
    paths at render time, so there is no way to delete the file and keep the
    transcript intact. The UI has to say this plainly before asking.
    """
    user_id = current_user_id()
    async with async_session() as db:
        asset, err = await _owned_asset(db, asset_id, user_id)
        if err:
            return err
        # Files first: a row with no files reads as a broken photo the owner can
        # try to delete again, where files with no row are invisible litter.
        unlink_renditions(asset, Config.MEDIA_ROOT)
        await db.delete(asset)
        await db.commit()
    return "", 204


async def _photo_for_viewer(db, asset_id, viewer_id):
    """`(asset, error)` — the photo, if this viewer may lay eyes on it.

    One 404 for "no such photo" and "not for you". A 403 would confirm the photo
    exists, which for something shared into a private channel is the whole thing
    being withheld.
    """
    asset = await db.get(MediaAsset, asset_id)
    if asset is None or not await who_can_see(db, asset_id, [viewer_id]):
        return None, (jsonify({"error": "not_found"}), 404)
    return asset, None


@media_bp.route("/api/media/<uuid:asset_id>/people", methods=["GET"])
@require_auth
async def photo_people(asset_id):
    """Who's in this photo.

    Everyone who can see the picture can see who is in it — there is no version
    of this where the claim is visible to some viewers and not others, since the
    people row is what makes the remove reachable.
    """
    viewer_id = current_user_id()
    async with async_session() as db:
        asset, error = await _photo_for_viewer(db, asset_id, viewer_id)
        if error is not None:
            return error
        rows = (await db.execute(live_people_query(asset_id))).scalars().all()
        users = await load_users_by_ids(db, {r.user_id for r in rows})
        moderator = await has_capability(db, viewer_id, "moderate_content")
        items = [
            person_dict(r, users.get(r.user_id), asset.owner_id, viewer_id, moderator)
            for r in rows
        ]
    return jsonify({"items": items}), 200


@media_bp.route("/api/media/<uuid:asset_id>/people/candidates", methods=["GET"])
@require_auth
async def photo_people_candidates(asset_id):
    """Who this photo could be shown to — the picker's only source of names.

    An empty `q` lists the first few rather than nothing: the point of the picker
    is to answer "who can I add", and making someone guess a name to find out is
    a worse version of the same query.
    """
    viewer_id = current_user_id()
    q = (request.args.get("q") or "").strip()
    async with async_session() as db:
        _asset, error = await _photo_for_viewer(db, asset_id, viewer_id)
        if error is not None:
            return error
        rows = (await db.execute(candidates_query(asset_id, q))).scalars().all()
    return jsonify({"items": [u.to_public_dict() for u in rows]}), 200


@media_bp.route("/api/media/<uuid:asset_id>/people", methods=["POST"])
@require_auth
async def add_photo_person(asset_id):
    """Say someone is in this photo.

    **A tag never widens a photo's audience.** Both parties are checked against
    the same predicate: the caller, or they're making a claim about a picture
    they can't see, and the person named, or the claim reaches somebody the photo
    doesn't. Allowing the tag and hiding it from them would be worse than
    refusing — it would sit there dormant until the day the photo's visibility
    changed.

    The refusal deliberately doesn't distinguish "no such person" from "they
    can't see this photo": told apart, the endpoint answers membership questions
    about private rooms one user id at a time.
    """
    viewer_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    try:
        target_id = uuid.UUID(str(payload.get("user_id")))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"error": "cannot_add"}), 403

    async with async_session() as db:
        asset, error = await _photo_for_viewer(db, asset_id, viewer_id)
        if error is not None:
            return error
        if target_id not in await who_can_see(db, asset_id, [target_id]):
            return jsonify({"error": "cannot_add"}), 403

        existing = (await db.execute(entry_query(asset_id, target_id))).scalar_one_or_none()
        if is_tombstoned(existing):
            # The one refusal worth explaining, because it is permanent and the
            # tagger would otherwise keep trying. Which of the two happened
            # matters: "they took themselves out" and "the owner took them out"
            # call for different things next.
            return jsonify({
                "error": "removed_from_photo",
                "self_removed": str(existing.removed_by) == str(existing.user_id),
            }), 409
        if existing is not None:
            return jsonify({"error": "already_added"}), 409

        entry = PhotoPerson(media_asset_id=asset_id, user_id=target_id, added_by=viewer_id)
        db.add(entry)
        # Tagging yourself notifies nobody — you already know.
        if str(target_id) != str(viewer_id):
            await notify(db, target_id, kind="photo_tag", source_type="photo",
                         source_id=asset_id, actor_id=viewer_id)
        try:
            await db.commit()
        except IntegrityError:
            # uq_photo_person. Two people naming the same face at once — the
            # constraint is the arbiter precisely because the check above can't
            # be.
            await db.rollback()
            return jsonify({"error": "already_added"}), 409
        await db.refresh(entry)
        user = await db.get(User, target_id)
        actor = await db.get(User, viewer_id)
        moderator = await has_capability(db, viewer_id, "moderate_content")
        result = person_dict(entry, user, asset.owner_id, viewer_id, moderator)
        # NOT named `notify`: that is the imported helper, and a local of the
        # same name makes it local for the whole function — the call above would
        # raise UnboundLocalError before reaching this line.
        push = str(target_id) != str(viewer_id)
    if push:
        # After the commit, per schedule_push's contract. Same destination as the
        # in-app notification: their own profile, where the entry can be undone.
        who = actor.display_name if actor is not None else "Someone"
        schedule_push([str(target_id)], f"{who} said you're in a photo", "", "/profile?bucket=tagged")
    return jsonify(result), 201


@media_bp.route("/api/media/<uuid:asset_id>/people/<uuid:person_id>", methods=["DELETE"])
@require_auth
async def remove_photo_person(asset_id, person_id):
    """Take someone out of a photo. Permanently.

    There is no undo, by design: the entry is tombstoned rather than deleted, so
    whoever added it cannot add it back. That asymmetry is the entire consent
    story for a bucket that is otherwise public on a profile.

    **Removing yourself does not require being able to see the photo.** Everyone
    else goes through the usual visibility gate, but a person who has lost access
    to the room — left a group, was removed from it — must still be able to end a
    claim that names them. Gating their own remove on the picture they can no
    longer open would be the one lock with no key.
    """
    viewer_id = current_user_id()
    async with async_session() as db:
        asset = await db.get(MediaAsset, asset_id)
        if asset is None:
            return jsonify({"error": "not_found"}), 404
        entry = (await db.execute(entry_query(asset_id, person_id))).scalar_one_or_none()
        # Already gone stays 204: a delete that has nothing to do succeeded.
        if entry is None or entry.removed_at is not None:
            return "", 204

        removing_self = str(person_id) == str(viewer_id)
        if not removing_self and not await who_can_see(db, asset_id, [viewer_id]):
            return jsonify({"error": "not_found"}), 404
        moderator = await has_capability(db, viewer_id, "moderate_content")
        if not may_remove(entry.user_id, asset.owner_id, viewer_id, moderator):
            return jsonify({"error": "forbidden"}), 403

        entry.removed_at = datetime.now(timezone.utc)
        entry.removed_by = viewer_id
        await db.commit()
    return "", 204


@media_bp.route("/api/media/file/<uuid:asset_id>", methods=["GET"])
@require_auth
async def download(asset_id):
    """The only way an attached file is served.

    Three things this does that the static route cannot, and that are the whole
    reason a file has its own address:

    * `Content-Disposition: attachment` — an uploaded .html or .svg is a
      download, never a page on our origin;
    * a content type WE choose, never the uploader's and never sniffed;
    * the name the member gave it, which is metadata on the row rather than
      anything the filesystem ever saw.

    Behind auth, unlike /media/: pictures are unguessable uuids on a public path,
    but a document shared in a private room should not be a link that works for
    anyone at all who has it.

    It is NOT scoped to that room, and that limit is worth stating: any signed-in
    member holding the id can fetch it. Scoping would need a file's audience to
    be derivable, and an asset can be referenced from any number of messages in
    any number of rooms — so the honest boundary today is "a member of this
    community", which is still stricter than every image on the instance.
    """
    async with async_session() as db:
        asset = await db.get(MediaAsset, asset_id)
    if asset is None or asset.kind != FILE:
        return jsonify({"error": "not_found"}), 404
    relpath = (asset.renditions or {}).get("source")
    if not relpath:
        return jsonify({"error": "not_found"}), 404

    response = await send_from_directory(Config.MEDIA_ROOT, relpath, mimetype=FILE_MIME)
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{safe_filename(asset.filename or "file")}"'
    )
    # Not immutable-cacheable like a rendition: this one is behind auth, and a
    # shared cache holding it would be a copy nobody checked the membership of.
    response.headers["Cache-Control"] = "private, max-age=3600"
    return response


@media_bp.route("/media/<path:relpath>", methods=["GET"])
@require_auth
async def serve(relpath: str):
    """Every processed rendition: inline pictures, avatars, card thumbnails,
    custom emoji, audio clips.

    **Behind auth.** A uuid path is unguessable, but unguessable is not
    private: the address is durable, it appears in a body every member of the
    room can read, and once it leaves this app by any route — a copied link, a
    bookmark, a screenshot of a URL bar, a crash reporter — it would work for
    anybody at all, with no account, until the file is reaped.

    **The boundary is this community, not this room**, and that limit is worth
    stating rather than discovering. Scoping a rendition to the audience of the
    message it appeared in is not derivable: one asset can be referenced from
    any number of messages in any number of rooms, and `/api/media/file/`
    already faced this and made the same call for the same reason. So a
    signed-in member holding the path can still fetch it. What is closed is the
    much wider door — no account at all.

    A suspended session still reaches this: `/media/` is outside `/api/` and
    `exile_allows` admits it deliberately, because the exile screen renders the
    member's own avatar.

    Attached files are stored as `.bin` and are NOT served here: this route sets
    no disposition and guesses a type from the path, which is exactly what an
    attachment must never get. Refused explicitly rather than left to
    convention, so the rule survives someone adding a new caller.
    """
    if relpath.endswith(".bin"):
        return jsonify({"error": "not_found"}), 404
    # send_from_directory guards against path traversal.
    response = await send_from_directory(Config.MEDIA_ROOT, relpath)
    # `private`, not `public`, now that a session is required — the same change
    # `/api/media/file/` already carries. A shared cache holding these would be
    # a copy nobody checked a session against, which is precisely the door this
    # route just closed. Still immutable and still a year: renditions are
    # uuid-named and never mutated, so a member's OWN browser cache stays as
    # useful as it ever was.
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response
