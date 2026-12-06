"""Soundboards: two boards, and a button that tells everyone to play something.

**Firing a clip puts no audio into the call.** Voice is a P2P mesh (decision
1186) with no server in the media path, so there is nothing for the server to
play into. A trigger is a realtime message naming the clip; every client in the
room fetches it over HTTP and plays it locally.

That is not a workaround. It needs no bot participant, no second audio track, no
custom audio device module on Android, and it sidesteps the call's echo
cancellation treating an injected clip as echo and ducking it. The one thing it
gives up is that the clip is absent from any recording of the call — which for a
laugh or a sting is not a loss.
"""
import uuid

from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.capabilities import has_capability
from roundtable.auth.guards import require_auth
from roundtable.auth.ratelimit import RateLimitExceeded, check_and_record
from roundtable.auth.sessions import current_user_id
from roundtable.chat.realtime import publish
from roundtable.voice import signaling as voice_signaling
from roundtable.models import async_session
from roundtable.models.media_asset import MediaAsset
from roundtable.models.soundboard import PERSONAL, SHARED, SoundboardClip
from roundtable.models.user import User

soundboard_bp = Blueprint("soundboard", __name__, url_prefix="/api/soundboard")

LABEL_MAX = 40

# Curating the shared board is the same power as curating custom emoji: both
# decide what the community can express with, and neither is about removing
# something someone said. Reusing the capability rather than minting a new one
# keeps the admin surface honest — a delegated emoji manager is exactly who you
# would hand this to.
CURATE = "manage_emoji"

# A soundboard is a laugh button, and a laugh button is an annoyance button.
# Generous enough for a burst of jokes, tight enough that nobody can hold a
# channel hostage — and per member per room, so one person cannot spoil a
# channel they are not in.
PLAY_LIMIT = 8
PLAY_WINDOW_SECONDS = 30


@soundboard_bp.route("", methods=["GET"])
@require_auth
async def listing():
    """Both boards: this member's own clips, and the community's.

    One request rather than two, because the panel shows them as tabs and a tab
    switch should not wait on the network.
    """
    user_id = current_user_id()
    async with async_session() as db:
        rows = (
            await db.execute(
                select(SoundboardClip, MediaAsset)
                .join(MediaAsset, MediaAsset.id == SoundboardClip.media_asset_id)
                .where(
                    (SoundboardClip.board == SHARED)
                    | ((SoundboardClip.board == PERSONAL) & (SoundboardClip.owner_id == user_id)),
                )
                .order_by(SoundboardClip.board, SoundboardClip.ordinal, SoundboardClip.created_at)
            )
        ).all()
        can_curate = await has_capability(db, user_id, CURATE)
        clips = [_serialize(clip, asset) for clip, asset in rows]
    return jsonify({
        "personal": [c for c in clips if c["board"] == PERSONAL],
        "shared": [c for c in clips if c["board"] == SHARED],
        # Drives whether the shared tab offers an add control at all, rather
        # than offering one that 403s.
        "can_curate": can_curate,
    }), 200


