"""In-process realtime hub + cross-worker fan-out via Postgres LISTEN/NOTIFY.

No Redis: each worker opens one dedicated asyncpg connection that LISTENs on the
'chat' channel and pushes events to that worker's local WebSocket connections.
Publishers call publish()/publish_room() inside a DB transaction; the NOTIFY
fires on commit, so clients only ever see committed messages, and every worker
(hence every connected device) receives it. Fine for a single closed community
(25-200).

Postgres hard-caps a NOTIFY payload at 8000 bytes, and everything here is sized
against that cap rather than hoping to stay under it:

- Room-wide frames (`publish_room`) ship a room id, not a member list — the
  listening side resolves which of ITS connected users are members with one
  indexed SELECT. A member list alone would blow the cap at ~200 members, which
  is inside this community's design size.
- User-list frames (`publish`) chunk their recipients across several notifies,
  so a community-wide notification is a few round trips, never a failure.
- Potentially-large events (message bodies) go through `frame_or_refresh`,
  which downgrades an oversize frame to a `room_refresh` nudge the client
  answers by refetching — the same nudge model notifications use: the frame
  says "go and look", the durable copy is behind the API.
"""
import asyncio
import json
import logging
import uuid
from collections import defaultdict

import asyncpg
from sqlalchemy import text

from roundtable.config import Config

logger = logging.getLogger("roundtable.chat.realtime")

_CHANNEL = "chat"
# Headroom under the 8000-byte NOTIFY cap for the payload envelope.
_MAX_PAYLOAD = 7800


class Connection:
    def __init__(self, user_id: str, session_id: str | None = None) -> None:
        self.user_id = user_id
        # The sign-in this socket was opened under, so ending that session
        # (auth.sessions.end_sessions) can close it.
        self.session_id = session_id
        self.queue: asyncio.Queue = asyncio.Queue()


class Hub:
    def __init__(self) -> None:
        self._by_user: dict[str, set[Connection]] = defaultdict(set)

    def add(self, conn: Connection) -> None:
        self._by_user[conn.user_id].add(conn)

    def remove(self, conn: Connection) -> None:
        bucket = self._by_user.get(conn.user_id)
        if bucket is not None:
            bucket.discard(conn)
            if not bucket:
                self._by_user.pop(conn.user_id, None)

    def user_ids(self) -> list[str]:
        """Users with at least one live connection on THIS worker."""
        return list(self._by_user.keys())

    def deliver(self, recipients: list[str], event: dict) -> None:
        # recipients == ["*"] is a broadcast to every locally-connected client
        # (presence + live-feed events go to everyone, not a member list).
        if recipients == ["*"]:
            self.deliver_all(event)
            return
        for uid in recipients:
            for conn in self._by_user.get(uid, ()):  # snapshot-safe: set iter on small sets
                conn.queue.put_nowait(event)

    def end_sessions(self, session_ids: set[str]) -> None:
        # None on the queue is the drain loop's signal to close the socket.
        for bucket in list(self._by_user.values()):
            for conn in bucket:
                if conn.session_id in session_ids:
                    conn.queue.put_nowait(None)

    def deliver_all(self, event: dict) -> None:
        for bucket in list(self._by_user.values()):
            for conn in bucket:
                conn.queue.put_nowait(event)


hub = Hub()
_listener_conn: asyncpg.Connection | None = None
# Frames dispatch through one ordered queue per worker: room-scoped frames need
# an async membership lookup, and doing that inline from the notify callback
# would let a fast lookup overtake a slow one and deliver a message after its
# own edit.
_frames: asyncio.Queue = asyncio.Queue()
_pump_task: asyncio.Task | None = None


def _dsn() -> str:
    # asyncpg.connect wants a bare libpq DSN, not the SQLAlchemy +asyncpg URL.
    return Config.DATABASE_URL.replace("+asyncpg", "")


def _on_notify(_conn, _pid, _channel, payload: str) -> None:
    try:
        data = json.loads(payload)
    except (ValueError, TypeError):
        return
    _frames.put_nowait(data)


async def _connected_members(room_id: str, candidates: list[str]) -> list[str]:
    """Which of this worker's connected users are members of the room."""
    # Imported here rather than at module scope: the model modules import route
    # modules' neighbours, and this module is imported by nearly all of them.
    from sqlalchemy import select

    from roundtable.models import async_session
    from roundtable.models.chat import RoomMember

    try:
        rid = uuid.UUID(room_id)
        ids = [uuid.UUID(u) for u in candidates]
    except (ValueError, AttributeError, TypeError):
        return []
    async with async_session() as db:
        rows = (
            await db.execute(
                select(RoomMember.user_id).where(
                    RoomMember.room_id == rid, RoomMember.user_id.in_(ids)
                )
            )
        ).scalars().all()
    return [str(u) for u in rows]


