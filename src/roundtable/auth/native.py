import logging
import re
import uuid

from quart import Blueprint, jsonify, request
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from roundtable.auth.handles import (
    allocate_handle,
    derive_handle,
    is_handle_taken,
    normalize_handle,
)
from roundtable.auth.passwords import hash_password, verify_password
from roundtable.auth.ratelimit import RateLimitExceeded, check, check_and_record, identity, record
from roundtable.auth.sessions import (
    current_session_id,
    current_user_id,
    describe_device,
    end_sessions,
    login_user,
    logout_user,
)
from roundtable.auth.suspension import is_suspended
from roundtable.content.citation import self_body
from roundtable.auth.tokens import TokenError, make_token, verify_token
from roundtable.clientip import client_ip
from roundtable.config import Config
from roundtable.chat.audience import reconcile_member
from roundtable.email.client import send_password_reset_email, send_verify_email
from roundtable.invites.service import find_valid_invite, get_settings
from roundtable.models import async_session
from roundtable.models.invite import Invite
from roundtable.models.user import User
from roundtable.models.user_session import UserSession

logger = logging.getLogger(__name__)
native_bp = Blueprint("auth_native", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# A verification link outlives a session but not a weekend.
VERIFY_TTL_SECONDS = 24 * 3600
# Budgets for the endpoints anybody can call to make this server send mail.
# Per-address stops one inbox being hammered; per-IP stops one source spraying
# mail across the whole membership.
MAIL_IP_LIMIT = 10
MAIL_EMAIL_LIMIT = 3
MAIL_WINDOW_SECONDS = 3600


async def _meter_mail(session_db, email: str, bucket: str):
    """Spend from both budgets for an unauthenticated endpoint that sends mail.

    Returns a 429 response to hand straight back when either is exhausted, or
    None to carry on. Shared by password reset and verification resend because
    they are the same endpoint wearing different hats — an address typed by
    somebody who may not own it, answered identically either way, costing an
    outbound email each time. Two of these drifting apart would mean one of them
    is the cheap way to mail-bomb a member.
    """
    try:
        ip = await client_ip(session_db)
        await check_and_record(
            session_db,
            identity(f"{bucket}:ip", ip),
            limit=MAIL_IP_LIMIT,
            window_seconds=MAIL_WINDOW_SECONDS,
        )
        await check_and_record(
            session_db,
            identity(f"{bucket}:email", email),
            limit=MAIL_EMAIL_LIMIT,
            window_seconds=MAIL_WINDOW_SECONDS,
        )
        await session_db.commit()
    except RateLimitExceeded as exc:
        await session_db.rollback()
        return jsonify({"error": "rate_limited", "retry_after": exc.retry_after_seconds}), 429
    return None


async def _send_verification(user) -> None:
    """Mint a fresh verification link and mail it.

    Never raises. Registration must not fail because outbound mail did, and a
    resend must not tell a caller that this address is one the server was
    willing to write to — which a 502 here would.
    """
    token = make_token("verify_email", user.id, ttl_seconds=VERIFY_TTL_SECONDS)
    verify_url = f"{Config.PUBLIC_BASE_URL}/verify-email?token={token}"
    try:
        await send_verify_email(user.email, user.display_name, verify_url)
    except Exception:
        logger.exception("Failed to send verification email to %s", user.email)


@native_bp.route("/register", methods=["POST"])
async def register():
    data = await request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    display_name = (data.get("display_name") or "").strip()
    handle_raw = (data.get("handle") or "").strip()

    if not EMAIL_RE.match(email):
        return jsonify({"error": "invalid_email"}), 400
    if len(password) < 12:
        return jsonify({"error": "password_too_short", "min_length": 12}), 400
    if not display_name or len(display_name) > 80:
        return jsonify({"error": "invalid_display_name"}), 400
    # A handle the user explicitly typed must be valid up front; an absent one is
    # derived from the display name below (and only then can it be empty).
    if handle_raw and normalize_handle(handle_raw) is None:
        return jsonify({"error": "invalid_handle"}), 400

    async with async_session() as session:
        try:
            ip = await client_ip(session)
            await check_and_record(session, identity("register:ip", ip), limit=3, window_seconds=3600)
            await session.commit()
        except RateLimitExceeded as exc:
            await session.rollback()
            return jsonify({"error": "rate_limited", "retry_after": exc.retry_after_seconds}), 429

    async with async_session() as session:
        existing = await session.scalar(select(User.id).where(User.email == email))
        if existing:
            return jsonify({"error": "email_in_use"}), 409

        # Registration gating. The very first account always succeeds and becomes
        # admin (bootstrap), regardless of mode — so a fresh instance is reachable.
        settings = await get_settings(session)
        is_bootstrap = (await session.scalar(select(func.count(User.id)))) == 0
        invite_id = None
        if not is_bootstrap:
            mode = settings.registration_mode
            if mode == "closed":
                return jsonify({"error": "registration_closed"}), 403
            if mode == "invite":
                invite = await find_valid_invite(session, (data.get("invite") or "").strip())
                if invite is None:
                    return jsonify({"error": "invite_required"}), 403
                if invite.email and invite.email.lower() != email:
                    return jsonify({"error": "invite_email_mismatch"}), 403
                invite_id = invite.id
            # mode == "open": no gate.

        # Email verification only makes sense when email can actually be sent.
        # Auto-verify the bootstrap admin (the operator standing the instance up)
        # and anyone who registers while SMTP is unconfigured — otherwise they'd
        # be stuck unable to verify, log in, or reach the admin UI to set up SMTP.
        smtp_configured = bool(settings.smtp_host)
        email_verified = is_bootstrap or not smtp_configured

        # Resolve the handle: the one the user typed, else derived from the display
        # name. On a collision we report it back so the user can pick another —
        # we never silently append random characters.
        if handle_raw:
            handle = normalize_handle(handle_raw)
        else:
            handle = derive_handle(display_name) or None
            if handle is None:
                # Name had no usable characters and the user supplied none → only
                # then fall back to a server-generated handle.
                handle = await allocate_handle(session, display_name)
        if await is_handle_taken(session, handle):
            return jsonify({"error": "handle_taken", "handle": handle}), 409

        candidate = User(
            email=email,
            password_hash=hash_password(password),
            display_name=display_name,
            handle=handle,
            is_admin=is_bootstrap,
            email_verified=email_verified,
        )
        session.add(candidate)
        try:
            await session.commit()
            user = candidate
        except IntegrityError:
            # Lost a concurrent-signup race — disambiguate which unique field clashed.
            await session.rollback()
            if await session.scalar(select(User.id).where(User.email == email)):
                return jsonify({"error": "email_in_use"}), 409
            return jsonify({"error": "handle_taken", "handle": handle}), 409

        # Consume the invite only once the account actually exists.
        if invite_id is not None:
            await session.execute(
                update(Invite).where(Invite.id == invite_id).values(uses=Invite.uses + 1)
            )
            await session.commit()

        # Enrol the new account in every audience room it qualifies for. A
        # brand-new member holds no roles, so in practice that is the
        # everyone-rooms — but asking the general question means a room scoped
        # to a role can never accidentally collect somebody at signup.
        await reconcile_member(session, user.id)
        await session.commit()

        # Only send a verification email when one is actually required. A send
        # that fails does not fail the registration — but it does leave the
        # account holding a link nobody received, which is what the resend
        # endpoint below exists to answer.
        if not email_verified:
            await _send_verification(user)

    return jsonify(
        {
            "id": str(user.id),
            "email": user.email,
            "display_name": user.display_name,
            "email_verified": email_verified,
        }
    ), 201


@native_bp.route("/verify-email", methods=["POST"])
async def verify_email():
    data = await request.get_json(silent=True) or {}
    token = data.get("token") or ""
    try:
        payload = verify_token("verify_email", token)
    except TokenError:
        return jsonify({"error": "invalid_token"}), 400

    user_id = uuid.UUID(payload["user_id"])
    async with async_session() as session:
        await session.execute(update(User).where(User.id == user_id).values(email_verified=True))
        await session.commit()
    return jsonify({"status": "verified"}), 200


@native_bp.route("/verify-email/resend", methods=["POST"])
async def verify_email_resend():
    """Send another verification link.

    Registration mints exactly one, good for a day, and until this existed
    nothing could mint a second. Three ordinary things stranded an account with
    no self-serve way out: the mail landed in spam, the day ran out over a
    weekend, or SMTP was configured but failing at the moment of signup — in
    which case the account was told to check an inbox nothing was ever sent to.
    The only exit was an admin editing the row.

    Answers 200 whatever happens, exactly as the reset request does. An address
    with no account, an address already verified, and an address that just
    received a link are indistinguishable from out here — because a caller who
    could tell them apart would have a membership oracle, and this endpoint
    needs no authentication to reach.

    Which is also why a failed SEND is not reported. Saying "this server can't
    mail you right now" is only sayable about an address the server was going to
    write to, so it would answer the question the 200 exists to refuse. The
    failure goes to the log, where the operator is the one who can act on it.
    """
    data = await request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()

    async with async_session() as session_db:
        refused = await _meter_mail(session_db, email, "verify")
        if refused is not None:
            return refused

        user = await session_db.scalar(select(User).where(User.email == email))
        # Nothing for an account that is already in. A second "confirm your
        # email" to somebody who confirmed it is a message that can only confuse
        # — and a link that would verify what is already verified.
        if user is not None and not user.email_verified:
            await _send_verification(user)

    return jsonify({"status": "ok"}), 200


@native_bp.route("/login", methods=["POST"])
async def login():
    data = await request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    async with async_session() as session_db:
        try:
            ip = await client_ip(session_db)
            # Two axes of brute-force defense. Per-email (all attempts spend
            # budget) throttles targeted guessing at one account. Per-IP gates
            # on FAILURES only — recorded below on a bad credential check — so
            # password spraying (many accounts, few guesses each) runs dry,
            # while a shared NAT/CGNAT address full of people logging in
            # successfully never burns the bucket.
            await check(session_db, identity("login:ip", ip), limit=20, window_seconds=900)
            await check_and_record(session_db, identity("login:email", email), limit=5, window_seconds=900)
            await session_db.commit()
        except RateLimitExceeded as exc:
            await session_db.rollback()
            return jsonify({"error": "rate_limited", "retry_after": exc.retry_after_seconds}), 429

    async with async_session() as session_db:
        user = await session_db.scalar(select(User).where(User.email == email))
        if not user or not user.password_hash or not verify_password(password, user.password_hash):
            # Only a failed guess spends the per-IP budget checked above.
            await record(session_db, identity("login:ip", ip))
            await session_db.commit()
            return jsonify({"error": "invalid_credentials"}), 401
        # Checked BEFORE email verification, and the order is deliberate: a
        # suspended account's state was decided by a moderator and outranks a
        # housekeeping flag. Telling somebody to verify their email when the
        # real answer is "a moderator suspended you" sends them off to do
        # something that cannot possibly help — and, with the suspension check
        # second, an unverified suspended member could never reach the appeal.
        if is_suspended(user.suspended_at, user.suspended_until):
            # Let in, deliberately. The session is
            # confined to their own profile, the suspension and the appeal by
            # auth.exile; being let in is what makes the appeal reachable at
            # all, and what lets them read why. `/me` carries the details.
            await login_user(user.id)
            return jsonify(await self_body(session_db, user)), 200
        if not user.email_verified:
            # Verification only matters when email can be sent. With no SMTP
            # configured it's unenforceable, so heal the flag and let them in —
            # this also rescues accounts created before that rule existed.
            settings = await get_settings(session_db)
            if settings.smtp_host:
                return jsonify({"error": "email_not_verified"}), 403
            user.email_verified = True
            await session_db.commit()

        await login_user(user.id)
        return jsonify(await self_body(session_db, user)), 200


@native_bp.route("/logout", methods=["POST"])
async def logout():
    await logout_user()
    return jsonify({"status": "logged_out"}), 200


# --- signed-in devices -----------------------------------------------


@native_bp.route("/sessions", methods=["GET"])
async def list_sessions():
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    current = current_session_id()
    async with async_session() as session_db:
        rows = (
            await session_db.scalars(
                select(UserSession)
                .where(UserSession.user_id == uid)
                .order_by(UserSession.last_seen_at.desc())
            )
        ).all()
    return jsonify(
        {
            "sessions": [
                {
                    "id": str(row.id),
                    "device": describe_device(row.user_agent),
                    "created_at": row.created_at.isoformat(),
                    "last_seen_at": row.last_seen_at.isoformat(),
                    "current": row.id == current,
                }
                for row in rows
            ]
        }
    ), 200


@native_bp.route("/sessions/<session_id>", methods=["DELETE"])
async def end_session(session_id):
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    try:
        target = uuid.UUID(session_id)
    except ValueError:
        return jsonify({"error": "not_found"}), 404
    if target == current_session_id():
        # Ending the session you are using is signing out, and the cookie has
        # to go with it.
        await logout_user()
        return jsonify({"status": "ended", "signed_out": True}), 200
    async with async_session() as session_db:
        # Scoped to the caller, so somebody else's session id answers exactly
        # like one that never existed.
        ended = await end_sessions(session_db, uid, only=target)
    if not ended:
        return jsonify({"error": "not_found"}), 404
    return jsonify({"status": "ended", "signed_out": False}), 200


@native_bp.route("/sessions/end-others", methods=["POST"])
async def end_other_sessions():
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    async with async_session() as session_db:
        ended = await end_sessions(session_db, uid, keep=current_session_id())
    return jsonify({"ended": len(ended)}), 200


@native_bp.route("/password-reset/request", methods=["POST"])
async def password_reset_request():
    data = await request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()

    async with async_session() as session_db:
        refused = await _meter_mail(session_db, email, "reset")
        if refused is not None:
            return refused

        user = await session_db.scalar(select(User).where(User.email == email))

    # Always return 200 to avoid leaking whether the email is registered
    if user:
        token = make_token("password_reset", user.id, ttl_seconds=3600)
        reset_url = f"{Config.PUBLIC_BASE_URL}/reset-password?token={token}"
        try:
            await send_password_reset_email(user.email, user.display_name, reset_url)
        except Exception:
            logger.exception("Failed to send password reset email to %s", user.email)

    return jsonify({"status": "ok"}), 200


@native_bp.route("/password-reset/token", methods=["GET"])
async def password_reset_token():
    """Whose password a reset link sets, so the form can say so.

    Not a disclosure: the token is a signed grant over exactly this account, so
    anyone who can call this can already change the password. What it buys is
    two things the form had no way to do — confirm you're about to reset the
    account you meant, and give a password manager the username to file the new
    password against, so it updates your existing entry instead of stranding it.

    Deliberately not rate-limited: this is a signature check and one indexed
    read, and recording a rate-limit bucket would cost a WRITE — more than the
    work it was protecting. Guessing a token isn't the attack it's signed
    against.
    """
    try:
        payload = verify_token("password_reset", request.args.get("token") or "")
    except TokenError:
        return jsonify({"error": "invalid_token"}), 400

    async with async_session() as session_db:
        user = await session_db.get(User, uuid.UUID(payload["user_id"]))
    if user is None:
        return jsonify({"error": "invalid_token"}), 400
    return jsonify({"email": user.email}), 200


@native_bp.route("/password-reset/confirm", methods=["POST"])
async def password_reset_confirm():
    data = await request.get_json(silent=True) or {}
    token = data.get("token") or ""
    new_password = data.get("new_password") or ""

    if len(new_password) < 12:
        return jsonify({"error": "password_too_short", "min_length": 12}), 400

    try:
        payload = verify_token("password_reset", token)
    except TokenError:
        return jsonify({"error": "invalid_token"}), 400

    user_id = uuid.UUID(payload["user_id"])
    async with async_session() as session_db:
        await session_db.execute(
            update(User).where(User.id == user_id).values(password_hash=hash_password(new_password))
        )
        await session_db.commit()
        # A reset is how somebody takes an account back. Every session that
        # existed before it ends, wherever it is, or the person they are taking
        # it back from stays signed in.
        await end_sessions(session_db, user_id)
    return jsonify({"status": "password_reset"}), 200
