"""What a member is allowed to leave.

You leave the thing you joined, never a room that came with it. A DM and a room
somebody was named into by hand are things they were admitted to; a space's
channels and an everyone-room arrived as a consequence of something else, and
the way out of those is the notify level.

The two refusals are the point of the module. Both were reachable, and both are
destructive in a way that leaves no trace: nothing in the app re-adds anybody,
so leaving a room that came with something removed it permanently and no surface
in either client offered a way back. A test that only proved the 403 would miss
half of it — each refusal also asserts the membership survived.
"""
import pytest

from roundtable.models import async_session
from roundtable.models.chat import Room

pytestmark = pytest.mark.integration


async def _leave(client, room):
    return await client.delete(f"/api/chat/rooms/{room.id}/membership")


async def _room_ids(client) -> set[str]:
    res = await client.get("/api/chat/rooms")
    assert res.status_code == 200, await res.get_json()
    return {r["id"] for r in (await res.get_json())["items"]}


async def test_a_spaces_channel_cannot_be_left_on_its_own(
    new_user, new_group, new_room, add_member, add_group_member, sign_in, client
):
    """The one that was reachable. A channel comes with the space, so leaving it
    alone would drop somebody out of a room their membership still grants — and
    `_add_to_channels` only runs at group-join and at channel creation, so
    nothing would ever put them back."""
    ana = await new_user("Ana")
    space = await new_group("The Homies")
    channel = await new_room("general", group=space)
    await add_group_member(space, ana)
    await add_member(channel, ana)
    await sign_in(client, ana)

    res = await _leave(client, channel)
    assert res.status_code == 403
    body = await res.get_json()
    assert body["error"] == "channel_of_space"
    # The refusal names the space, because "you can't leave" without "here is
    # what you'd leave instead" is a dead end.
    assert body["group_name"] == "The Homies"
    assert str(channel.id) in await _room_ids(client)


async def test_an_everyone_room_cannot_be_left(
    new_user, new_room, add_member, sign_in, client
):
    """Already true before this change; asserted because the guard it depends on
    is about to be rewritten around an audience rather than a boolean."""
    ana = await new_user("Ana")
    room = await new_room("announcements")
    async with async_session() as db:
        (await db.get(Room, room.id)).auto_join = True
        await db.commit()
    await add_member(room, ana)
    await sign_in(client, ana)

    res = await _leave(client, room)
    assert res.status_code == 403
    assert (await res.get_json())["error"] == "mandatory_room"
    assert str(room.id) in await _room_ids(client)


async def test_a_room_you_were_named_into_can_still_be_left(pair, client):
    """Being named into something is being asked: someone named into a room by
    hand can leave it."""
    _, _, room = pair
    res = await _leave(client, room)
    assert res.status_code == 200
    assert str(room.id) not in await _room_ids(client)


async def test_a_dm_can_still_be_left(new_user, sign_in, client, other_client):
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    await sign_in(client, ana)
    await sign_in(other_client, boris)
    created = await client.post("/api/chat/rooms", json={"kind": "dm", "user_id": str(boris.id)})
    assert created.status_code == 201, await created.get_json()
    dm_id = (await created.get_json())["id"]

    res = await client.delete(f"/api/chat/rooms/{dm_id}/membership")
    assert res.status_code == 200
    assert dm_id not in await _room_ids(client)


async def test_leaving_a_room_you_are_not_in_is_still_refused(
    new_user, new_room, sign_in, client
):
    """The pre-existing guard, kept honest: the two new refusals sit ABOVE the
    membership lookup, so a non-member must not start getting a different answer
    depending on which kind of room they picked."""
    ana = await new_user("Ana")
    room = await new_room("general")
    await sign_in(client, ana)
    res = await _leave(client, room)
    assert res.status_code == 403
    assert (await res.get_json())["error"] == "not_a_member"
