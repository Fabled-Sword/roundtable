"""Web Push (VAPID). Keys auto-generate at first boot; sends run off-loop.

push_subscriptions rows (channel='webpush') hold the browser endpoint + keys.
dispatch_push() is fire-and-forget from request handlers after they commit; dead
endpoints (404/410) are pruned.
"""
import asyncio
import base64
import json
import logging
import uuid
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select

from roundtable.config import Config
from roundtable.models import async_session
from roundtable.models.push_subscription import PushSubscription
from roundtable.models.user import User
from roundtable.models.vapid import VapidKey

logger = logging.getLogger("roundtable.notifications.push")


def _vapid_sub() -> str:
    host = urlparse(Config.PUBLIC_BASE_URL).hostname or "localhost"
    return f"mailto:admin@{host}"


async def ensure_keys() -> None:
    async with async_session() as db:
        if (await db.execute(select(VapidKey).limit(1))).scalar_one_or_none() is not None:
            return
        private = ec.generate_private_key(ec.SECP256R1())
        private_pem = private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        raw_pub = private.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        app_key = base64.urlsafe_b64encode(raw_pub).rstrip(b"=").decode()
        db.add(VapidKey(application_server_key=app_key, private_pem=private_pem))
        await db.commit()


async def application_server_key() -> str | None:
    async with async_session() as db:
        row = (await db.execute(select(VapidKey).limit(1))).scalar_one_or_none()
        return row.application_server_key if row else None


def _send_sync(sub_info: dict, data: str, private_pem: str, claims: dict):
    """Returns the HTTP status on failure (for pruning), or None on success."""
    try:
        webpush(subscription_info=sub_info, data=data, vapid_private_key=private_pem, vapid_claims=dict(claims))
        return None
    except WebPushException as exc:
        return exc.response.status_code if exc.response is not None else 0
    except Exception:
        return 0


async def dispatch_push(user_ids: list, title: str, body: str, url: str) -> None:
    ids = []
    for u in user_ids:
        try:
            ids.append(uuid.UUID(str(u)))
        except (ValueError, AttributeError, TypeError):
            continue
    if not ids:
        return

    async with async_session() as db:
        key = (await db.execute(select(VapidKey).limit(1))).scalar_one_or_none()
        if key is None:
            return
        # Respect the per-user web-push pref.
        enabled = set(
            (await db.execute(select(User.id).where(User.id.in_(ids), User.web_push_enabled.is_(True))))
            .scalars()
            .all()
        )
        if not enabled:
            return
        subs = (
            await db.execute(
                select(PushSubscription).where(
                    PushSubscription.channel == "webpush", PushSubscription.user_id.in_(enabled)
                )
            )
        ).scalars().all()

    if not subs:
        return
    payload = json.dumps({"title": title, "body": body, "url": url})
    claims = {"sub": _vapid_sub()}
    loop = asyncio.get_event_loop()
    dead = []
    for sub in subs:
        sub_info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth_key}}
        status = await loop.run_in_executor(None, _send_sync, sub_info, payload, key.private_pem, claims)
        if status in (404, 410):
            dead.append(sub.id)
    if dead:
        async with async_session() as db:
            await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(dead)))
            await db.commit()


def schedule_push(user_ids: list, title: str, body: str, url: str) -> None:
    """Fire-and-forget — call after the request's own commit."""
    if not user_ids:
        return
    try:
        asyncio.get_event_loop().create_task(dispatch_push(user_ids, title, body, url))
    except RuntimeError:  # no running loop (e.g. tests) — skip
        pass
