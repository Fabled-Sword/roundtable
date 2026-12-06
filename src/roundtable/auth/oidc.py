"""Generic OIDC relying-party flow — multi-provider social / SSO login.

One slug-parameterized blueprint (/api/auth/oidc/<slug>/start|callback) drives
every configured provider (auth_providers table). The mechanics are standard
OIDC-discovery: PKCE, state/nonce, discovery-doc endpoint resolution, JWKS
verify — provider-independent, so a new provider is a DB row, not code.

A provider whose `kind` is not "oidc" is plain OAuth2 (Patreon). Its
endpoints and its who-is-this mapping come from an adapter in auth/oauth2.py
instead of from discovery and an id_token. Everything after the claims
(linking, link-or-create, the native handoff) is the same code for both.
"""
import base64
import hashlib
import logging
import secrets
import uuid
from urllib.parse import urlencode

import httpx
from quart import Blueprint, jsonify, redirect, request, session
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.auth.handles import allocate_handle
from roundtable.auth.oauth2 import ADAPTERS, OAuth2Adapter
from roundtable.auth.sessions import current_user_id, login_user
from roundtable.auth.tokens import TokenError, make_token, verify_token
from roundtable.chat.audience import reconcile_member
from roundtable.config import Config
from roundtable.content.citation import self_body
from roundtable.invites.service import find_valid_invite, get_settings
from roundtable.models import async_session
from roundtable.models.auth_provider import DEFAULT_OIDC_SCOPES, AuthProvider
from roundtable.models.external_identity import UserExternalIdentity
from roundtable.models.invite import Invite
from roundtable.models.patreon import PatreonCampaign
from roundtable.models.user import User
from roundtable.patreon import api as patreon_api
from roundtable.patreon import sync as patreon_sync
from roundtable.patreon.api import CAMPAIGN_SCOPES

logger = logging.getLogger(__name__)
oidc_bp = Blueprint("auth_oidc", __name__, url_prefix="/api/auth/oidc")

# Discovery docs are keyed by issuer (shared across providers on the same issuer),
# cleared when a provider's config changes (admin routes).
DISCOVERY_CACHE: dict[str, dict] = {}


def _redirect_uri(slug: str) -> str:
    # Must exactly match what's registered in the provider's console (per slug).
    return f"{Config.PUBLIC_BASE_URL.rstrip('/')}/api/auth/oidc/{slug}/callback"


async def _get_provider(slug: str) -> AuthProvider | None:
    """Load a provider by slug. Detached after the session closes, but we only
    read scalar columns (no relationships), so that's fine."""
    async with async_session() as db:
        return await db.scalar(select(AuthProvider).where(AuthProvider.slug == slug))


async def _discover(issuer: str) -> dict:
    if not issuer:
        raise RuntimeError("OIDC issuer not configured")
    if issuer in DISCOVERY_CACHE:
        return DISCOVERY_CACHE[issuer]
    discovery_url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    async with httpx.AsyncClient(timeout=5.0) as http:
        response = await http.get(discovery_url)
        response.raise_for_status()
        DISCOVERY_CACHE[issuer] = response.json()
    return DISCOVERY_CACHE[issuer]


def _pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    return verifier, _pkce_challenge(verifier)


