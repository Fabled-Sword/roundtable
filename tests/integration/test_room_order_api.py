"""The order a community's channels sit in — `rooms.position`.

The order is invisible when it is wrong. A sidebar in creation order and a
sidebar in the order somebody dragged look identical to anyone who wasn't there
for the drag, so nothing about the rendered list can tell you the column is
being read. These tests assert it at both ends: the write rewrites positions,
and the room list a member fetches comes back in that order.

Weighted to the rules that have no visible symptom — a space's channels
numbering independently, DMs staying out of it, and an id from another space
being refused rather than quietly ignored.
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _order(client, room_ids):
    return await client.patch(
        "/api/admin/rooms/order", json={"room_ids": [str(r) for r in room_ids]}
    )


async def _standing_names(client):
    """The channel names from a member's own room list, in the order served."""
    res = await client.get("/api/chat/rooms")
    assert res.status_code == 200, await res.get_json()
    items = (await res.get_json())["items"]
    return [r["name"] for r in items if r["kind"] == "standing"]


@pytest.fixture
async def three_rooms(new_user, new_room, add_member, sign_in, client):
    """An admin in three main-space channels, created in name order."""
    admin = await new_user("Ada", is_admin=True)
    rooms = [await new_room(name) for name in ("alpha", "beta", "gamma")]
    for room in rooms:
        await add_member(room, admin)
    await sign_in(client, admin)
    return admin, rooms


async def test_rooms_start_in_creation_order(three_rooms, client):
    """The default is the order they were made, one position each."""
    assert await _standing_names(client) == ["alpha", "beta", "gamma"]


async def test_a_reorder_rewrites_positions_and_the_room_list_follows(three_rooms, client):
    """The whole point: what an admin drags is what every member then sees."""
    _, (alpha, beta, gamma) = three_rooms
    res = await _order(client, [gamma.id, alpha.id, beta.id])
    assert res.status_code == 200, await res.get_json()
    assert [r["position"] for r in (await res.get_json())["items"]] == [1, 2, 3]
    assert await _standing_names(client) == ["gamma", "alpha", "beta"]


async def test_the_order_is_the_same_for_everybody(three_rooms, new_user, add_member,
                                                   sign_in, other_client, client):
    """Not a preference. A member who did no dragging sees the dragger's order."""
    _, (alpha, beta, gamma) = three_rooms
    boris = await new_user("Boris")
    for room in (alpha, beta, gamma):
        await add_member(room, boris)
    await sign_in(other_client, boris)
    assert (await _order(client, [gamma.id, beta.id, alpha.id])).status_code == 200
    assert await _standing_names(other_client) == ["gamma", "beta", "alpha"]


async def test_a_new_channel_lands_at_the_end(three_rooms, new_room, add_member, client):
    """Never at the top. A new room pushing every other room down by one is the
    one thing a fixed order exists to prevent."""
    admin, _ = three_rooms
    late = await new_room("aardvark")
    await add_member(late, admin)
    assert await _standing_names(client) == ["alpha", "beta", "gamma", "aardvark"]


async def test_a_room_left_out_of_the_list_follows_the_named_ones(three_rooms, client):
    """The admin who was looking at the list when somebody else made a channel:
    their drag is still a coherent instruction about the rooms they could see."""
    _, (alpha, beta, gamma) = three_rooms
    res = await _order(client, [gamma.id, alpha.id])
    assert res.status_code == 200, await res.get_json()
    assert [r["name"] for r in (await res.get_json())["items"]] == ["gamma", "alpha", "beta"]


async def test_a_spaces_channels_number_among_themselves(new_group, new_room):
    """Ordering is WITHIN a space: `group_id` partitions the rooms, so a space's
    first channel is position 1 even though the main space already has three."""
    for name in ("alpha", "beta", "gamma"):
        await new_room(name)
    space = await new_group("The Homies")
    first = await new_room("general", group=space)
    second = await new_room("plans", group=space)
    assert (first.position, second.position) == (1, 2)


async def test_a_spaces_channel_cannot_be_reordered_from_the_admin_tab(
    three_rooms, new_group, new_room, client
):
    """Refused, not skipped. Accepting it here would let the community's admin
    tab silently rearrange a private space's sidebar."""
    _, (alpha, _, _) = three_rooms
    space = await new_group("The Homies")
    channel = await new_room("general", group=space)
    res = await _order(client, [channel.id, alpha.id])
    assert res.status_code == 404
    assert (await res.get_json())["error"] == "unknown_room"


async def test_a_dm_has_no_position_and_keeps_recency(
    three_rooms, new_user, client, other_client, sign_in
):
    """DMs are not places. They have no fixed home in a list, so they stay at 0
    and the one who just spoke is the one you want."""
    admin, _ = three_rooms
    boris = await new_user("Boris")
    await sign_in(other_client, boris)
    res = await other_client.post("/api/chat/rooms", json={"kind": "dm", "user_id": str(admin.id)})
    assert res.status_code == 201, await res.get_json()
    dm = await res.get_json()
    assert dm["position"] == 0
    # And a reorder of the community's channels leaves it alone.
    assert (await _order(client, [])).status_code == 200
    rooms = (await (await client.get("/api/chat/rooms")).get_json())["items"]
    assert [r["position"] for r in rooms if r["kind"] == "dm"] == [0]


async def test_reordering_is_refused_without_manage_rooms(three_rooms, new_user, sign_in,
                                                          other_client):
    _, (alpha, beta, gamma) = three_rooms
    boris = await new_user("Boris")
    await sign_in(other_client, boris)
    res = await _order(other_client, [gamma.id, beta.id, alpha.id])
    assert res.status_code == 403


async def test_an_unknown_room_id_is_refused(three_rooms, client):
    _, (alpha, _, _) = three_rooms
    res = await _order(client, [alpha.id, uuid.uuid4()])
    assert res.status_code == 404


async def test_a_malformed_payload_is_a_400(three_rooms, client):
    assert (await client.patch("/api/admin/rooms/order", json={})).status_code == 400
    res = await client.patch("/api/admin/rooms/order", json={"room_ids": ["not-a-uuid"]})
    assert res.status_code == 400
