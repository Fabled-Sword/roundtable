"""Shared invite + site-settings helpers (used by routes, register, OIDC)."""
import secrets
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.config import Config
from roundtable.models.invite import Invite
from roundtable.models.site_settings import SiteSettings


async def get_settings(db: AsyncSession) -> SiteSettings:
    """Return the singleton settings row, creating it if somehow absent."""
    settings = await db.get(SiteSettings, 1)
    if settings is None:
        settings = SiteSettings(id=1)
        db.add(settings)
        await db.flush()
    return settings


def new_token() -> str:
    return secrets.token_urlsafe(16)


def invite_status(invite: Invite) -> str:
    if invite.revoked_at is not None:
        return "revoked"
    if invite.expires_at is not None and invite.expires_at <= datetime.now(timezone.utc):
        return "expired"
    if invite.uses >= invite.max_uses:
        return "used"
    return "active"


async def find_valid_invite(db: AsyncSession, token: str) -> Invite | None:
    """Return the invite for this token iff it is currently redeemable."""
    if not token:
        return None
    invite = await db.scalar(select(Invite).where(Invite.token == token))
    if invite is None or invite_status(invite) != "active":
        return None
    return invite


def invite_url(invite: Invite) -> str:
    return f"{Config.PUBLIC_BASE_URL.rstrip('/')}/register?invite={invite.token}"


def serialize_invite(invite: Invite, creator_name: str | None = None) -> dict:
    out = {
        "id": str(invite.id),
        "token": invite.token,
        "url": invite_url(invite),
        "email": invite.email,
        "note": invite.note,
        "max_uses": invite.max_uses,
        "uses": invite.uses,
        "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
        "revoked_at": invite.revoked_at.isoformat() if invite.revoked_at else None,
        "created_at": invite.created_at.isoformat(),
        "status": invite_status(invite),
    }
    if creator_name is not None:
        out["created_by_name"] = creator_name
    return out
