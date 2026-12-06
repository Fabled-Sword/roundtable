"""Admin → Settings → Patreon tiers: the connected campaign, each tier's space and
role, and the last sync.

Connecting goes through the Patreon sign-in provider's own OAuth flow
(`/api/auth/oidc/<slug>/start?campaign=1`), so the callback URL already
registered with Patreon serves both.
"""
from __future__ import annotations

import uuid

from quart import Blueprint, jsonify, request
from sqlalchemy import delete, select

from roundtable.admin.routes import _require_admin
from roundtable.models import async_session
from roundtable.models.auth_provider import AuthProvider
from roundtable.models.group import Group
from roundtable.models.patreon import PatreonCampaign, PatreonTier
from roundtable.models.role import Role
from roundtable.patreon import sync

patreon_bp = Blueprint("admin_patreon", __name__, url_prefix="/api/admin/patreon")


def _campaign(row: PatreonCampaign | None) -> dict | None:
    if row is None:
        return None
    return {
        "name": row.name,
        "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
        "last_error": row.last_error,
        "patron_count": row.patron_count,
        "linked_count": row.linked_count,
    }


def _tier(t: PatreonTier) -> dict:
    return {
        "tier_id": t.tier_id,
        "title": t.title,
        "amount_cents": t.amount_cents,
        "group_id": str(t.group_id) if t.group_id else None,
        "role_id": str(t.role_id) if t.role_id else None,
    }


async def _state(db) -> dict:
    provider = await db.scalar(
        select(AuthProvider).where(AuthProvider.kind == "patreon").order_by(AuthProvider.sort_index)
    )
    row = await db.scalar(select(PatreonCampaign))
    tiers = (await db.execute(select(PatreonTier).order_by(PatreonTier.amount_cents))).scalars().all()
    spaces = (await db.execute(select(Group.id, Group.name).order_by(Group.name))).all()
    roles = (await db.execute(select(Role.id, Role.name).order_by(Role.name))).all()
    return {
        # The sign-in provider the connection goes through; null until an
        # admin adds Patreon under External login providers.
        "provider_slug": provider.slug if provider else None,
        "campaign": _campaign(row),
        "tiers": [_tier(t) for t in tiers] if row else [],
        "spaces": [{"id": str(i), "name": n} for i, n in spaces],
        "roles": [{"id": str(i), "name": n} for i, n in roles],
    }


@patreon_bp.route("", methods=["GET"])
async def status():
    async with async_session() as db:
        _, err = await _require_admin(db)
        if err:
            return err
        return jsonify(await _state(db)), 200


def _target(payload: dict, key: str) -> tuple[bool, uuid.UUID | None]:
    """(present, value) for an optional id field; an empty value unmaps."""
    if key not in payload:
        return False, None
    raw = payload.get(key)
    if not raw:
        return True, None
    return True, uuid.UUID(str(raw))


@patreon_bp.route("/tiers/<tier_id>", methods=["PATCH"])
async def map_tier(tier_id):
    """Set which space and role a tier grants. Applied at the next sync."""
    payload = await request.get_json(silent=True) or {}
    try:
        has_group, group_id = _target(payload, "group_id")
        has_role, role_id = _target(payload, "role_id")
    except ValueError:
        return jsonify({"error": "invalid_id"}), 400
    async with async_session() as db:
        _, err = await _require_admin(db)
        if err:
            return err
        tier = await db.get(PatreonTier, tier_id)
        if tier is None:
            return jsonify({"error": "not_found"}), 404
        if has_group:
            if group_id is not None and await db.get(Group, group_id) is None:
                return jsonify({"error": "space_not_found"}), 404
            tier.group_id = group_id
        if has_role:
            if role_id is not None and await db.get(Role, role_id) is None:
                return jsonify({"error": "role_not_found"}), 404
            tier.role_id = role_id
        await db.commit()
        return jsonify(_tier(tier)), 200


@patreon_bp.route("/sync", methods=["POST"])
async def sync_now():
    """Run a sync now and answer with how it went."""
    async with async_session() as db:
        _, err = await _require_admin(db)
        if err:
            return err
    await sync.run_once()
    async with async_session() as db:
        return jsonify(await _state(db)), 200


@patreon_bp.route("", methods=["DELETE"])
async def disconnect():
    """Stop syncing. Everyone keeps the spaces and roles they have; the tier map
    is kept too, so connecting the same campaign again picks up where it was."""
    async with async_session() as db:
        _, err = await _require_admin(db)
        if err:
            return err
        await db.execute(delete(PatreonCampaign))
        await db.commit()
        return jsonify(await _state(db)), 200
