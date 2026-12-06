import hmac
import json
import time
import uuid
from base64 import urlsafe_b64decode, urlsafe_b64encode
from hashlib import sha256

from roundtable.config import Config


class TokenError(Exception):
    pass


def _sign(payload_b64: bytes) -> bytes:
    return urlsafe_b64encode(
        hmac.new(Config.SECRET_KEY.encode("utf-8"), payload_b64, sha256).digest()
    ).rstrip(b"=")


def make_token(
    purpose: str, user_id: uuid.UUID, ttl_seconds: int, extra: dict | None = None
) -> str:
    # `extra` carries optional purpose-specific claims (e.g. the PKCE challenge for
    # the native-auth handoff). Reserved keys are applied last so `extra` can't
    # override purpose/user_id/expires_at.
    payload = dict(extra or {})
    payload.update(
        {
            "purpose": purpose,
            "user_id": str(user_id),
            "expires_at": int(time.time()) + ttl_seconds,
        }
    )
    payload_bytes = json.dumps(payload, sort_keys=True).encode("utf-8")
    payload_b64 = urlsafe_b64encode(payload_bytes).rstrip(b"=")
    sig_b64 = _sign(payload_b64)
    return f"{payload_b64.decode('ascii')}.{sig_b64.decode('ascii')}"


def verify_token(purpose: str, token: str) -> dict:
    try:
        payload_b64_str, sig_b64_str = token.split(".", 1)
        payload_b64 = payload_b64_str.encode("ascii")
        expected_sig = _sign(payload_b64)
        actual_sig = sig_b64_str.encode("ascii")
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise TokenError("bad signature")
        padding = b"=" * (-len(payload_b64) % 4)
        payload = json.loads(urlsafe_b64decode(payload_b64 + padding))
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        raise TokenError("malformed token") from exc

    if payload.get("purpose") != purpose:
        raise TokenError("wrong purpose")
    if payload.get("expires_at", 0) < time.time():
        raise TokenError("expired")
    return payload
