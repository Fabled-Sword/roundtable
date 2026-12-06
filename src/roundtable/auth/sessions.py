"""Who is signed in on this request, and the server's record of it.

The session cookie is Quart's signed cookie, and it does not carry the user id
as the whole truth. It carries a random token, and the
server keeps that token's SHA-256 in `user_sessions`, one row per signed-in
device. A cookie whose row is gone is signed out on its next request. That is
what makes a session listable and endable — "sign out that phone", "sign out
everywhere else", a password reset ending every session — none of which a
signed cookie on its own can do: it stays valid until it expires, wherever it
has been copied to.

`load_session` runs before every request and websocket (app.py) and resolves
the cookie once; `current_user_id()` stays a plain synchronous read of what it
found, so its 130-odd call sites did not change.

The row lookup is cached per worker for `_CACHE_TTL`, on the same reasoning as
auth.suspension: this runs on every request, and almost every answer is "still
valid". Ending a session evicts it from this worker's cache at once. With
several workers, another worker can honour an ended session for up to the TTL;
Roundtable runs one hypercorn worker, so in practice the end is immediate.
"""
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from quart import g, has_request_context, request, session, websocket
from sqlalchemy import delete, select, update

from roundtable.models import async_session
from roundtable.models.user_session import UserSession

# What the cookie carried before server-side sessions. A cookie that still has only this is
# from before the sessions table; it is signed out rather than adopted, because
# adopting it would let it survive the password reset that was meant to end it.
SESSION_KEY = "user_id"
TOKEN_KEY = "sid"

# The cookie's lifetime, and the idle limit on the server side: a session
# unseen for this long is over even if somebody still holds the cookie.
LIFETIME = timedelta(days=30)

# last_seen_at is a "roughly when", shown in the devices list. Writing it on
# every request would be a row update per API call for no visible difference.
_TOUCH_EVERY = timedelta(minutes=5)
_CACHE_TTL = timedelta(seconds=30)
_USER_AGENT_MAX = 256


@dataclass
class _Known:
    session_id: uuid.UUID
    user_id: uuid.UUID
    last_seen_at: datetime
    checked_at: datetime


_cache: dict[str, _Known] = {}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _user_agent() -> str | None:
    headers = request.headers if has_request_context() else websocket.headers
    agent = headers.get("User-Agent")
    return agent[:_USER_AGENT_MAX] if agent else None


async def login_user(user_id: uuid.UUID) -> None:
    """Start a session for this device: a fresh row and a fresh token."""
    token = secrets.token_urlsafe(32)
    previous = session.get(TOKEN_KEY)
    now = _now()
    async with async_session() as db:
        if previous:
            # Signing in again on the same browser replaces its session rather
            # than leaving the old row behind as a phantom device.
            await db.execute(delete(UserSession).where(UserSession.token_hash == _hash(previous)))
            _cache.pop(_hash(previous), None)
        # Swept here, one person at a time, rather than by a scheduled job:
        # only that person's list ever shows them.
        await db.execute(
            delete(UserSession).where(
                UserSession.user_id == user_id, UserSession.last_seen_at < now - LIFETIME
            )
        )
        session_id = uuid.uuid4()
        db.add(
            UserSession(
                id=session_id, user_id=user_id, token_hash=_hash(token), user_agent=_user_agent(), last_seen_at=now
            )
        )
        await db.commit()
    session.permanent = True
    session.pop(SESSION_KEY, None)
    session[TOKEN_KEY] = token
    g.auth = (session_id, user_id)


async def logout_user() -> None:
    token = session.pop(TOKEN_KEY, None)
    session.pop(SESSION_KEY, None)
    g.auth = None
    if not token:
        return
    async with async_session() as db:
        await db.execute(delete(UserSession).where(UserSession.token_hash == _hash(token)))
        await db.commit()
    _cache.pop(_hash(token), None)


def current_user_id() -> uuid.UUID | None:
    auth = g.get("auth")
    return auth[1] if auth else None


def current_session_id() -> uuid.UUID | None:
    auth = g.get("auth")
    return auth[0] if auth else None


def _sign_out_cookie() -> None:
    # A websocket cannot set a cookie; there the session is simply not honoured.
    if has_request_context():
        session.pop(TOKEN_KEY, None)
        session.pop(SESSION_KEY, None)


async def load_session() -> None:
    """Resolve this request's cookie to a live session, or to nobody."""
    g.auth = None
    token = session.get(TOKEN_KEY)
    if not token:
        if SESSION_KEY in session:
            _sign_out_cookie()
        return
    digest = _hash(token)
    now = _now()
    known = _cache.get(digest)
    if known is None or now - known.checked_at > _CACHE_TTL:
        known = await _look_up(digest, now)
        if known is None:
            _cache.pop(digest, None)
            _sign_out_cookie()
            return
        _cache[digest] = known
    if now - known.last_seen_at > _TOUCH_EVERY:
        async with async_session() as db:
            await db.execute(
                update(UserSession).where(UserSession.id == known.session_id).values(last_seen_at=now)
            )
            await db.commit()
        known.last_seen_at = now
    g.auth = (known.session_id, known.user_id)


async def _look_up(digest: str, now: datetime) -> _Known | None:
    async with async_session() as db:
        row = await db.scalar(select(UserSession).where(UserSession.token_hash == digest))
        if row is None:
            return None
        if row.last_seen_at < now - LIFETIME:
            await db.delete(row)
            await db.commit()
            return None
        return _Known(row.id, row.user_id, row.last_seen_at, now)


async def end_sessions(
    db, user_id: uuid.UUID, *, only: uuid.UUID | None = None, keep: uuid.UUID | None = None
) -> list[uuid.UUID]:
    """End this person's sessions — one (`only`), or all but one (`keep`), or all.

    Commits. Returns the ids it ended, which a caller can use to tell "nothing
    of yours by that id" from success.
    """
    stmt = delete(UserSession).where(UserSession.user_id == user_id)
    if only is not None:
        stmt = stmt.where(UserSession.id == only)
    if keep is not None:
        stmt = stmt.where(UserSession.id != keep)
    ended = list((await db.execute(stmt.returning(UserSession.id))).scalars().all())
    await db.commit()
    if ended:
        gone = set(ended)
        for digest in [d for d, k in _cache.items() if k.session_id in gone]:
            _cache.pop(digest, None)
        # An open chat socket was authenticated when it connected; close it, or
        # an ended session keeps receiving messages until it reconnects.
        from roundtable.chat.realtime import hub

        hub.end_sessions({str(s) for s in gone})
    return ended


def describe_device(user_agent: str | None) -> str:
    """A short name for a session in the devices list, from its User-Agent."""
    agent = (user_agent or "").lower()
    if not agent:
        return "Unknown device"
    # The Android app sends OkHttp's default agent.
    if agent.startswith("okhttp"):
        return "Roundtable for Android"
    browser = next(
        (name for key, name in _BROWSERS if key in agent),
        "Browser",
    )
    system = next((name for key, name in _SYSTEMS if key in agent), None)
    return f"{browser} on {system}" if system else browser


# Order matters: Edge and Chrome both say "chrome", and Chrome says "safari".
_BROWSERS = (
    ("edg/", "Edge"),
    ("firefox/", "Firefox"),
    ("chrome/", "Chrome"),
    ("safari/", "Safari"),
)
# Android says "linux" too, and iOS says "mac os x".
_SYSTEMS = (
    ("android", "Android"),
    ("iphone", "iPhone"),
    ("ipad", "iPad"),
    ("windows", "Windows"),
    ("mac os x", "macOS"),
    ("cros", "ChromeOS"),
    ("linux", "Linux"),
)
