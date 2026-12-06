import asyncio
import json
import uuid

from quart import Blueprint, websocket
from sqlalchemy import select

from roundtable.auth.capabilities import has_capability
from roundtable.auth.sessions import current_session_id, current_user_id
from roundtable.chat.realtime import Connection, hub, publish_room
from roundtable.chat.presence import mark_looking
from roundtable.chat import viewing
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.chat import RoomMember
from roundtable.models.user import User
from roundtable.voice import signaling

chat_ws_bp = Blueprint("chat_ws", __name__)


async def _drain(conn: Connection, ws, handler: asyncio.Task) -> None:
    try:
        while True:
            event = await conn.queue.get()
            if event is None:
                # The session this socket was opened under has been ended.
                # Cancelling the handler runs its cleanup, as a disconnect does.
                await ws.close(4001)
                handler.cancel()
                return
            await ws.send(json.dumps(event))
    except asyncio.CancelledError:
        pass


async def _room_member_ids(db, room_id) -> list[str]:
    rows = (
        await db.execute(
            select(RoomMember.user_id).where(RoomMember.room_id == room_id)
        )
    ).scalars().all()
    return [str(m) for m in rows]


async def _user_identity(db, user_id) -> dict:
    """Display identity (id/name/handle/avatarPath) for the presence roster.

    Read from the DB rather than trusted from the client: the presence bar is
    shown to room members who never see this user's peer-to-peer SDP, so the
    label must be authoritative, not self-asserted. That matters twice over for
    the handle — it is the address a client opens a profile at, and a peer that
    could assert one could send a viewer to somebody else's page.
    """
    row = (
        await db.execute(
            select(User.display_name, User.handle, User.avatar_path).where(
                User.id == user_id
            )
        )
    ).first()
    name, handle, avatar = (row[0], row[1], row[2]) if row else ("", "", None)
    return {"id": str(user_id), "name": name, "handle": handle, "avatarPath": avatar}