@oidc_bp.route("/<slug>/start", methods=["GET"])
async def start(slug):
    provider = await _get_provider(slug)
    if provider is None or not provider.is_usable:
        return jsonify({"error": "provider_not_configured"}), 503

    adapter = ADAPTERS.get(provider.kind)
    if provider.kind != "oidc" and adapter is None:
        # A row naming an adapter this build does not have.
        return jsonify({"error": "provider_not_configured"}), 503
    if adapter is not None:
        authorization_endpoint = adapter.authorize_url
    else:
        try:
            authorization_endpoint = (await _discover(provider.issuer))["authorization_endpoint"]
        except (httpx.HTTPError, RuntimeError, KeyError):
            logger.exception("OIDC discovery failed for %s", slug)
            return jsonify({"error": "provider_unreachable"}), 503

    # Campaign mode: an admin connecting the creator's Patreon campaign for the
    # tier sync (patreon/sync.py), through this same client and callback URL.
    # Asks for read access to the campaign and its members instead of a sign-in.
    campaign = bool(request.args.get("campaign"))
    session.pop("oidc_campaign", None)
    if campaign:
        if provider.kind != "patreon" or not await _is_admin(current_user_id()):
            return jsonify({"error": "forbidden"}), 403
        session["oidc_campaign"] = True

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier, challenge = _pkce_pair()
    session["oidc_state"] = state
    session["oidc_nonce"] = nonce
    session["oidc_verifier"] = verifier
    # Bind the flow to this slug so a callback can't be replayed against another
    # provider's start.
    session["oidc_slug"] = slug
    # Link mode: a member connecting this provider to their existing account (vs a
    # fresh login). The callback ATTACHES the identity instead of match-or-create.
    #  - Web: the browser carries the member's session cookie, so we bind the link
    #    to current_user_id() here.
    #  - Native (Android): the Custom Tab has NO app session cookie, so we can't
    #    identify the member yet. Defer it — the callback hands back a link_code the
    #    app redeems on an AUTHENTICATED request (/native/link-exchange), which is
    #    where the member is finally resolved from their real session.
    uid = current_user_id()
    session.pop("oidc_link_user", None)
    session.pop("oidc_link_native", None)
    if request.args.get("link"):
        if request.args.get("native"):
            session["oidc_link_native"] = True
        elif uid is not None:
            session["oidc_link_user"] = str(uid)
    # Invite token: lets a new user provision their account via SSO on an
    # invite-only instance (no separate native registration first). The callback
    # validates + consumes it when creating the account.
    invite = request.args.get("invite")
    if invite:
        session["oidc_invite"] = invite
    else:
        session.pop("oidc_invite", None)
    # Native app login: the OIDC round-trip runs in a Custom Tab, so the app can't
    # read the resulting session cookie. In native mode the callback hands back a
    # short-lived one-time code via the app's custom scheme, bound to a PKCE-style
    # challenge the app generated — so a scheme-hijacking app can't redeem a
    # stolen code (it never has the verifier).
    if request.args.get("native"):
        nsc = request.args.get("nsc")
        if not nsc:
            return jsonify({"error": "native_challenge_required"}), 400
        session["oidc_native"] = True
        session["oidc_native_challenge"] = nsc
    else:
        session.pop("oidc_native", None)
        session.pop("oidc_native_challenge", None)

    params = {
        "response_type": "code",
        "client_id": provider.client_id,
        "redirect_uri": _redirect_uri(slug),
        "scope": CAMPAIGN_SCOPES if campaign else (provider.scopes or DEFAULT_OIDC_SCOPES),
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if adapter is not None:
        # No id_token, so nothing would ever check a nonce.
        params.pop("nonce")
        if not adapter.pkce:
            params.pop("code_challenge")
            params.pop("code_challenge_method")
    return redirect(f"{authorization_endpoint}?{urlencode(params)}")


async def _decode_id_token(id_token: str, issuer: str) -> dict:
    """Verify the ID token signature against the provider's JWKS and return claims."""
    from joserfc import jwt
    from joserfc.jwk import KeySet
    from joserfc.jwt import JWTClaimsRegistry

    discovery = await _discover(issuer)
    async with httpx.AsyncClient(timeout=5.0) as http:
        jwks_response = await http.get(discovery["jwks_uri"])
        jwks_response.raise_for_status()
        keyset = KeySet.import_key_set(jwks_response.json())

    # Pin RS256 so a token can't downgrade us to an unexpected (or "none") signing
    # scheme. RS256 is the OIDC default and what Google/Authentik/Auth0/Keycloak
    # sign with; widen this allowlist per discovery only if a future provider needs it.
    token = jwt.decode(id_token, keyset, algorithms=["RS256"])
    JWTClaimsRegistry().validate(token.claims)  # raises if exp/nbf/iat invalid
    return dict(token.claims)


async def _exchange_code(
    code: str, redirect_uri: str, verifier: str, issuer: str, client_id: str, client_secret: str | None
) -> dict:
    discovery = await _discover(issuer)
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
        "code_verifier": verifier,
    }
    async with httpx.AsyncClient(timeout=5.0) as http:
        response = await http.post(discovery["token_endpoint"], data=data)
        response.raise_for_status()
        return response.json()


