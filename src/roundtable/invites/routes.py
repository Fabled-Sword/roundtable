"""Invite management — forward-facing so members (not just admins) can invite
friends when site settings allow it."""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.email.client import send_invite_email
from roundtable.invites.service import (
    get_settings,
    invite_status,
    invite_url,
    new_token,
    serialize_invite,
)

logger = logging.getLogger(__name__)
from roundtable.models import async_session
from roundtable.models.invite import Invite
from roundtable.models.user import User

invites_bp = Blueprint("invites", __name__, url_prefix="/api/invites")

MAX_USES_CAP = 100
EMAIL_MAX = 320
NOTE_MAX = 200


@invites_bp.route("", methods=["POST"])
@require_auth
async def create_invite():
    uid = current_user_id()
    payload = await request.get_json(silent=True) or {}

    async with async_session() as db:
        user = await db.get(User, uid)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        settings = await get_settings(db)
        # Admins always; members only when the operator has enabled member invites.
        if not user.is_admin and not settings.members_can_invite:
            return jsonify({"error": "inviting_disabled"}), 403

        email = (payload.get("email") or "").strip().lower() or None
        if email and len(email) > EMAIL_MAX:
            return jsonify({"error": "invalid_email"}), 400
        note = (payload.get("note") or "").strip() or None
        if note and len(note) > NOTE_MAX:
            return jsonify({"error": "note_too_long"}), 400
        try:
            max_uses = int(payload.get("max_uses") or 1)
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_max_uses"}), 400
        max_uses = max(1, min(max_uses, MAX_USES_CAP))

        expires_at = None
        days = payload.get("expires_in_days")
        if days is not None:
            try:
                days_int = int(days)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_expiry"}), 400
            if days_int > 0:
                expires_at = datetime.now(timezone.utc) + timedelta(days=days_int)

        invite = Invite(
            token=new_token(),
            created_by=uid,
            email=email,
            note=note,
            max_uses=max_uses,
            expires_at=expires_at,
        )
        db.add(invite)
        await db.commit()
        await db.refresh(invite)

        # If the invite is addressed to someone, email them the link. Best-effort:
        # a delivery failure must not fail invite creation (the URL is still
        # returned for manual sharing).
        if email:
            try:
                await send_invite_email(email, user.display_name, invite_url(invite), invite.note)
            except Exception:
                logger.warning("Invite email to %s failed; link still available", email, exc_info=True)

        return jsonify(serialize_invite(invite)), 201


@invites_bp.route("", methods=["GET"])
@require_auth
async def list_invites():
    uid = current_user_id()
    async with async_session() as db:
        user = await db.get(User, uid)
        if user is None:
            return jsonify({"error": "not_found"}), 404

        stmt = select(Invite).order_by(Invite.created_at.desc())
        # Admins see every invite (with who made it); members see only their own.
        if not user.is_admin:
            stmt = stmt.where(Invite.created_by == uid)
        invites = (await db.execute(stmt)).scalars().all()

        names: dict[uuid.UUID, str] = {}
        if user.is_admin and invites:
            creator_ids = {i.created_by for i in invites}
            rows = (
                await db.execute(select(User.id, User.display_name).where(User.id.in_(creator_ids)))
            ).all()
            names = {r[0]: r[1] for r in rows}

        items = [
            serialize_invite(i, creator_name=names.get(i.created_by) if user.is_admin else None)
            for i in invites
        ]
    return jsonify({"items": items}), 200


@invites_bp.route("/<uuid:invite_id>", methods=["DELETE"])
@require_auth
async def revoke_invite(invite_id):
    uid = current_user_id()
    async with async_session() as db:
        user = await db.get(User, uid)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        invite = await db.get(Invite, invite_id)
        if invite is None:
            return jsonify({"error": "not_found"}), 404
        # Revoke your own invites; admins can revoke anyone's.
        if invite.created_by != uid and not user.is_admin:
            return jsonify({"error": "forbidden"}), 403
        if invite.revoked_at is None:
            invite.revoked_at = datetime.now(timezone.utc)
            await db.commit()
            await db.refresh(invite)
        return jsonify(serialize_invite(invite)), 200


@invites_bp.route("/validate", methods=["GET"])
async def validate_invite():
    # Unauthenticated: the Register view calls this to check a token from the URL
    # and prefill a bound email. Returns only what registration needs — no creator.
    token = (request.args.get("token") or "").strip()
    if not token:
        return jsonify({"valid": False}), 200
    async with async_session() as db:
        invite = await db.scalar(select(Invite).where(Invite.token == token))
        if invite is None or invite_status(invite) != "active":
            return jsonify({"valid": False}), 200
        return jsonify({"valid": True, "email": invite.email, "note": invite.note}), 200
