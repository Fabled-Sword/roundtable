"""Voice mesh signaling registry — the pure participant bookkeeping.

The WebSocket relay and gating are integration-shaped (auth + DB + sockets), but
the registry that decides who-calls-whom is pure logic, so it's worth pinning:
the glare-avoidance contract (a newcomer is told exactly the peers already
present, and is never told about itself) is what keeps the mesh from
double-dialing.
"""
from roundtable.voice import signaling


def test_join_returns_existing_peers_excluding_self():
    room = "room-a"
    assert signaling.join(room, "u1") == []  # first in: nobody to call
    assert signaling.join(room, "u2") == ["u1"]  # u2 calls u1
    third = signaling.join(room, "u3")
    assert set(third) == {"u1", "u2"} and "u3" not in third
    signaling.leave(room, "u1")
    signaling.leave(room, "u2")
    signaling.leave(room, "u3")


def test_rejoin_is_idempotent_on_membership():
    room = "room-b"
    signaling.join(room, "u1")
    # Re-joining doesn't duplicate self into the peer list it hands back.
    assert signaling.join(room, "u1") == []
    assert signaling.participants(room) == {"u1"}
    signaling.leave(room, "u1")


def test_is_participant_and_leave_cleanup():
    room = "room-c"
    signaling.join(room, "u1")
    assert signaling.is_participant(room, "u1")
    assert not signaling.is_participant(room, "ghost")
    assert signaling.leave(room, "u1") is True
    assert signaling.leave(room, "u1") is False  # already gone
    # Empty rooms are dropped, not left as empty sets.
    assert signaling.participants(room) == set()
    assert room not in signaling._rooms


def test_leave_unknown_room_is_safe():
    assert signaling.leave("never-existed", "u1") is False


def test_roster_carries_identity_for_presence():
    room = "room-d"
    signaling.join(room, "u1", {"id": "u1", "name": "Ada", "handle": "ada", "avatarPath": "/a.png"})
    signaling.join(room, "u2", {"id": "u2", "name": "Bo", "handle": "bo", "avatarPath": None})
    by_id = {p["id"]: p for p in signaling.roster(room)}
    assert by_id["u1"]["name"] == "Ada" and by_id["u1"]["avatarPath"] == "/a.png"
    assert by_id["u2"]["name"] == "Bo" and by_id["u2"]["avatarPath"] is None
    # The handle is what a roster face is a route to — without it a client can
    # name somebody but cannot open them.
    assert by_id["u1"]["handle"] == "ada" and by_id["u2"]["handle"] == "bo"
    signaling.leave(room, "u1")
    signaling.leave(room, "u2")


def test_roster_falls_back_to_bare_id_without_identity():
    # join() without identity (membership-only) still yields a roster entry.
    room = "room-e"
    signaling.join(room, "u1")
    assert signaling.roster(room) == [
        {"id": "u1", "name": "", "handle": "", "avatarPath": None}
    ]
    signaling.leave(room, "u1")


def test_leave_clears_identity_and_empties_room():
    room = "room-f"
    signaling.join(room, "u1", {"id": "u1", "name": "Ada", "handle": "ada", "avatarPath": None})
    assert signaling.leave(room, "u1") is True
    assert signaling.roster(room) == []
    # Both the membership set and its identity sidecar are dropped, not emptied.
    assert room not in signaling._rooms
    assert room not in signaling._identity
