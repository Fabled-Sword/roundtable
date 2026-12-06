"""A space can change hands.

Before this, a space had one owner forever. `leave_group` refuses an owner —
*"the owner can't orphan the group; they delete it instead"* — and
`remove_member` refuses to remove one, so the only exit was DELETE, which takes
every message and post with it. A suspended owner froze their space permanently:
nobody could rename it, manage its channels, or close it.

Weighted toward the two things with no visible symptom: that room-admin travels
with ownership (an owner removed for cause keeping pin rights in every channel
they made would look exactly like a successful transfer), and that widening
`_can_see` for admins opened the space's PAGE and not the space.
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _transfer(client, group_id, user_id):
    return await client.post(f"/api/groups/{group_id}/owner", json={"user_id": str(user_id)})


async def _roles(client, group_id) -> dict:
    """{display_name: group_role} as the space's own page reports it."""
    res = await client.get(f"/api/groups/{group_id}")
    assert res.status_code == 200, await res.get_json()
    return {m["display_name"]: m["group_role"] for m in (await res.get_json())["members"]}


async def _kinds(client) -> list[str]:
    res = await client.get("/api/notifications")
    assert res.status_code == 200, await res.get_json()
    return [n["kind"] for n in (await res.get_json())["items"]]


@pytest.fixture
async def space(new_user, new_group, add_group_member, sign_in, client, other_client):
    """Odile owns a private space; Mira is in it. Odile is `client`."""
    odile = await new_user("Odile")
    mira = await new_user("Mira")
    group = await new_group("The Homies")
    await add_group_member(group, odile, role="owner")
    await add_group_member(group, mira)
    await sign_in(client, odile)
    await sign_in(other_client, mira)
    return odile, mira, group


async def test_an_owner_can_hand_the_space_on(space, client):
    """Succession. The point is that it is not a delete."""
    odile, mira, group = space
    res = await _transfer(client, group.id, mira.id)
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["owner_id"] == str(mira.id)
    assert await _roles(client, group.id) == {"Odile": "member", "Mira": "owner"}


async def test_the_new_owner_can_actually_own_it(space, client, other_client):
    """A role string nobody honours is not a transfer."""
    odile, mira, group = space
    assert (await _transfer(client, group.id, mira.id)).status_code == 200
    assert (
        await other_client.patch(f"/api/groups/{group.id}", json={"name": "Mira's Place"})
    ).status_code == 200
    # And the old owner is an ordinary member now.
    assert (
        await client.patch(f"/api/groups/{group.id}", json={"name": "Back Please"})
    ).status_code == 403


async def test_room_admin_travels_with_ownership(space, client, other_client, doc):
    """The case this route exists for: an owner removed FOR CAUSE must not keep
    pin rights in every channel they created. Pinning is the observable end of
    `RoomMember.role`, so it is what gets asserted."""
    odile, mira, group = space
    res = await client.post(f"/api/groups/{group.id}/channels", json={"name": "general"})
    assert res.status_code == 201, await res.get_json()
    room_id = (await res.get_json())["id"]
    said = await client.post(f"/api/chat/rooms/{room_id}/messages", json={"body_json": doc("hi")})
    message_id = (await said.get_json())["id"]

    assert (await _transfer(client, group.id, mira.id)).status_code == 200

    # Mira can pin now...
    assert (
        await other_client.post(
            f"/api/chat/messages/{message_id}/pin", json={"pinned": True}
        )
    ).status_code == 200
    # ...and Odile cannot take it back down.
    assert (
        await client.post(f"/api/chat/messages/{message_id}/pin", json={"pinned": False})
    ).status_code == 403


async def test_a_member_who_is_not_the_owner_cannot_transfer(space, other_client):
    odile, mira, group = space
    assert (await _transfer(other_client, group.id, mira.id)).status_code == 403


async def test_a_stranger_cannot_transfer(space, new_user, sign_in, other_client):
    odile, mira, group = space
    await sign_in(other_client, await new_user("Nobody"))
    assert (await _transfer(other_client, group.id, mira.id)).status_code == 403


