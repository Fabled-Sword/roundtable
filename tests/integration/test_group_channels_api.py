"""A space's channels, managed from the space.

After 2924 the admin Rooms tab answers 404 for a space's channel, so this is the
only surface that reaches them — which makes these routes the whole capability
rather than a convenience. The weight here is on the two things that have no
visible symptom when they break: the order the space serves, and the fact that
neither this route nor admin's can touch the other's rooms.
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _channels(client, group_id):
    """The space's channel names, in the order its own page serves them."""
    res = await client.get(f"/api/groups/{group_id}")
    assert res.status_code == 200, await res.get_json()
    return [c["name"] for c in (await res.get_json())["channels"]]


async def _reorder(client, group_id, room_ids):
    return await client.patch(
        f"/api/groups/{group_id}/channels/order",
        json={"room_ids": [str(r) for r in room_ids]},
    )


@pytest.fixture
async def space(new_user, new_group, add_group_member, sign_in, client):
    """An owner with three channels, created in name order.

    Built through the real POST route rather than by hand, because what a
    created channel's `position` is happens to be the thing under test.
    """
    owner = await new_user("Odile")
    group = await new_group("The Homies")
    await add_group_member(group, owner, role="owner")
    await sign_in(client, owner)
    ids = []
    for name in ("alpha", "beta", "gamma"):
        res = await client.post(f"/api/groups/{group.id}/channels", json={"name": name})
        assert res.status_code == 201, await res.get_json()
        ids.append((await res.get_json())["id"])
    return owner, group, ids


async def test_a_new_channel_lands_at_the_end_with_its_own_position(space, client):
    """Each space numbers its channels from 1 — a space's third channel is
    position 3 even if the community has forty rooms."""
    _, group, _ = space
    res = await client.get(f"/api/groups/{group.id}")
    assert [c["position"] for c in (await res.get_json())["channels"]] == [1, 2, 3]


async def test_the_space_serves_its_channels_in_position_order(space, client):
    _, group, (alpha, beta, gamma) = space
    res = await _reorder(client, group.id, [gamma, alpha, beta])
    assert res.status_code == 200, await res.get_json()
    assert [c["position"] for c in (await res.get_json())["items"]] == [1, 2, 3]
    assert await _channels(client, group.id) == ["gamma", "alpha", "beta"]


async def test_the_rail_and_the_space_page_agree(space, client):
    """The sidebar sorts by the same column. If these two ever disagreed, the
    owner would be arranging a list nobody else is looking at."""
    _, group, (alpha, beta, gamma) = space
    assert (await _reorder(client, group.id, [gamma, beta, alpha])).status_code == 200
    res = await client.get("/api/chat/rooms")
    rail = [r["name"] for r in (await res.get_json())["items"] if r.get("group_id") == str(group.id)]
    assert rail == ["gamma", "beta", "alpha"]


async def test_the_order_is_the_same_for_every_member(space, new_user, add_group_member,
                                                      sign_in, other_client, client):
    """Not a per-person preference — one arrangement the space shares."""
    _, group, (alpha, beta, gamma) = space
    assert (await _reorder(client, group.id, [beta, gamma, alpha])).status_code == 200
    member = await new_user("Mira")
    await add_group_member(group, member)
    await sign_in(other_client, member)
    assert await _channels(other_client, group.id) == ["beta", "gamma", "alpha"]


async def test_channels_left_out_of_the_list_keep_their_order_and_follow(space, client):
    """For the owner who was looking at the list when somebody else added a
    channel: their drag is still a coherent instruction about what they saw."""
    _, group, (alpha, beta, gamma) = space
    res = await _reorder(client, group.id, [gamma])
    assert res.status_code == 200, await res.get_json()
    assert await _channels(client, group.id) == ["gamma", "alpha", "beta"]


async def test_a_member_who_is_not_the_owner_cannot_rearrange(space, new_user,
                                                              add_group_member, sign_in,
                                                              other_client):
    _, group, (alpha, beta, gamma) = space
    member = await new_user("Mira")
    await add_group_member(group, member)
    await sign_in(other_client, member)
    res = await _reorder(other_client, group.id, [gamma, beta, alpha])
    assert res.status_code == 403


