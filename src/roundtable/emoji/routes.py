"""Custom emoji registry + admin management.

GET is open to any signed-in member (the picker/render need the registry);
create/delete are gated by ``_can_manage_emoji`` — today an is_admin check, the
single seam the Roles & Permissions milestone will repoint at a 'manage_emoji'
capability.
"""
import asyncio
import re

from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.capabilities import require_capability
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.config import Config
from roundtable.media.emoji import process_emoji
from roundtable.media.images import InvalidImageError, unlink_relpath
from roundtable.models import async_session
from roundtable.models.custom_emoji import CustomEmoji

emoji_bp = Blueprint("emoji", __name__, url_prefix="/api/emoji")

SHORTCODE_RE = re.compile(r"^[a-z0-9_]{2,30}$")
MAX_EMOJI_BYTES = 2 * 1024 * 1024


async def _can_manage_emoji(db):
    """Gate for adding/removing custom emoji — now the 'manage_emoji' capability
    (is_admin holds it implicitly)."""
    return await require_capability(db, "manage_emoji")


@emoji_bp.route("", methods=["GET"])
@require_auth
async def list_emoji():
    async with async_session() as db:
        rows = (
            await db.execute(select(CustomEmoji).order_by(CustomEmoji.shortcode))
        ).scalars().all()
    return jsonify({"items": [e.to_dict() for e in rows]}), 200


@emoji_bp.route("", methods=["POST"])
async def create_emoji():
    async with async_session() as db:
        admin, err = await _can_manage_emoji(db)
        if err:
            return err
        form = await request.form
        files = await request.files
        shortcode = (form.get("shortcode") or "").strip().lower()
        name = (form.get("name") or "").strip() or None
        if not SHORTCODE_RE.match(shortcode):
            return jsonify({"error": "invalid_shortcode"}), 400
        file = files.get("file")
        if file is None or not file.filename:
            return jsonify({"error": "no_file"}), 400
        data = file.read()
        if not data:
            return jsonify({"error": "empty_file"}), 400
        if len(data) > MAX_EMOJI_BYTES:
            return jsonify({"error": "file_too_large"}), 413
        if await db.scalar(select(CustomEmoji.id).where(CustomEmoji.shortcode == shortcode)) is not None:
            return jsonify({"error": "shortcode_taken"}), 409
        try:
            result = await asyncio.get_event_loop().run_in_executor(
                None, process_emoji, data, Config.MEDIA_ROOT
            )
        except InvalidImageError:
            return jsonify({"error": "invalid_image"}), 400
        emoji = CustomEmoji(
            shortcode=shortcode,
            name=name,
            image_path=result["image_path"],
            animated=result["animated"],
            created_by=admin.id,
        )
        db.add(emoji)
        await db.commit()
        await db.refresh(emoji)
        return jsonify(emoji.to_dict()), 201


@emoji_bp.route("/<uuid:eid>", methods=["DELETE"])
async def delete_emoji(eid):
    async with async_session() as db:
        admin, err = await _can_manage_emoji(db)
        if err:
            return err
        emoji = await db.get(CustomEmoji, eid)
        if emoji is None:
            return jsonify({"error": "not_found"}), 404
        image_path = emoji.image_path
        await db.delete(emoji)
        await db.commit()
    # The row is the only thing that referenced the file, so once it is gone the
    # file is unreachable — and unfindable by any later sweep, since nothing
    # records that it ever existed. Delete it here or never.
    unlink_relpath(image_path, Config.MEDIA_ROOT)
    return jsonify({"status": "deleted"}), 200
