"""The admin Rooms tab is about the COMMUNITY's rooms.

`GET /api/admin/rooms` filtered on `kind == "standing"` and nothing else, so a
private space's `#general` sat in the list among the community's rooms, in an
identical row, with nothing saying which space it came from. The rail solved
exactly that ambiguity by carrying `group_name`; this path never got it.

Renaming the wrong one is a slip. **Delete removes every message in the room**,
and `manage_rooms` is a delegatable capability that `capabilities.py` keeps
deliberately separate from `approve_groups` — so this was a reach into private
spaces that nobody granted.

404 rather than 403 throughout, which is the same answer a DM already gets: the
subject of these routes is the community's rooms, and a space's channel is not
one of them.
"""
import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
async def space_channel(new_group, new_room):
    space = await new_group("The Homies")
    return await new_room("general", group=space)


async def _admin_room_ids(client) -> set[str]:
    res = await client.get("/api/admin/rooms")
    assert res.status_code == 200, await res.get_json()
    return {r["id"] for r in (await res.get_json())["items"]}


async def test_a_spaces_channel_is_absent_from_the_list(admin_client, new_room, space_channel, client):
    ours = await new_room("general")
    ids = await _admin_room_ids(client)
    assert str(ours.id) in ids
    assert str(space_channel.id) not in ids


async def test_renaming_a_spaces_channel_is_refused(admin_client, space_channel, client):
    res = await client.patch(f"/api/admin/rooms/{space_channel.id}", json={"name": "renamed"})
    assert res.status_code == 404


async def test_deleting_a_spaces_channel_is_refused_and_its_messages_survive(
    admin_client, new_user, add_member, sign_in, other_client, space_channel, client
):
    """The one that mattered. A 404 here is the difference between a mis-click
    and a private space losing its history."""
    ana = await new_user("Ana")
    await add_member(space_channel, ana)
    await sign_in(other_client, ana)
    sent = await other_client.post(
        f"/api/chat/rooms/{space_channel.id}/messages",
        json={"body_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "still here"}]},
        ]}},
    )
    assert sent.status_code == 201, await sent.get_json()

    assert (await client.delete(f"/api/admin/rooms/{space_channel.id}")).status_code == 404

    # The channel still reads, and so does what was said in it.
    res = await other_client.get(f"/api/chat/rooms/{space_channel.id}/messages")
    assert res.status_code == 200
    assert [m["body_html"] for m in (await res.get_json())["items"]]


async def test_editing_a_spaces_channel_membership_is_refused(
    admin_client, new_user, space_channel, client
):
    ana = await new_user("Ana")
    added = await client.post(
        f"/api/admin/rooms/{space_channel.id}/members", json={"user_id": str(ana.id)}
    )
    assert added.status_code == 404
    removed = await client.delete(f"/api/admin/rooms/{space_channel.id}/members/{ana.id}")
    assert removed.status_code == 404


async def test_a_spaces_channel_cannot_be_reordered_from_here(
    admin_client, new_room, space_channel, client
):
    """Already true since 2922, asserted here so the whole surface is covered by
    one module rather than by whichever step happened to add each route."""
    ours = await new_room("general")
    res = await client.patch(
        "/api/admin/rooms/order",
        json={"room_ids": [str(space_channel.id), str(ours.id)]},
    )
    assert res.status_code == 404


async def test_the_communitys_own_rooms_are_untouched(admin_client, new_room, client):
    """Every refusal above, with the room this tab is actually for."""
    ours = await new_room("general")
    assert (await client.patch(f"/api/admin/rooms/{ours.id}", json={"name": "renamed"})).status_code == 200
    assert (await client.delete(f"/api/admin/rooms/{ours.id}")).status_code == 200
    assert str(ours.id) not in await _admin_room_ids(client)