async def test_a_stranger_cannot_rearrange(space, new_user, sign_in, other_client):
    _, group, (alpha, beta, gamma) = space
    await sign_in(other_client, await new_user("Nobody"))
    assert (await _reorder(other_client, group.id, [gamma, beta, alpha])).status_code == 403


async def test_an_instance_admin_is_not_a_space_owner(space, new_user, sign_in,
                                                      other_client):
    """Deliberate, and the open half of 2920: an admin cannot rearrange somebody
    else's space any more than they can rename it. If that ever changes it
    should change for the whole space surface at once, not for channels alone.
    """
    _, group, (alpha, beta, gamma) = space
    admin = await new_user("Ada", is_admin=True)
    await sign_in(other_client, admin)
    assert (await _reorder(other_client, group.id, [gamma, beta, alpha])).status_code == 403


async def test_a_channel_from_another_space_is_refused_not_skipped(space, new_user,
                                                                   new_group,
                                                                   add_group_member, client):
    """Answering 200 with an order the caller did not ask for is worse than
    refusing: they cannot tell the two apart."""
    owner, group, (alpha, beta, gamma) = space
    other = await new_group("Elsewhere")
    await add_group_member(other, owner, role="owner")
    res = await client.post(f"/api/groups/{other.id}/channels", json={"name": "intruder"})
    intruder = (await res.get_json())["id"]
    assert (await _reorder(client, group.id, [gamma, intruder])).status_code == 404
    # And nothing moved.
    assert await _channels(client, group.id) == ["alpha", "beta", "gamma"]


async def test_a_main_space_room_cannot_be_dragged_into_a_space(space, new_room, client):
    """The mirror of admin's rule. Neither route can reach the other's rooms,
    which is what keeps the two kinds of room distinct."""
    _, group, (alpha, _, _) = space
    community = await new_room("lobby")
    assert (await _reorder(client, group.id, [alpha, community.id])).status_code == 404


async def test_a_malformed_id_is_a_bad_request_not_a_miss(space, client):
    _, group, _ = space
    res = await client.patch(
        f"/api/groups/{group.id}/channels/order", json={"room_ids": ["not-a-uuid"]}
    )
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_room_id"


async def test_the_list_itself_is_required(space, client):
    _, group, _ = space
    res = await client.patch(f"/api/groups/{group.id}/channels/order", json={})
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "room_ids_required"


async def test_an_unknown_space_is_a_miss(space, client):
    _, _, (alpha, _, _) = space
    assert (await _reorder(client, uuid.uuid4(), [alpha])).status_code == 404


async def test_renaming_leaves_the_order_alone(space, client):
    """Rename and order are independent — a renamed channel does not jump."""
    _, group, (alpha, beta, gamma) = space
    assert (await _reorder(client, group.id, [gamma, alpha, beta])).status_code == 200
    res = await client.patch(f"/api/groups/channels/{alpha}", json={"name": "zulu"})
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["position"] == 2
    assert await _channels(client, group.id) == ["gamma", "zulu", "beta"]


async def test_deleting_a_channel_leaves_a_gap_the_next_drag_closes(space, client):
    """Positions are not renumbered on delete, and do not need to be — they only
    ever have to sort. The next arrangement makes them contiguous again."""
    _, group, (alpha, beta, gamma) = space
    assert (await client.delete(f"/api/groups/channels/{beta}")).status_code == 200
    assert await _channels(client, group.id) == ["alpha", "gamma"]
    assert (await _reorder(client, group.id, [gamma, alpha])).status_code == 200
    res = await client.get(f"/api/groups/{group.id}")
    assert [c["position"] for c in (await res.get_json())["channels"]] == [1, 2]


async def test_the_last_channel_cannot_be_deleted(space, client):
    """With none there is nowhere to talk, and "empty space" is a state nothing
    else in the product knows how to render."""
    _, group, (alpha, beta, gamma) = space
    assert (await client.delete(f"/api/groups/channels/{beta}")).status_code == 200
    assert (await client.delete(f"/api/groups/channels/{gamma}")).status_code == 200
    res = await client.delete(f"/api/groups/channels/{alpha}")
    assert res.status_code == 409
    assert (await res.get_json())["error"] == "last_channel"