@soundboard_bp.route("", methods=["POST"])
@require_auth
async def create():
    """Put a clip on a board.

    The asset must be the caller's own audio. Without the owner check, a member
    could put someone else's private clip on the shared board by id — the same
    escalation the photo collector guards against.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    label = (payload.get("label") or "").strip()
    if not label or len(label) > LABEL_MAX:
        return jsonify({"error": "invalid_label"}), 400
    board = (payload.get("board") or PERSONAL).strip()
    if board not in (PERSONAL, SHARED):
        return jsonify({"error": "invalid_board"}), 400
    try:
        asset_id = uuid.UUID(str(payload.get("media_asset_id")))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"error": "invalid_asset"}), 400

    async with async_session() as db:
        if board == SHARED and not await has_capability(db, user_id, CURATE):
            return jsonify({"error": "forbidden"}), 403
        asset = await db.get(MediaAsset, asset_id)
        if asset is None or asset.kind != "audio" or str(asset.owner_id) != str(user_id):
            return jsonify({"error": "invalid_asset"}), 400

        clip = SoundboardClip(
            owner_id=user_id,
            media_asset_id=asset_id,
            label=label,
            board=board,
            ordinal=await _next_ordinal(db, user_id, board),
        )
        db.add(clip)
        await db.commit()
        await db.refresh(clip)
        result = _serialize(clip, asset)
    return jsonify(result), 201


@soundboard_bp.route("/<uuid:clip_id>", methods=["DELETE"])
@require_auth
async def remove(clip_id):
    """Take a clip off a board. Your own, or anyone's on the shared board if you
    curate it. The audio itself survives — it is a `MediaAsset` the member may
    still have on another board."""
    user_id = current_user_id()
    async with async_session() as db:
        clip = await db.get(SoundboardClip, clip_id)
        if clip is None:
            return jsonify({"error": "not_found"}), 404
        own = str(clip.owner_id) == str(user_id)
        if not own and clip.board == PERSONAL:
            # Same answer as play(): a stranger's personal clip should not be
            # distinguishable from one that isn't there.
            return jsonify({"error": "not_found"}), 404
        if not own and not await has_capability(db, user_id, CURATE):
            # The shared board is visible to everyone, so existence isn't a
            # secret here — this refusal is honestly about permission.
            return jsonify({"error": "forbidden"}), 403
        await db.delete(clip)
        await db.commit()
    return "", 204


@soundboard_bp.route("/<uuid:clip_id>/play", methods=["POST"])
@require_auth
async def play(clip_id):
    """Tell everyone in the call to play this clip.

    The reply carries nothing useful — the point is the realtime frame, which
    reaches the caller too, so the person who fired it hears it by the same path
    as everyone else rather than a second local one that could double up.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    try:
        room_id = uuid.UUID(str(payload.get("room_id")))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"error": "invalid_room"}), 400

    async with async_session() as db:
        clip = await db.get(SoundboardClip, clip_id)
        if clip is None:
            return jsonify({"error": "not_found"}), 404
        # A personal clip is its owner's to fire; a shared one is anyone's.
        if clip.board == PERSONAL and str(clip.owner_id) != str(user_id):
            return jsonify({"error": "not_found"}), 404

        # **The call, not the channel.** Publishing to every room member would
        # play a clip for someone reading the channel quietly on their phone —
        # a soundboard belongs to the huddle, and only people who chose to be in
        # it should hear it. The registry is the same one the roster comes from.
        listeners = sorted(voice_signaling.participants(str(room_id)))
        if str(user_id) not in listeners:
            # Same answer as a missing room: firing into a call you are not in
            # should not confirm the call, or the channel, exists.
            return jsonify({"error": "not_found"}), 404

        try:
            await check_and_record(
                db, f"soundboard:{user_id}:{room_id}", PLAY_LIMIT, PLAY_WINDOW_SECONDS
            )
        except RateLimitExceeded as limit:
            await db.rollback()
            return jsonify({
                "error": "too_many_plays",
                "retry_after": limit.retry_after_seconds,
            }), 429

        asset = await db.get(MediaAsset, clip.media_asset_id)
        actor = await db.get(User, user_id)
        await publish(db, listeners, {
            "type": "soundboard",
            "room_id": str(room_id),
            "clip_id": str(clip.id),
            "label": clip.label,
            # The audio, so a client can play it without a second round trip.
            # `/media/...` is public, so nothing is leaked by carrying it.
            "url": _asset_url(asset),
            "by": actor.display_name if actor is not None else None,
        })
        await db.commit()
    return "", 202


async def _next_ordinal(db, user_id, board: str) -> int:
    """Append to the end of the board it is joining. Order is drag-editable
    later; what matters here is that a new clip does not land in the middle of
    someone's muscle memory."""
    scope = SoundboardClip.board == board
    if board == PERSONAL:
        scope = scope & (SoundboardClip.owner_id == user_id)
    highest = await db.scalar(
        select(SoundboardClip.ordinal).where(scope).order_by(SoundboardClip.ordinal.desc()).limit(1)
    )
    return (highest or 0) + 1


def _asset_url(asset: MediaAsset | None) -> str | None:
    """A clip's single stored file. Audio keeps one entry under `source` — see
    the note on `MediaAsset.renditions`."""
    if asset is None:
        return None
    path = asset.renditions.get("source")
    return f"/media/{path}" if path else None


def _serialize(clip: SoundboardClip, asset: MediaAsset | None) -> dict:
    return clip.to_dict(
        url=_asset_url(asset),
        duration_ms=asset.duration_ms if asset is not None else None,
    )
