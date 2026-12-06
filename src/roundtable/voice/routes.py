"""Voice HTTP endpoints.

Just one: minting short-lived TURN credentials. The mesh's signaling rides the
chat WebSocket (chat/ws.py) and media is peer-to-peer, so the only thing the
server hands out over HTTP is a time-limited credential for the optional TURN
relay — and only when the operator has configured one.
"""
import base64
import hashlib
import hmac
import time

from quart import Blueprint, jsonify

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.invites.service import get_settings
from roundtable.models import async_session

voice_bp = Blueprint("voice", __name__, url_prefix="/api/voice")

# Credential lifetime. Long enough that a long call never loses its relay
# mid-stream, but short relative to the shared secret — a leaked credential is
# useless within hours, and the client re-mints on every join anyway.
TURN_TTL_SECONDS = 12 * 60 * 60


def make_turn_credential(secret: str, identity: str, ttl: int, now: int) -> tuple[str, str]:
    """Derive a coturn use-auth-secret credential pair.

    Pure + deterministic (extracted so it's unit-testable): username is
    `<expiry-unix>:<identity>`, password is base64(HMAC-SHA1(secret, username)).
    coturn re-derives the same HMAC to validate, and rejects an expired username.
    """
    expiry = now + ttl
    username = f"{expiry}:{identity}"
    digest = hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()
    return username, base64.b64encode(digest).decode()


@voice_bp.route("/turn-credentials", methods=["GET"])
@require_auth
async def turn_credentials():
    """Mint short-lived TURN credentials (coturn use-auth-secret / REST scheme).

    The relay is never open: coturn accepts a connection only if the password
    equals HMAC-SHA1(shared_secret, username) and the expiry baked into the
    username hasn't passed. The shared secret never leaves the server — the
    client only ever receives the derived, expiring credential. Returns 204 when
    voice is off or no TURN relay is configured, so the mesh falls back to STUN.
    """
    uid = current_user_id()
    async with async_session() as db:
        settings = await get_settings(db)

    if not settings.voice_enabled or not settings.turn_configured:
        return "", 204

    # Embedding the user id in the username makes relay sessions traceable.
    username, credential = make_turn_credential(
        settings.voice_turn_secret, str(uid), TURN_TTL_SECONDS, int(time.time())
    )

    return jsonify(
        {
            "username": username,
            "credential": credential,
            "ttl": TURN_TTL_SECONDS,
            "urls": settings.turn_urls(),
        }
    )