async def _oauth2_claims(
    adapter: OAuth2Adapter,
    code: str,
    redirect_uri: str,
    verifier: str,
    client_id: str,
    client_secret: str | None,
) -> dict:
    """Code → access token → the provider's who-is-this answer → OIDC-shaped claims."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if adapter.pkce:
        data["code_verifier"] = verifier
    async with httpx.AsyncClient(timeout=5.0) as http:
        token = await http.post(adapter.token_url, data=data)
        token.raise_for_status()
        access_token = token.json()["access_token"]
        info = await http.get(adapter.userinfo_url, headers={"Authorization": f"Bearer {access_token}"})
        info.raise_for_status()
        return adapter.claims(info.json())


async def _link_or_create(
    session_db: AsyncSession, claims: dict, provider_slug: str, invite_token: str | None = None
) -> User:
    sub = claims.get("sub")
    email = (claims.get("email") or "").strip().lower()
    email_verified = bool(claims.get("email_verified"))
    name = claims.get("name") or claims.get("preferred_username") or email or "New member"

    if not sub:
        raise ValueError("missing sub claim")

    # 1) Existing (provider, subject) link — straight login.
    link = await session_db.scalar(
        select(UserExternalIdentity).where(
            UserExternalIdentity.provider == provider_slug,
            UserExternalIdentity.subject == sub,
        )
    )
    if link:
        user = await session_db.get(User, link.user_id)
        if user is None:
            raise RuntimeError("dangling external identity")
        return user

    # 2) Match by email ONLY when the provider vouches it's verified — auto-linking
    #    on an unverified email would let an SSO account claim someone else's identity.
    if email and email_verified:
        existing = await session_db.scalar(select(User).where(User.email == email))
        if existing:
            session_db.add(UserExternalIdentity(user_id=existing.id, provider=provider_slug, subject=sub))
            await session_db.flush()
            return existing
        # 3) No match — provision a fresh SSO account. Gate on registration mode,
        #    mirroring native register (auth/native.py): bootstrap first user →
        #    admin; open → allowed; invite → requires a valid (optionally
        #    email-bound) invite; closed → refused. So SSO can't bypass the gate,
        #    but an invited person CAN provision straight through SSO.
        settings = await get_settings(session_db)
        is_bootstrap = (await session_db.scalar(select(func.count(User.id)))) == 0
        invite = None
        if not is_bootstrap:
            mode = settings.registration_mode
            if mode == "closed":
                raise ValueError("registration_closed")
            if mode == "invite":
                invite = await find_valid_invite(session_db, (invite_token or "").strip())
                if invite is None:
                    raise ValueError("invite_required")
                if invite.email and invite.email.strip().lower() != email:
                    raise ValueError("invite_email_mismatch")
            # mode == "open": no gate.
        user = User(
            email=email,
            email_verified=True,
            password_hash=None,
            display_name=name,
            handle=await allocate_handle(session_db, name),
            is_admin=is_bootstrap,
        )
        session_db.add(user)
        await session_db.flush()
        session_db.add(UserExternalIdentity(user_id=user.id, provider=provider_slug, subject=sub))
        # Consume the invite now the account exists (mirror native: uses += 1).
        if invite is not None:
            await session_db.execute(
                update(Invite).where(Invite.id == invite.id).values(uses=Invite.uses + 1)
            )
        await session_db.flush()
        # Same enrolment the native path does — see auth/native.py.
        await reconcile_member(session_db, user.id)
        return user

    raise ValueError("email_unverified")


def _clear_oidc_session() -> None:
    for key in (
        "oidc_state",
        "oidc_nonce",
        "oidc_verifier",
        "oidc_slug",
        "oidc_link_user",
        "oidc_link_native",
        "oidc_invite",
        "oidc_native",
        "oidc_native_challenge",
        "oidc_campaign",
    ):
        session.pop(key, None)


def _sso_error(code: str):
    # Browser-facing callback failures bounce to /login with a code the SPA maps
    # to friendly copy (vs dumping raw JSON in the user's tab).
    return redirect(f"/login?sso_error={code}")


def _link_error(code: str):
    # /settings, not /profile: the connected-accounts card moved there with the
    # rest of the account, and this redirect is the only way somebody sees the
    # outcome of a link attempt.
    return redirect(f"/settings?link_error={code}")


# Native app handoff: outcomes go back to the Android app via its custom scheme.
NATIVE_SCHEME = "roundtable://auth"

# A native link_code carries the external identity to be attached, not a user — the
# member is resolved from the authenticated /native/link-exchange request, not the
# token. make_token requires a user_id, so bind an unused all-zero placeholder.
_UNBOUND_USER = uuid.UUID(int=0)


def _native_redirect(**params):
    return redirect(f"{NATIVE_SCHEME}?{urlencode(params)}")


def _login_fail(code: str, native: bool):
    # Route a login/provision failure to the native app (custom scheme) or the web
    # login page, depending on where the flow was started.
    return _native_redirect(error=code) if native else _sso_error(code)


async def _attach_identity(
    session_db: AsyncSession, user_id: uuid.UUID, provider_slug: str, sub: str
) -> None:
    """Link (provider_slug, sub) to an existing user. Idempotent if it's already
    theirs; refuses if the identity is already bound to a different account."""
    existing = await session_db.scalar(
        select(UserExternalIdentity).where(
            UserExternalIdentity.provider == provider_slug,
            UserExternalIdentity.subject == sub,
        )
    )
    if existing is not None:
        if existing.user_id == user_id:
            return
        raise ValueError("already_linked_elsewhere")
    session_db.add(UserExternalIdentity(user_id=user_id, provider=provider_slug, subject=sub))
    await session_db.flush()


async def _is_admin(user_id) -> bool:
    if user_id is None:
        return False
    async with async_session() as db:
        user = await db.get(User, user_id)
        return bool(user and user.is_admin)


def _after_patreon(provider: AuthProvider) -> None:
    """A patron who just signed in or linked Patreon gets their tier's spaces
    now, not at the next hourly sync."""
    if provider.kind == "patreon":
        patreon_sync.kick()


def _campaign_result(**params):
    return redirect(f"/admin?tab=settings&{urlencode(params)}")


async def _connect_campaign(provider: AuthProvider, code: str, redirect_uri: str):
    """The end of campaign mode: keep the creator's tokens, read the campaign
    and its tiers, and run the first sync. Back to the admin card either way."""
    if not await _is_admin(current_user_id()):
        return _campaign_result(patreon_error="forbidden")
    try:
        tokens = await patreon_api.exchange_code(code, redirect_uri, provider.client_id, provider.client_secret)
        campaign = await patreon_api.fetch_campaign(tokens.access_token)
    except patreon_api.PatreonError as exc:
        logger.warning("patreon connect failed: %s", exc)
        return _campaign_result(patreon_error="connect_failed")
    async with async_session() as db:
        # One campaign per instance: connecting again replaces the last.
        await db.execute(delete(PatreonCampaign))
        db.add(PatreonCampaign(
            provider_id=provider.id,
            campaign_id=campaign.campaign_id,
            name=campaign.name,
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            token_expires_at=tokens.expires_at,
        ))
        await patreon_sync.store_tiers(db, campaign)
        await db.commit()
    patreon_sync.kick()
    return _campaign_result(patreon="connected")


@oidc_bp.route("/<slug>/callback", methods=["GET"])
async def callback(slug):
    code = request.args.get("code")
    state = request.args.get("state")
    expected_state = session.get("oidc_state")
    verifier = session.get("oidc_verifier")
    # Native = the flow was started by the Android app (Custom Tab). Outcomes go
    # back via the custom scheme instead of the web login page.
    native = bool(session.get("oidc_native"))
    native_challenge = session.get("oidc_native_challenge")
    # State must match AND the flow must have been started for THIS slug.
    if (
        not code
        or not state
        or state != expected_state
        or not verifier
        or session.get("oidc_slug") != slug
    ):
        return _login_fail("invalid_callback", native)

    provider = await _get_provider(slug)
    if provider is None or not provider.is_usable:
        return _login_fail("provider_not_configured", native)

    redirect_uri = _redirect_uri(slug)
    if session.get("oidc_campaign"):
        _clear_oidc_session()
        return await _connect_campaign(provider, code, redirect_uri)
    adapter = ADAPTERS.get(provider.kind)
    if provider.kind != "oidc" and adapter is None:
        return _login_fail("provider_not_configured", native)
    try:
        if adapter is not None:
            claims = await _oauth2_claims(
                adapter, code, redirect_uri, verifier, provider.client_id, provider.client_secret
            )
        else:
            token_response = await _exchange_code(
                code, redirect_uri, verifier, provider.issuer, provider.client_id, provider.client_secret
            )
            claims = await _decode_id_token(token_response["id_token"], provider.issuer)
    except (httpx.HTTPError, ValueError, KeyError):
        logger.exception("OIDC token exchange failed for %s", slug)
        return _login_fail("token_exchange_failed", native)

    link_user_raw = session.get("oidc_link_user")
    link_native = bool(session.get("oidc_link_native"))
    sub = claims.get("sub")
    if not sub:
        _clear_oidc_session()
        if link_user_raw:
            return _link_error("invalid_claims")
        if link_native:
            return _native_redirect(link_error="invalid_claims")
        return _login_fail("invalid_claims", native)

    # Web link mode: attach this identity to the logged-in user and return to their
    # profile — no login, no match-or-create.
    if link_user_raw:
        try:
            async with async_session() as session_db:
                await _attach_identity(session_db, uuid.UUID(link_user_raw), slug, sub)
                await session_db.commit()
        except ValueError as exc:
            _clear_oidc_session()
            err = "already_linked_elsewhere" if str(exc) == "already_linked_elsewhere" else "invalid_claims"
            return _link_error(err)
        _clear_oidc_session()
        _after_patreon(provider)
        return redirect("/settings?linked=1")

    # Native link mode: we don't know the member here (the Custom Tab has no app
    # session). Hand the app a short-lived link_code carrying the verified identity
    # (provider, sub), PKCE-bound to the app's challenge; the app redeems it on an
    # authenticated request at /native/link-exchange, where the member is resolved.
    if link_native:
        _clear_oidc_session()
        link_code = make_token(
            "native_link",
            _UNBOUND_USER,
            ttl_seconds=120,
            extra={"provider": slug, "sub": sub, "nsc": native_challenge},
        )
        return _native_redirect(link_code=link_code)

    try:
        async with async_session() as session_db:
            user = await _link_or_create(session_db, claims, slug, session.get("oidc_invite"))
            await session_db.commit()
            user_id = user.id
    except ValueError as exc:
        _clear_oidc_session()
        code_str = str(exc)
        if code_str == "email_unverified":
            return _login_fail("email_not_verified", native)
        if code_str in ("registration_closed", "invite_required", "invite_email_mismatch"):
            return _login_fail(code_str, native)
        return _login_fail("invalid_claims", native)

    _clear_oidc_session()
    _after_patreon(provider)
    if native:
        # Hand the app a short-lived one-time code (bound to its PKCE challenge) via
        # the custom scheme; the app swaps it for a session at
        # /api/auth/oidc/native/exchange (it can't read a Custom Tab cookie).
        native_code = make_token(
            "native_auth", user_id, ttl_seconds=120, extra={"nsc": native_challenge}
        )
        return _native_redirect(code=native_code)
    await login_user(user_id)
    return redirect("/")


@oidc_bp.route("/native/exchange", methods=["POST"])
async def native_exchange():
    """Swap a native-auth one-time code (from the custom-scheme handoff) for a
    logged-in session. PKCE-bound: only the app that generated the verifier — never
    sent over the hijackable custom-scheme redirect — can redeem the code."""
    data = await request.get_json(silent=True) or {}
    one_time = data.get("code") or ""
    code_verifier = data.get("code_verifier") or ""
    if not one_time or not code_verifier:
        return jsonify({"error": "invalid_request"}), 400
    try:
        payload = verify_token("native_auth", one_time)
    except TokenError:
        return jsonify({"error": "invalid_code"}), 400
    if not secrets.compare_digest(_pkce_challenge(code_verifier), payload.get("nsc") or ""):
        return jsonify({"error": "invalid_code"}), 400

    async with async_session() as session_db:
        user = await session_db.get(User, uuid.UUID(payload["user_id"]))
        if user is None:
            return jsonify({"error": "invalid_code"}), 400
        # Suspended members sign in like anybody else and land confined to
        # their own profile — see auth.exile. Parity with native login, and the
        # only route an SSO-only member has to the appeal at all: `/api/appeal`
        # used to want a password, which they do not have.
        await login_user(user.id)
        return jsonify(await self_body(session_db, user)), 200


@oidc_bp.route("/native/link-exchange", methods=["POST"])
async def native_link_exchange():
    """Attach an external identity to the CURRENT user, from a native link flow.

    The link_code (custom-scheme handoff minted by the callback) carries the
    verified (provider, sub); it's PKCE-bound so only the app that began the flow
    can redeem it. Crucially the member comes from THIS authenticated request —
    the app's real session — never from the browser, which the Custom Tab lacked.
    """
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    data = await request.get_json(silent=True) or {}
    one_time = data.get("code") or ""
    code_verifier = data.get("code_verifier") or ""
    if not one_time or not code_verifier:
        return jsonify({"error": "invalid_request"}), 400
    try:
        payload = verify_token("native_link", one_time)
    except TokenError:
        return jsonify({"error": "invalid_code"}), 400
    if not secrets.compare_digest(_pkce_challenge(code_verifier), payload.get("nsc") or ""):
        return jsonify({"error": "invalid_code"}), 400
    provider_slug = payload.get("provider") or ""
    sub = payload.get("sub") or ""
    if not provider_slug or not sub:
        return jsonify({"error": "invalid_code"}), 400
    try:
        async with async_session() as session_db:
            await _attach_identity(session_db, uid, provider_slug, sub)
            await session_db.commit()
    except ValueError as exc:
        err = "already_linked_elsewhere" if str(exc) == "already_linked_elsewhere" else "invalid_claims"
        return jsonify({"error": err}), 409
    return jsonify({"status": "linked", "provider": provider_slug}), 200


@oidc_bp.route("/links", methods=["GET"])
async def list_links():
    """The current user's linked external identities + whether they have a
    password (so the UI can guard removing the last sign-in method)."""
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    async with async_session() as db:
        links = (
            await db.execute(
                select(UserExternalIdentity).where(UserExternalIdentity.user_id == uid)
            )
        ).scalars().all()
        # Resolve slugs to display names; a link whose provider was deleted still
        # shows (labelled by slug, marked unavailable) so it can be removed.
        providers = {p.slug: p for p in (await db.execute(select(AuthProvider))).scalars().all()}
        user = await db.get(User, uid)
        has_password = bool(user and user.password_hash)
        items = [
            {
                "provider": link.provider,
                "label": providers[link.provider].display_name if link.provider in providers else link.provider,
                "available": link.provider in providers,
                "linked_at": link.created_at.isoformat(),
            }
            for link in links
        ]
    return jsonify({"items": items, "has_password": has_password}), 200


@oidc_bp.route("/links/<slug>", methods=["DELETE"])
async def unlink(slug):
    uid = current_user_id()
    if uid is None:
        return jsonify({"error": "not_authenticated"}), 401
    async with async_session() as db:
        user = await db.get(User, uid)
        if user is None:
            return jsonify({"error": "not_authenticated"}), 401
        links = (
            await db.execute(
                select(UserExternalIdentity).where(UserExternalIdentity.user_id == uid)
            )
        ).scalars().all()
        target = next((link for link in links if link.provider == slug), None)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        # Don't strand a password-less account — this identity would be its only way in.
        if not user.password_hash and len(links) <= 1:
            return jsonify({"error": "last_login_method"}), 400
        await db.delete(target)
        await db.commit()
    return jsonify({"status": "unlinked"}), 200