async def _can_moderate_voice(db, room_id, user_id) -> bool:
    """Who may kick / force-mute in a room's call.

    Same gate as chat pin/delete (chat.routes._can_moderate): a site content
    moderator (capability), or this room's own admin. Checked server-side at the
    relay — the only choke point under a P2P mesh — so a crafted client can't
    moderate by skipping a hidden button.
    """
    if await has_capability(db, user_id, "moderate_content"):
        return True
    role = (
        await db.execute(
            select(RoomMember.role).where(
                RoomMember.room_id == room_id, RoomMember.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    return role == "admin"


async def _handle_typing(user_id, msg) -> None:
    try:
        room_id = uuid.UUID(str(msg.get("room_id")))
    except (ValueError, AttributeError, TypeError):
        return
    async with async_session() as db:
        # One membership row, not the whole roster: the member list stays
        # server-side now — publish_room resolves it on the listening end.
        mine = await db.scalar(
            select(RoomMember.user_id).where(
                RoomMember.room_id == room_id, RoomMember.user_id == user_id
            )
        )
        if mine is None:
            return
        await publish_room(
            db,
            room_id,
            {"type": "typing", "room_id": str(room_id), "user_id": str(user_id)},
            exclude=[str(user_id)],
        )
        await db.commit()


def _to_peer(user_id: str, event: dict) -> None:
    """Hand a signaling event to one user's local socket(s) via the hub.

    Signaling goes through the hub directly, not publish()/pg_notify: SDP offers
    routinely exceed NOTIFY's 8000-byte payload cap, and the participant
    registry is single-worker anyway, so there is nothing to fan out across.
    """
    hub.deliver([user_id], event)


def _broadcast_presence(room_id: str, member_ids: list[str]) -> None:
    """Push the current call roster to every room member.

    This is what lets a member who is NOT in the call see that one is live (and
    who's in it) — the in-call handshake events only reach participants. An empty
    roster means the call just emptied, so listeners hide the bar. Delivered via
    the hub directly (not pg_notify): the participant registry is single-worker,
    so there is nothing to fan out across, same as the signaling relay.
    """
    event = {"type": "voice-presence", "room_id": room_id, "participants": signaling.roster(room_id)}
    hub.deliver(member_ids, event)


async def _voice_join(user_id: str, msg, joined_voice: set[str]) -> None:
    """Add the caller to a room's mesh and wire up the handshake.

    Gating lives here: voice must be enabled and the caller must be a member of
    the room. Because this is the only door into the in-memory participant set,
    gating it gates every later relay — a crafted client cannot signal into a
    room it never legitimately joined.
    """
    try:
        room_id = uuid.UUID(str(msg.get("room_id")))
    except (ValueError, AttributeError, TypeError):
        return
    rid, uid = str(room_id), str(user_id)
    async with async_session() as db:
        settings = await get_settings(db)
        if not settings.voice_enabled:
            _to_peer(uid, {"type": "voice-error", "room_id": rid, "error": "voice_disabled"})
            return
        member_ids = await _room_member_ids(db, room_id)
        if uid not in member_ids:
            _to_peer(uid, {"type": "voice-error", "room_id": rid, "error": "not_a_member"})
            return
        identity = await _user_identity(db, user_id)
    existing = signaling.join(rid, uid, identity)
    joined_voice.add(rid)
    # The newcomer learns whom to call (it initiates the offers)...
    _to_peer(uid, {"type": "voice-peers", "room_id": rid, "peers": existing})
    # A share already in progress is state a newcomer cannot learn from the
    # peers themselves — it predates their connection to any of them.
    if signaling.sharing(rid) is not None:
        _to_peer(uid, {
            "type": "voice-share",
            "room_id": rid,
            "user_id": signaling.sharing(rid),
            "stream_id": signaling.share_stream(rid),
            "max_viewers": settings.screenshare_max_viewers,
        })
    # ...and everyone already in the call learns to expect that newcomer's offer.
    for peer in existing:
        _to_peer(peer, {"type": "voice-peer-joined", "room_id": rid, "user_id": uid})
    # ...and the whole room (in-call or not) gets the refreshed roster.
    _broadcast_presence(rid, member_ids)


async def _voice_share(user_id: str, msg, start: bool) -> None:
    """Claim or release a room's screen share.

    **The server owns this, not the clients.** One share at a time per room,
    because two presenters each pay the full uplink cost while the audience
    picks a window — the expensive way to have a worse call. And the room needs
    a single answer to "is anyone sharing", which peers gossiping among
    themselves cannot provide to somebody who just joined.
    """
    rid = str(msg.get("room_id") or "")
    uid = str(user_id)
    if not signaling.is_participant(rid, uid):
        return
    async with async_session() as db:
        settings = await get_settings(db)
        if start and not (settings.voice_enabled and settings.screenshare_enabled):
            _to_peer(uid, {"type": "voice-error", "room_id": rid, "error": "screenshare_disabled"})
            return
    ok = (
        signaling.start_share(rid, uid, str(msg.get("stream_id") or "") or None)
        if start
        else signaling.stop_share(rid, uid)
    )
    if not ok:
        # Only reachable on start, and only when somebody else holds it.
        _to_peer(uid, {"type": "voice-error", "room_id": rid, "error": "already_sharing"})
        return
    for peer in signaling.participants(rid):
        _to_peer(peer, {
            "type": "voice-share",
            "room_id": rid,
            "user_id": uid if start else None,
            # Which stream is the screen. Without it a receiver cannot tell a
            # shared screen from the same person's camera, and one overwrites
            # the other.
            "stream_id": signaling.share_stream(rid) if start else None,
            "max_viewers": settings.screenshare_max_viewers,
        })


async def _voice_watch(user_id: str, msg, start: bool) -> None:
    """Ask to watch the share, or stop watching.

    The refusal is the whole point of this round trip. In a mesh the presenter
    uploads once PER VIEWER, so an audience that grows without limit is a
    presenter whose connection collapses — and they would experience that as the
    app breaking rather than as a decision anyone made. Being told "three people
    are already watching" is a worse answer that is honest.
    """
    rid = str(msg.get("room_id") or "")
    uid = str(user_id)
    sharer = signaling.sharing(rid)
    if sharer is None or not signaling.is_participant(rid, uid) or sharer == uid:
        return
    if not start:
        signaling.remove_viewer(rid, uid)
        _to_peer(sharer, {"type": "voice-unwatch", "room_id": rid, "user_id": uid})
        return
    async with async_session() as db:
        limit = (await get_settings(db)).screenshare_max_viewers
    if not signaling.add_viewer(rid, uid, limit):
        _to_peer(uid, {
            "type": "voice-error", "room_id": rid, "error": "share_full", "limit": limit,
        })
        return
    # The SHARER is told to add a track for this viewer — they are the one with
    # the media, so the offer originates there, matching how a newcomer to the
    # call is dialled by whoever was already present.
    _to_peer(sharer, {"type": "voice-watch", "room_id": rid, "user_id": uid})


async def _voice_drop_viewer(user_id: str, msg) -> None:
    """The sharer evicts somebody who is watching.

    Theirs to decide, not a moderator's: the audience is a cost paid by the
    presenter's own connection, so the person paying it is the one who gets to
    say who is on it. The evicted viewer is told plainly rather than having the
    picture simply stop — a stream that dies without explanation reads as a
    fault, and this one is a choice somebody made.
    """
    rid = str(msg.get("room_id") or "")
    target = str(msg.get("user_id") or "")
    uid = str(user_id)
    if signaling.sharing(rid) != uid or not target:
        return
    signaling.remove_viewer(rid, target)
    _to_peer(uid, {"type": "voice-unwatch", "room_id": rid, "user_id": target})
    _to_peer(target, {"type": "voice-dropped", "room_id": rid})


def _depart(room_id: str, user_id: str) -> bool:
    """Take `user_id` out of the call and tell whoever its departure changes.

    Every way out goes through here — the leave button, a dropped socket, a
    kick — because each ends what the person was doing in the call. A share
    they held ends for the whole room, which hears so; otherwise every client
    keeps showing a presenter who is gone. A share they were watching loses a
    viewer, and the sharer hears so and stops sending to a closing connection.
    Read before `leave`, which forgets both.
    """
    sharer = signaling.sharing(room_id)
    watching = sharer is not None and sharer != user_id and user_id in signaling.viewers(room_id)
    if not signaling.leave(room_id, user_id):
        return False
    if sharer == user_id:
        for peer in signaling.participants(room_id):
            _to_peer(peer, {"type": "voice-share", "room_id": room_id, "user_id": None, "stream_id": None})
    elif watching:
        _to_peer(sharer, {"type": "voice-unwatch", "room_id": room_id, "user_id": user_id})
    return True


async def _voice_leave(user_id: str, room_id: str, joined_voice: set[str]) -> None:
    joined_voice.discard(room_id)
    if not _depart(room_id, str(user_id)):
        return
    for peer in signaling.participants(room_id):
        _to_peer(peer, {"type": "voice-peer-left", "room_id": room_id, "user_id": str(user_id)})
    # Refresh the room's presence so non-call members see the lower count (or the
    # bar disappear when the last person leaves and the roster is empty).
    try:
        rid = uuid.UUID(room_id)
    except (ValueError, AttributeError, TypeError):
        return
    async with async_session() as db:
        member_ids = await _room_member_ids(db, rid)
    _broadcast_presence(room_id, member_ids)


def _voice_signal(user_id: str, msg) -> None:
    """Relay one opaque SDP/ICE blob to a single target peer in the same room.

    Both sender and target must be current participants; the server never parses
    `data` — it only checks routing rights.
    """
    rid = str(msg.get("room_id") or "")
    target = str(msg.get("target") or "")
    data = msg.get("data")
    uid = str(user_id)
    if not rid or not target or data is None:
        return
    if not signaling.is_participant(rid, uid) or not signaling.is_participant(rid, target):
        return
    _to_peer(target, {"type": "voice-signal", "room_id": rid, "from": uid, "data": data})


async def _voice_kick(user_id, msg) -> None:
    """A moderator drops a target from the call. The hard, server-enforced action.

    The server removes the target from the registry first, so any later signal it
    sends is rejected by _voice_signal's is_participant check — it cannot re-dial
    the mesh. Remaining peers are told `voice-peer-left` and tear down their
    RTCPeerConnections to it (media is browser-to-browser, so this is what
    actually stops the audio). The target is told `voice-kicked` so its own client
    leaves cleanly, but that notice is courtesy, not the enforcement.
    """
    try:
        room_id = uuid.UUID(str(msg.get("room_id")))
    except (ValueError, AttributeError, TypeError):
        return
    rid, uid = str(room_id), str(user_id)
    target = str(msg.get("target") or "")
    if not target or target == uid:
        return  # no self-kick — that's a leave
    if not signaling.is_participant(rid, target):
        return
    async with async_session() as db:
        if not await _can_moderate_voice(db, room_id, user_id):
            _to_peer(uid, {"type": "voice-error", "room_id": rid, "error": "forbidden"})
            return
        member_ids = await _room_member_ids(db, room_id)
    _depart(rid, target)
    _to_peer(target, {"type": "voice-kicked", "room_id": rid, "by": uid})
    for peer in signaling.participants(rid):
        _to_peer(peer, {"type": "voice-peer-left", "room_id": rid, "user_id": target})
    _broadcast_presence(rid, member_ids)


async def _voice_force_mute(user_id, msg) -> None:
    """A moderator asks a target to mute. Client-honored, with kick as the fallback.

    A P2P mesh has no server-side media path, so the server cannot silence anyone
    — it can only tell the target's client to disable its track (which then
    propagates the muted flag to peers like a normal self-mute). A client that
    ignores this is dealt with by kick. Gating is still server-side: only a
    moderator can emit the request.
    """
    try:
        room_id = uuid.UUID(str(msg.get("room_id")))
    except (ValueError, AttributeError, TypeError):
        return
    rid, uid = str(room_id), str(user_id)
    target = str(msg.get("target") or "")
    if not target or target == uid:
        return
    if not signaling.is_participant(rid, target):
        return
    async with async_session() as db:
        if not await _can_moderate_voice(db, room_id, user_id):
            _to_peer(uid, {"type": "voice-error", "room_id": rid, "error": "forbidden"})
            return
    _to_peer(target, {"type": "voice-force-muted", "room_id": rid, "by": uid})


async def _voice_presence_sync(user_id) -> None:
    """Send the caller the roster of every room they're in that has a live call.

    Join/leave broadcasts only reach members who were connected when the change
    happened; this snapshot covers a call already in progress when the caller
    (re)connects, so the channel still shows it's live.
    """
    uid = str(user_id)
    async with async_session() as db:
        rows = (
            await db.execute(
                select(RoomMember.room_id).where(RoomMember.user_id == user_id)
            )
        ).scalars().all()
    for room_id in rows:
        rid = str(room_id)
        if signaling.participants(rid):
            _to_peer(uid, {"type": "voice-presence", "room_id": rid, "participants": signaling.roster(rid)})


async def _handle_client(user_id, raw: str, joined_voice: set[str]) -> None:
    try:
        msg = json.loads(raw)
    except (ValueError, TypeError):
        return
    mtype = msg.get("type")
    # Heartbeat. Only one from a client a person is looking at (`active`) is
    # presence and a visit — see chat/presence.py. A bare ping keeps nothing.
    if mtype == "ping":
        if msg.get("active") is True:
            async with async_session() as db:
                await mark_looking(db, user_id)
        return
    # Ephemeral typing pings; everything durable goes through REST endpoints.
    if mtype == "typing":
        await _handle_typing(user_id, msg)
        return
    # "I am looking at this room." Not persisted and not broadcast — the only
    # reader is the decision about whether something is worth interrupting
    # somebody over. See chat/viewing.py for why the client is the one that
    # knows this and why every wrong answer is meant to fall towards notifying.
    if mtype == "viewing":
        rid = msg.get("room_id")
        viewing.set_viewing(str(user_id), str(rid) if rid else None)
        return
    # Voice (P2P mesh) signaling — see voice/signaling.py.
    if mtype == "voice-join":
        await _voice_join(user_id, msg, joined_voice)
        return
    if mtype == "voice-leave":
        await _voice_leave(user_id, str(msg.get("room_id") or ""), joined_voice)
        return
    if mtype == "voice-signal":
        _voice_signal(user_id, msg)
        return
    if mtype == "voice-kick":
        await _voice_kick(user_id, msg)
        return
    if mtype == "voice-force-mute":
        await _voice_force_mute(user_id, msg)
        return
    if mtype == "voice-share" or mtype == "voice-unshare":
        await _voice_share(user_id, msg, start=mtype == "voice-share")
        return
    if mtype == "voice-drop-viewer":
        await _voice_drop_viewer(user_id, msg)
        return
    if mtype == "voice-watch" or mtype == "voice-unwatch":
        await _voice_watch(user_id, msg, start=mtype == "voice-watch")
        return
    if mtype == "voice-presence-sync":
        await _voice_presence_sync(user_id)
        return


@chat_ws_bp.websocket("/api/chat/ws")
async def chat_ws():
    user_id = current_user_id()
    if user_id is None:
        return  # unauthenticated → refuse the upgrade
    await websocket.accept()
    ws = websocket._get_current_object()
    conn = Connection(str(user_id), str(current_session_id()))
    hub.add(conn)
    sender = asyncio.create_task(_drain(conn, ws, asyncio.current_task()))
    # Voice rooms this socket joined — torn down if the socket drops mid-call.
    joined_voice: set[str] = set()
    # Connecting is not being here: a background app holds this socket too.
    # The client's first `active` ping is what announces the member online.
    try:
        while True:
            raw = await websocket.receive()
            await _handle_client(user_id, raw, joined_voice)
    finally:
        # A dropped socket leaves any calls it was in, notifying the peers.
        for rid in list(joined_voice):
            await _voice_leave(user_id, rid, joined_voice)
        # ...and is nobody's evidence that they are still looking at anything.
        # The failure this avoids is the silent one: a stale "they can see it"
        # swallowing a notification for a member who closed the tab an hour ago.
        viewing.clear(str(user_id))
        hub.remove(conn)
        sender.cancel()