async def test_an_instance_admin_can_unstick_a_space(space, new_user, sign_in, other_client):
    """The whole reason for the admin arm: Odile is suspended or gone, and the
    space is otherwise frozen forever."""
    odile, mira, group = space
    await sign_in(other_client, await new_user("Ada", is_admin=True))
    assert (await _transfer(other_client, group.id, mira.id)).status_code == 200
    assert (await _roles(other_client, group.id))["Mira"] == "owner"


async def test_the_new_owner_must_already_be_a_member(space, new_user, client):
    """Not "add them and promote them": being made owner of a space you never
    joined is an event that should start with an invitation."""
    odile, mira, group = space
    outsider = await new_user("Nobody")
    res = await _transfer(client, group.id, outsider.id)
    assert res.status_code == 404
    assert (await res.get_json())["error"] == "not_a_member"


async def test_an_admin_cannot_appoint_themselves_into_a_private_space(
    space, new_user, sign_in, other_client
):
    """The deliberate limit, asserted so it is a decision rather than an
    oversight. Transferring between members moves a power already inside the
    space; appointing an outsider would hand somebody reach into private
    content, which is a different decision nobody has asked for."""
    odile, mira, group = space
    ada = await new_user("Ada", is_admin=True)
    await sign_in(other_client, ada)
    assert (await _transfer(other_client, group.id, ada.id)).status_code == 404


async def test_transferring_to_the_current_owner_is_refused(space, client):
    odile, mira, group = space
    res = await _transfer(client, group.id, odile.id)
    assert res.status_code == 409
    assert (await res.get_json())["error"] == "already_owner"


async def test_the_target_is_required(space, client):
    odile, mira, group = space
    res = await client.post(f"/api/groups/{group.id}/owner", json={})
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "user_id_required"


async def test_an_unknown_space_is_a_miss(space, client):
    odile, mira, group = space
    assert (await _transfer(client, uuid.uuid4(), mira.id)).status_code == 404


async def test_the_new_owner_is_told(space, client, other_client):
    odile, mira, group = space
    assert (await _transfer(client, group.id, mira.id)).status_code == 200
    assert "group_owner_granted" in await _kinds(other_client)


async def test_handing_your_own_space_on_does_not_notify_you_about_it(space, client, other_client):
    """A notification telling you what you just did is noise."""
    odile, mira, group = space
    assert (await _transfer(client, group.id, mira.id)).status_code == 200
    assert "group_owner_revoked" not in await _kinds(client)


async def test_an_admin_moving_a_space_tells_the_owner_it_moved(
    space, new_user, sign_in, client, other_client
):
    """Having your space taken should not be silent."""
    odile, mira, group = space
    admin_client = other_client
    await sign_in(admin_client, await new_user("Ada", is_admin=True))
    assert (await _transfer(admin_client, group.id, mira.id)).status_code == 200
    assert "group_owner_revoked" in await _kinds(client)


async def test_an_admin_can_open_a_private_space_they_are_not_in(
    space, new_user, sign_in, other_client
):
    """The surface the transfer is called from — without this the admin arm has
    no way to be reached."""
    odile, mira, group = space
    await sign_in(other_client, await new_user("Ada", is_admin=True))
    res = await other_client.get(f"/api/groups/{group.id}")
    assert res.status_code == 200
    body = await res.get_json()
    assert {m["display_name"] for m in body["members"]} == {"Odile", "Mira"}
    # Identity and membership, not access: `channels` is still members-only, so
    # this opened the space's PAGE and not the space.
    assert body["channels"] == []
    assert body["role"] is None


async def test_an_ordinary_stranger_still_cannot_see_a_private_space(
    space, new_user, sign_in, other_client
):
    odile, mira, group = space
    await sign_in(other_client, await new_user("Nobody"))
    assert (await other_client.get(f"/api/groups/{group.id}")).status_code == 403


async def test_being_an_admin_is_not_a_way_into_a_space(space, new_user, sign_in, other_client):
    """Seeing the page is not joining. `join_group` never consults is_admin."""
    odile, mira, group = space
    await sign_in(other_client, await new_user("Ada", is_admin=True))
    assert (await other_client.post(f"/api/groups/{group.id}/join")).status_code == 403
