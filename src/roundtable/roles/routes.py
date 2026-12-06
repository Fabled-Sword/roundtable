"""Roles / titles management + the public badge registry.

Role CRUD + assignment is super-admin only (is_admin) — never a delegatable
capability, so a granted role can't escalate itself. The badge registry (GET
/badges) is readable by any member so the client can render title badges.
"""
from quart import Blueprint, jsonify, request
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.admin.routes import _require_admin
from roundtable.auth.capabilities import CAPABILITIES
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.chat.audience import reconcile_member, release_role
from roundtable.notifications.emit import notify
from roundtable.models import async_session
from roundtable.models.role import Role, RoleCapability, UserRole
from roundtable.models.user import User

roles_bp = Blueprint("roles", __name__, url_prefix="/api/roles")

NAME_MAX = 40


async def _caps_by_role(db, role_ids) -> dict:
    if not role_ids:
        return {}
    rows = (
        await db.execute(
            select(RoleCapability.role_id, RoleCapability.capability).where(
                RoleCapability.role_id.in_(role_ids)
            )
        )
    ).all()
    out: dict = {}
    for rid, cap in rows:
        out.setdefault(rid, []).append(cap)
    return out


async def _serialize_roles(db, roles) -> list:
    ids = [r.id for r in roles]
    caps = await _caps_by_role(db, ids)
    counts = dict(
        (
            await db.execute(
                select(UserRole.role_id, func.count())
                .where(UserRole.role_id.in_(ids))
                .group_by(UserRole.role_id)
            )
        ).all()
    ) if ids else {}
    members = {}
    if ids:
        rows = (
            await db.execute(
                select(UserRole.role_id, User)
                .join(User, User.id == UserRole.user_id)
                .where(UserRole.role_id.in_(ids))
                .order_by(User.display_name)
            )
        ).all()
        for rid, user in rows:
            members.setdefault(rid, []).append(user.to_public_dict())
    return [
        {
            **r.to_dict(),
            "capabilities": sorted(caps.get(r.id, [])),
            "member_count": counts.get(r.id, 0),
            "members": members.get(r.id, []),
        }
        for r in roles
    ]


@roles_bp.route("", methods=["GET"])
async def list_roles():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        roles = (
            await db.execute(select(Role).order_by(Role.position.desc(), Role.name))
        ).scalars().all()
        items = await _serialize_roles(db, roles)
    return jsonify({"items": items, "capabilities": list(CAPABILITIES)}), 200


@roles_bp.route("", methods=["POST"])
async def create_role():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        if not name or len(name) > NAME_MAX:
            return jsonify({"error": "invalid_name"}), 400
        color = (payload.get("color") or "").strip() or "#4A5D7E"
        role = Role(name=name, color=color)
        db.add(role)
        await db.commit()
        await db.refresh(role)
        items = await _serialize_roles(db, [role])
    return jsonify(items[0]), 201


@roles_bp.route("/<uuid:rid>", methods=["PATCH"])
async def update_role(rid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        role = await db.get(Role, rid)
        if role is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        if "name" in payload:
            name = (payload.get("name") or "").strip()
            if not name or len(name) > NAME_MAX:
                return jsonify({"error": "invalid_name"}), 400
            role.name = name
        if "color" in payload:
            role.color = (payload.get("color") or "").strip() or "#4A5D7E"
        if "position" in payload:
            try:
                role.position = int(payload["position"])
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_position"}), 400
        if "mentionable" in payload:
            # The switch that keeps `@role` from becoming the `@everyone` this
            # instance deliberately doesn't have: a role every member holds
            # would otherwise be exactly that.
            role.mentionable = bool(payload["mentionable"])
        if "capabilities" in payload:
            requested = payload.get("capabilities") or []
            valid = [c for c in requested if c in CAPABILITIES]
            await db.execute(delete(RoleCapability).where(RoleCapability.role_id == rid))
            for cap in set(valid):
                db.add(RoleCapability(role_id=rid, capability=cap))
        await db.commit()
        await db.refresh(role)
        items = await _serialize_roles(db, [role])
    return jsonify(items[0]), 200


@roles_bp.route("/<uuid:rid>", methods=["DELETE"])
async def delete_role(rid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        role = await db.get(Role, rid)
        if role is None:
            return jsonify({"error": "not_found"}), 404
        # Before the delete, not after: a room scoped to only this role would
        # lose its last qualifying row and — since "no roles" means everyone —
        # silently open to the whole community. release_role turns such a room
        # hand-managed instead, so deleting a title can never widen who can read
        # something.
        await release_role(db, rid)
        # role_capabilities + user_roles cascade via FK.
        await db.delete(role)
        await db.commit()
    return jsonify({"status": "deleted"}), 200


@roles_bp.route("/<uuid:rid>/members", methods=["POST"])
async def add_member(rid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        role = await db.get(Role, rid)
        if role is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        try:
            import uuid

            uid = uuid.UUID(str(payload.get("user_id")))
        except (ValueError, AttributeError, TypeError):
            return jsonify({"error": "invalid_user_id"}), 400
        if await db.get(User, uid) is None:
            return jsonify({"error": "user_not_found"}), 404
        await db.execute(
            pg_insert(UserRole).values(user_id=uid, role_id=rid).on_conflict_do_nothing()
        )
        # A title now decides what somebody can read. Granting one enrols them in
        # every audience room it qualifies them for, in the same request — a role
        # whose rooms arrive later is a role that is wrong in the meantime.
        joined, _ = await reconcile_member(db, uid)
        # ONE notification, naming the title. What it opened is nested inside it
        # at render time rather than sent as a notification per room: four
        # channels arriving as four alerts is four interruptions and none of the
        # explanation. Sent even when it opened nothing —
        # a title is a badge people wear, and gaining one is news on its own.
        await notify(
            db, uid, kind="role_granted", source_type="role", source_id=rid, actor_id=admin.id
        )
        await db.commit()
        items = await _serialize_roles(db, [role])
    return jsonify(items[0]), 200


@roles_bp.route("/<uuid:rid>/members/<uuid:uid>", methods=["DELETE"])
async def remove_member(rid, uid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        role = await db.get(Role, rid)
        if role is None:
            return jsonify({"error": "not_found"}), 404
        await db.execute(
            delete(UserRole).where(UserRole.role_id == rid, UserRole.user_id == uid)
        )
        # And losing it takes those rooms away again. Asked as "what do they
        # qualify for now" rather than "which rooms did this role grant", so
        # somebody holding two of a room's three roles and losing one keeps it —
        # which is not a special case here, just the question being right.
        await reconcile_member(db, uid)
        # Told, and told WHY. A channel disappearing from the rail with no word
        # is the "weird questions" outcome this whole milestone is avoiding.
        await notify(
            db, uid, kind="role_revoked", source_type="role", source_id=rid, actor_id=admin.id
        )
        await db.commit()
        items = await _serialize_roles(db, [role])
    return jsonify(items[0]), 200


@roles_bp.route("/badges", methods=["GET"])
@require_auth
async def badges():
    """Display registry for title badges: every role + who holds it. Small in a
    closed community; loaded once client-side (like the emoji/presence stores)."""
    async with async_session() as db:
        roles = (await db.execute(select(Role))).scalars().all()
        assignments: dict = {}
        for uid, rid in (await db.execute(select(UserRole.user_id, UserRole.role_id))).all():
            assignments.setdefault(str(uid), []).append(str(rid))
    return jsonify(
        {"roles": [r.to_badge() for r in roles], "assignments": assignments}
    ), 200
