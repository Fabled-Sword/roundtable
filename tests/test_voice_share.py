"""One screen share per room, and a cap on who watches it.

Both rules exist for the same reason and it isn't politeness: in a mesh the
presenter uploads once PER VIEWER. Two simultaneous sharers is two people each
paying full cost while the audience picks a window, and an uncapped audience is
a presenter whose connection collapses — which they would experience as the app
breaking rather than as a limit anyone chose.

The registry is in-memory and per-worker (see the module note), so these are
pure state tests.
"""
import pytest

from roundtable.chat import ws
from roundtable.voice import signaling


@pytest.fixture(autouse=True)
def _empty_registry():
    """The registry is module state. Tests that left a room behind would hand
    the next one a call already in progress."""
    signaling._rooms.clear()
    signaling._identity.clear()
    signaling._sharing.clear()
    signaling._share_stream.clear()
    signaling._viewers.clear()
    yield


@pytest.fixture
def sent(monkeypatch):
    """The frames the server sends, instead of a socket."""
    frames = []
    monkeypatch.setattr(ws, "_to_peer", lambda uid, event: frames.append((uid, event)))
    return frames


def _call(room="r1", *members):
    for m in members:
        signaling.join(room, m)


def test_nobody_is_sharing_in_a_fresh_room():
    assert signaling.sharing("r1") is None


def test_the_first_claim_wins_and_the_second_is_refused():
    _call("r1", "ana", "boris")

    assert signaling.start_share("r1", "ana") is True
    assert signaling.start_share("r1", "boris") is False
    assert signaling.sharing("r1") == "ana"


def test_reclaiming_your_own_share_is_not_a_conflict():
    """A client re-announcing after a reconnect must not lock itself out."""
    _call("r1", "ana")
    signaling.start_share("r1", "ana")

    assert signaling.start_share("r1", "ana") is True


def test_only_the_sharer_can_stop_the_share():
    _call("r1", "ana", "boris")
    signaling.start_share("r1", "ana")

    assert signaling.stop_share("r1", "boris") is False
    assert signaling.sharing("r1") == "ana"
    assert signaling.stop_share("r1", "ana") is True
    assert signaling.sharing("r1") is None


def test_viewers_are_admitted_up_to_the_cap_and_then_refused():
    _call("r1", "ana")
    signaling.start_share("r1", "ana")

    assert signaling.add_viewer("r1", "boris", limit=2) is True
    assert signaling.add_viewer("r1", "cleo", limit=2) is True
    # The third would be a third upload from one domestic connection.
    assert signaling.add_viewer("r1", "dmitri", limit=2) is False
    assert signaling.viewers("r1") == {"boris", "cleo"}


def test_an_existing_viewer_does_not_consume_a_second_slot():
    """A reconnect during a share must not lock its own owner out."""
    _call("r1", "ana")
    signaling.start_share("r1", "ana")
    signaling.add_viewer("r1", "boris", limit=1)

    assert signaling.add_viewer("r1", "boris", limit=1) is True
    assert signaling.viewers("r1") == {"boris"}


def test_leaving_frees_the_slot_you_were_using():
    _call("r1", "ana")
    signaling.start_share("r1", "ana")
    signaling.add_viewer("r1", "boris", limit=1)
    signaling.remove_viewer("r1", "boris")

    assert signaling.add_viewer("r1", "cleo", limit=1) is True


def test_a_sharer_leaving_the_call_ends_the_share():
    """A share that outlived its sharer would hold the room's one slot against
    everybody else."""
    _call("r1", "ana", "boris")
    signaling.start_share("r1", "ana")
    signaling.add_viewer("r1", "boris", limit=3)

    signaling.leave("r1", "ana")

    assert signaling.sharing("r1") is None
    assert signaling.viewers("r1") == set()
    assert signaling.start_share("r1", "boris") is True


def test_a_sharer_leaving_tells_everyone_left_that_the_share_ended(sent):
    # Departure is often not the leaver's client speaking (a dropped socket, a
    # kick), so the server has to say it, or every client keeps showing a
    # presenter who is gone.
    _call("r1", "ana", "boris", "cleo")
    signaling.start_share("r1", "ana", "screen-1")

    ws._depart("r1", "ana")

    ended = {uid for uid, e in sent if e["type"] == "voice-share" and e["user_id"] is None}
    assert ended == {"boris", "cleo"}


def test_a_viewer_leaving_tells_the_sharer_to_stop_sending(sent):
    _call("r1", "ana", "boris")
    signaling.start_share("r1", "ana")
    signaling.add_viewer("r1", "boris", limit=3)

    ws._depart("r1", "boris")

    assert ("ana", {"type": "voice-unwatch", "room_id": "r1", "user_id": "boris"}) in sent
    assert not any(e["type"] == "voice-share" for _, e in sent)


def test_a_viewer_leaving_the_call_stops_watching():
    _call("r1", "ana", "boris")
    signaling.start_share("r1", "ana")
    signaling.add_viewer("r1", "boris", limit=1)

    signaling.leave("r1", "boris")

    assert signaling.viewers("r1") == set()


def test_the_last_person_leaving_takes_the_room_with_them():
    _call("r1", "ana")
    signaling.start_share("r1", "ana")

    signaling.leave("r1", "ana")

    assert signaling.participants("r1") == set()
    assert signaling.sharing("r1") is None


def test_rooms_do_not_share_a_presenter():
    _call("r1", "ana")
    _call("r2", "ana")

    signaling.start_share("r1", "ana")

    assert signaling.sharing("r1") == "ana"
    assert signaling.sharing("r2") is None