async def _dispatch(data: dict) -> None:
    event = data.get("event", {})
    room = data.get("room")
    if room is None:
        hub.deliver(data.get("recipients", []), event)
        return
    exclude = set(data.get("exclude") or ())
    candidates = [u for u in hub.user_ids() if u not in exclude]
    if not candidates:
        return  # nobody relevant connected to this worker — skip the lookup
    hub.deliver(await _connected_members(room, candidates), event)


async def _pump() -> None:
    while True:
        data = await _frames.get()
        try:
            await _dispatch(data)
        except Exception:  # pragma: no cover - keep the pump alive
            logger.exception("realtime dispatch failed")


async def start_listener() -> None:
    global _listener_conn, _pump_task
    _pump_task = asyncio.create_task(_pump())
    try:
        _listener_conn = await asyncpg.connect(_dsn())
        await _listener_conn.add_listener(_CHANNEL, _on_notify)
        logger.info("chat realtime listener connected")
    except Exception:  # pragma: no cover - startup best-effort
        logger.exception("chat realtime listener failed to start")


async def stop_listener() -> None:
    global _listener_conn, _pump_task
    if _pump_task is not None:
        _pump_task.cancel()
        _pump_task = None
    if _listener_conn is not None:
        try:
            await _listener_conn.close()
        finally:
            _listener_conn = None


def _size(obj) -> int:
    # The NOTIFY cap is on bytes, and message bodies are not ASCII-only.
    return len(json.dumps(obj).encode("utf-8"))


def fits(event: dict) -> bool:
    """Whether `event` fits a NOTIFY payload with room for the envelope."""
    return _size({"room": "0" * 36, "exclude": [], "event": event}) <= _MAX_PAYLOAD


def frame_or_refresh(room_id, event: dict) -> dict:
    """The event if it fits NOTIFY's cap, else a `room_refresh` nudge.

    The client answers a nudge by refetching the room, so a giant message still
    reaches everyone — over HTTP instead of inside the frame. The alternative
    was pg_notify raising AFTER the write committed: a 500 for a message that
    actually sent, and no delivery at all.
    """
    if fits(event):
        return event
    return {"type": "room_refresh", "room_id": str(room_id)}


async def _notify(db, payload: str) -> None:
    await db.execute(
        text("SELECT pg_notify(:chan, :payload)"), {"chan": _CHANNEL, "payload": payload}
    )


async def publish(db, recipients: list[str], event: dict) -> None:
    """Queue a realtime event for named users (or ["*"] for everyone connected);
    delivered to every worker when `db` commits.

    Recipient lists are chunked so the payload always fits under NOTIFY's cap.
    Room-wide frames should use publish_room(), which ships a room id instead
    of a member list.
    """
    base = _size({"recipients": [], "event": event})
    if base > _MAX_PAYLOAD:
        # A caller shipped an oversize event to a user-list publish. Dropping
        # the frame beats raising after the caller's work is committed — these
        # frames are nudges and previews, never the durable copy.
        logger.error(
            "realtime event too large for NOTIFY (%s bytes), dropped: %s",
            base, event.get("type"),
        )
        return
    chunk: list[str] = []
    size = base
    for uid in recipients:
        cost = _size(uid) + 1  # +1 for the list comma
        if chunk and size + cost > _MAX_PAYLOAD:
            await _notify(db, json.dumps({"recipients": chunk, "event": event}))
            chunk, size = [], base
        chunk.append(uid)
        size += cost
    if chunk:
        await _notify(db, json.dumps({"recipients": chunk, "event": event}))


async def publish_room(db, room_id, event: dict, exclude=()) -> None:
    """Queue a realtime event for every member of a room; delivered when `db`
    commits.

    Membership resolves on the listening side (one indexed SELECT per event per
    worker, scoped to that worker's connected users), so the payload never
    scales with room size. `exclude` drops users from delivery — typing and
    read frames skip their own sender.
    """
    payload = json.dumps(
        {"room": str(room_id), "exclude": [str(u) for u in exclude], "event": event}
    )
    if len(payload.encode("utf-8")) > _MAX_PAYLOAD:
        logger.error(
            "realtime room event too large for NOTIFY, dropped: %s", event.get("type")
        )
        return
    await _notify(db, payload)


def changed_message_frame(room_id, message: dict) -> dict:
    """The frame announcing that a message's body changed (an edit, or a link
    preview arriving), already passed through `frame_or_refresh`.

    A reply on a post goes out as `post_reply`, which a post's page upserts and
    a channel view ignores. As `message_edited` a channel view would insert it,
    since an edit to a message it has not loaded reads there as one it missed.
    """
    if message.get("thread_post_id"):
        event = {
            "type": "post_reply",
            "room_id": str(room_id),
            "post_id": message["thread_post_id"],
            "message": message,
        }
    else:
        event = {"type": "message_edited", "room_id": str(room_id), "message": message}
    return frame_or_refresh(room_id, event)
