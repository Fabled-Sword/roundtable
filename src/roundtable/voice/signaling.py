"""Voice (P2P WebRTC mesh) signaling — in-memory participant registry.

Voice media never touches the server: browsers connect peer-to-peer. The only
server role is *signaling* — relaying SDP offers/answers and ICE candidates so
peers can find each other, and tracking who is currently in each room's call so
a newcomer knows whom to dial. That relay rides the existing chat WebSocket and
its in-process Hub (see chat/ws.py); this module is just the per-room
participant bookkeeping.

The participant set lives in memory, which is correct under the app's
single-worker deployment — the same assumption the realtime hub documents. If
the deployment ever scales to multiple workers, this registry would split-brain
and would need to move behind a shared store; until then, one worker owns it.

Peer identity is the user id; we assume one active voice connection per user
(the client enforces one call at a time). On a worker restart the registry
resets and live calls simply re-handshake.
"""
from collections import defaultdict

# room_id (str) -> set of participant user_ids (str), each currently in the call.
_rooms: dict[str, set[str]] = defaultdict(set)
# room_id -> {user_id: {"id", "name", "handle", "avatarPath"}} — the display
# identity for each participant, so the server can broadcast a presence roster to
# room members who are NOT in the call (they have no peer-to-peer channel to learn
# names over). The handle rides along because a face in a roster is a route to a
# person, and both clients address a profile by handle rather than by id.
# Kept in lockstep with _rooms; the membership set above stays the source of truth
# for routing/glare, this is purely the label sidecar.
_identity: dict[str, dict[str, dict]] = defaultdict(dict)


# room_id -> the user_id currently sharing their screen there, if anyone.
# ONE at a time per room, and the server owns that fact rather than the clients
# agreeing among themselves: two people sharing at once is two presenters each
# paying the full uplink cost while the audience picks a window, which is the
# expensive way to have a worse call.
_sharing: dict[str, str] = {}
# room_id -> the media-stream id the sharer's screen track rides on.
#
# **Relayed, not guessed.** A camera and a shared screen are both "a video
# track" to a receiver, so without this the second one to arrive overwrites the
# first and one person cannot send both. The sharer is the only party that knows
# which of its streams is the screen, so it says so and the server passes it on.
_share_stream: dict[str, str] = {}
# room_id -> the ids watching that room's share. The cap lives here because it is
# about the SHARER's uplink — in a mesh they upload once per viewer — and the
# sharer's own client cannot be the judge of a limit that protects them.
_viewers: dict[str, set[str]] = defaultdict(set)


def sharing(room_id: str) -> str | None:
    """Who is sharing their screen in this room, or None."""
    return _sharing.get(room_id)


def viewers(room_id: str) -> set[str]:
    """Who is currently watching this room's share."""
    return _viewers.get(room_id, set())


def share_stream(room_id: str) -> str | None:
    """Which media stream carries this room's shared screen, if any."""
    return _share_stream.get(room_id)


def start_share(room_id: str, user_id: str, stream_id: str | None = None) -> bool:
    """Claim the room's screen share. False when somebody else already has it."""
    held = _sharing.get(room_id)
    if held is not None and held != user_id:
        return False
    _sharing[room_id] = user_id
    if stream_id:
        _share_stream[room_id] = stream_id
    return True


def stop_share(room_id: str, user_id: str) -> bool:
    """Release the share. False if this user wasn't the one sharing."""
    if _sharing.get(room_id) != user_id:
        return False
    _sharing.pop(room_id, None)
    _share_stream.pop(room_id, None)
    _viewers.pop(room_id, None)
    return True


def add_viewer(room_id: str, user_id: str, limit: int) -> bool:
    """Admit a viewer, or refuse when the sharer's uplink is already spoken for.

    Idempotent: somebody already watching is admitted again rather than counted
    twice, so a reconnect during a share doesn't consume a second slot and lock
    its own owner out.
    """
    watching = _viewers[room_id]
    if user_id in watching:
        return True
    if len(watching) >= limit:
        return False
    watching.add(user_id)
    return True


def remove_viewer(room_id: str, user_id: str) -> None:
    _viewers.get(room_id, set()).discard(user_id)


def participants(room_id: str) -> set[str]:
    """The user ids currently in `room_id`'s call (empty set if none)."""
    return _rooms.get(room_id, set())


def is_participant(room_id: str, user_id: str) -> bool:
    return user_id in _rooms.get(room_id, ())


def roster(room_id: str) -> list[dict]:
    """Display identities for everyone in `room_id`'s call (for presence UI).

    Falls back to a bare id for any participant whose identity wasn't recorded,
    so a roster entry always exists for a present user.
    """
    ids = _rooms.get(room_id, ())
    idents = _identity.get(room_id, {})
    return [
        idents.get(uid, {"id": uid, "name": "", "handle": "", "avatarPath": None})
        for uid in ids
    ]


def join(room_id: str, user_id: str, identity: dict | None = None) -> list[str]:
    """Add `user_id` to the call; return the peers already present (pre-join).

    The newcomer is the one that initiates offers to everyone already there,
    so the returned list is exactly whom it should call — and existing peers
    just wait for the newcomer's offer (no glare). `identity`
    (id/name/handle/avatarPath)
    feeds the presence roster; omit it to record membership only.
    """
    existing = [p for p in _rooms[room_id] if p != user_id]
    _rooms[room_id].add(user_id)
    if identity is not None:
        _identity[room_id][user_id] = identity
    return existing


def leave(room_id: str, user_id: str) -> bool:
    """Remove `user_id` from the call; return True if they were present."""
    bucket = _rooms.get(room_id)
    if not bucket or user_id not in bucket:
        return False
    bucket.discard(user_id)
    _identity.get(room_id, {}).pop(user_id, None)
    # Leaving the call ends whatever this person was doing in it. A share that
    # outlived its sharer would hold the room's one slot against everybody else.
    stop_share(room_id, user_id)
    remove_viewer(room_id, user_id)
    if not bucket:
        _rooms.pop(room_id, None)
        _identity.pop(room_id, None)
        _sharing.pop(room_id, None)
        _share_stream.pop(room_id, None)
        _viewers.pop(room_id, None)
    return True
