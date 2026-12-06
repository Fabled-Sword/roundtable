from quart import Blueprint, jsonify
from sqlalchemy import func, select

from roundtable.config import Config
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.auth_provider import AuthProvider
from roundtable.models.user import User

health_bp = Blueprint("health", __name__)


@health_bp.route("/health")
async def health():
    return jsonify({"status": "ok"})


@health_bp.route("/api/config", methods=["GET"])
async def config():
    # Public bootstrap config for the frontend: feature toggles only, no secrets.
    # providers (SSO login buttons), registration_mode + members_can_invite
    # (Register view + Invite affordance) all derive from DB settings now.
    async with async_session() as db:
        settings = await get_settings(db)
        await db.commit()  # persist the singleton if get_settings had to create it
        payload = settings.to_public_dict()
        # Enabled external-login providers, in button order — {slug,label} only.
        providers = (
            await db.execute(
                select(AuthProvider)
                .where(AuthProvider.enabled.is_(True))
                .order_by(AuthProvider.sort_index, AuthProvider.display_name)
            )
        ).scalars().all()
        payload["providers"] = [p.to_public_dict() for p in providers]
        # bootstrap = no accounts yet → the first signup is always allowed (it
        # becomes admin), so the Register view must show the form regardless of
        # registration_mode. Matches the backend's first-user bootstrap rule.
        payload["bootstrap"] = (await db.scalar(select(func.count(User.id)))) == 0
        # A stable "yes, this is a Roundtable instance" marker. The app asks for
        # this endpoint before it will accept a server address, so that typing
        # the wrong domain fails at the address box instead of at the password
        # box — a 200 from some unrelated host is not an answer. Only ever
        # compared for equality; nothing branches on a version.
        #
        # It does NOT authenticate the server: a hostile host can serve this
        # string as easily as we can. TLS is what says you reached the host you
        # named; this only says the host you named is running this software.
        payload["service"] = "roundtable"

        # Which build is answering, and on which channel. Public on purpose.
        #
        # The instinct is to gate this to admins as information disclosure, and
        # it does not survive contact: the JS bundle and its asset hashes
        # fingerprint the build to anyone who looks, so hiding the number buys
        # nothing — while costing a member the one sentence that makes a bug
        # report actionable, "I'm on 2026.08.20". So the version shows in the footer,
        # as very dim text.
        #
        # ABSENT rather than blank when the build cannot say, for both keys. An
        # image built before the derivation existed, or by hand, says "I don't
        # know" by not having the key — and the client renders that as "unknown"
        # rather than inventing a version it was never told.
        if Config.APP_VERSION:
            payload["version"] = Config.APP_VERSION
        if Config.APP_CHANNEL:
            payload["channel"] = Config.APP_CHANNEL
    return jsonify(payload)
