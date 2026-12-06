"""Capability checks for the roles/permissions framework.

A capability is a delegatable power. `is_admin` is the super-role that implicitly
holds every capability, so existing admins are unaffected; non-admins gain a
capability by holding a role that grants it. The sensitive powers (manage users,
site settings, role management itself) are intentionally NOT capabilities — they
stay gated on `is_admin` so a granted role can never escalate privilege.
"""
from quart import jsonify
from sqlalchemy import select

from roundtable.auth.sessions import current_user_id
from roundtable.models.role import RoleCapability, UserRole
from roundtable.models.user import User

# The delegatable capability set. Validated server-side; mirrored in the admin UI.
CAPABILITIES = (
    "moderate_content",  # hard-delete content; pin/lock threads; pin chat messages
    "moderate_users",    # suspend / unsuspend members; review appeals
    "manage_rooms",      # standing chat room CRUD
    "manage_emoji",      # custom emoji
    "manage_rules",      # community rules CRUD + ordering
    # Deliberately NOT folded into moderate_content: approving a SPACE is a
    # different judgment from removing a POST — it's about whether the community
    # needs another room, not whether something crossed a line — and separable
    # granting is the whole reason capabilities exist.
    "approve_groups",    # review member-proposed groups
)


async def capabilities_for(db, user: User | None) -> list[str]:
    """The effective capabilities of a user (admins hold all)."""
    if user is None:
        return []
    if user.is_admin:
        return list(CAPABILITIES)
    rows = (
        await db.execute(
            select(RoleCapability.capability)
            .join(UserRole, UserRole.role_id == RoleCapability.role_id)
            .where(UserRole.user_id == user.id)
            .distinct()
        )
    ).scalars().all()
    return [c for c in rows if c in CAPABILITIES]


async def has_capability(db, user_id, cap: str) -> bool:
    if user_id is None:
        return False
    user = await db.get(User, user_id)
    if user is None:
        return False
    if user.is_admin:
        return True
    row = await db.scalar(
        select(RoleCapability.capability)
        .join(UserRole, UserRole.role_id == RoleCapability.role_id)
        .where(UserRole.user_id == user_id, RoleCapability.capability == cap)
        .limit(1)
    )
    return row is not None


async def moderator_ids(db) -> set:
    """Everyone who can moderate content: all admins ∪ holders of a role that
    grants `moderate_content`. Used to fan out report notifications."""
    admins = (await db.execute(select(User.id).where(User.is_admin.is_(True)))).scalars().all()
    holders = (
        await db.execute(
            select(UserRole.user_id)
            .join(RoleCapability, RoleCapability.role_id == UserRole.role_id)
            .where(RoleCapability.capability == "moderate_content")
        )
    ).scalars().all()
    return set(admins) | set(holders)


async def require_capability(db, cap: str):
    """Route guard mirroring admin._require_admin: returns (user, None) when the
    caller holds `cap`, else (None, (response, status))."""
    uid = current_user_id()
    if uid is None:
        return None, (jsonify({"error": "not_authenticated"}), 401)
    user = await db.get(User, uid)
    if user is None or not (user.is_admin or await has_capability(db, uid, cap)):
        return None, (jsonify({"error": "forbidden"}), 403)
    return user, None
