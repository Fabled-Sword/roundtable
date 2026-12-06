"""Managing your own block list.

Three routes and no moderation surface, on purpose. A block is a private
preference about your own reading, so nobody but its owner can read or change
it — not an admin, not the blocked member, who is never told (models/block.py).
"""
import uuid

from quart import Blueprint, jsonify

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.blocks.service import clear_block, set_block
from roundtable.models import async_session
from roundtable.models.block import Block
from roundtable.models.user import User
from sqlalchemy import select

blocks_bp = Blueprint("blocks", __name__, url_prefix="/api/blocks")


@blocks_bp.route("", methods=["GET"])
@require_auth
async def list_blocks():
    """Who you've blocked, newest first — the list behind the Settings screen."""
    user_id = current_user_id()
    async with async_session() as db:
        rows = (
            await db.execute(
                select(User, Block.created_at)
                .join(Block, Block.blocked_id == User.id)
                .where(Block.blocker_id == user_id)
                .order_by(Block.created_at.desc())
            )
        ).all()
    return jsonify({
        "items": [
            {**user.to_public_dict(), "blocked_at": created_at.isoformat()}
            for user, created_at in rows
        ]
    }), 200


@blocks_bp.route("/<uuid:target_id>", methods=["PUT"])
@require_auth
async def block_member(target_id: uuid.UUID):
    user_id = current_user_id()
    if target_id == user_id:
        # Would hide your own messages from you. The database refuses this too.
        return jsonify({"error": "cannot_block_self"}), 400
    async with async_session() as db:
        if await db.get(User, target_id) is None:
            return jsonify({"error": "not_found"}), 404
        await set_block(db, user_id, target_id)
        await db.commit()
    return jsonify({"status": "blocked"}), 200


@blocks_bp.route("/<uuid:target_id>", methods=["DELETE"])
@require_auth
async def unblock_member(target_id: uuid.UUID):
    user_id = current_user_id()
    async with async_session() as db:
        await clear_block(db, user_id, target_id)
        await db.commit()
    return jsonify({"status": "unblocked"}), 200
