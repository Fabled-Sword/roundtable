"""An audience room's members are exactly who qualifies.

Weighted almost entirely to reconciliation, because reconciliation is the part
with no symptom. A room holding one member too many looks exactly like a room
holding the right number — nothing on any screen distinguishes them, and the
person who should not be there is reading it either way.

The old shape was a list of enrollment events (`join_auto_rooms` at signup, once
more on flag-enable), and it failed by omission: anything that happened which
the list had not anticipated left membership permanently wrong. So these tests
ask the property — after X, is the membership equal to the audience — rather
than "did the handler fire".
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _members(client, room_id) -> set[str]:
    """Who the admin tab says is in the room."""
    res = await client.get("/api/admin/rooms")
    assert res.status_code == 200, await res.get_json()
    for r in (await res.get_json())["items"]:
        if r["id"] == str(room_id):
            return {m["id"] for m in r["members"]}
    raise AssertionError(f"room {room_id} not listed")


async def _create_room(client, name="general", *, auto_join=True, role_ids=()):
    return await client.post(
        "/api/admin/rooms",
        json={"name": name, "auto_join": auto_join, "auto_role_ids": [str(r) for r in role_ids]},
    )


async def _grant_via_route(client, role, user):
    """Grant a title through the real route, because the enrolment it performs is
    the thing under test. `grant_role` from conftest writes the row directly and
    is for arranging a starting state."""
    return await client.post(f"/api/roles/{role.id}/members", json={"user_id": str(user.id)})


async def test_a_new_room_holds_everyone_by_default(admin_client, new_user, client):
    """The default flipped: a room is for the community unless narrowed."""
    ana = await new_user("Ana")
    res = await _create_room(client, "general")
    assert res.status_code == 201, await res.get_json()
    body = await res.get_json()
    assert body["auto_join"] is True
    assert body["auto_role_ids"] == []
    assert {str(admin_client.id), str(ana.id)} <= await _members(client, body["id"])


async def test_a_scoped_room_holds_only_qualifying_members_from_its_first_moment(
    admin_client, new_user, client, new_role, grant_role
):
    """The load-bearing half of setting the audience at creation. There is no
    instant at which this room contained somebody outside its audience — a
    create-then-restrict flow would have put it in everyone's rail first."""
    ana = await new_user("Ana")
    await new_user("Boris")
    mods = await new_role("Moderator")
    await grant_role(mods, ana)

    res = await _create_room(client, "mods", role_ids=[mods.id])
    assert res.status_code == 201, await res.get_json()
    body = await res.get_json()
    assert body["auto_role_ids"] == [str(mods.id)]
    # Ana only — not Boris, and not the admin who made it, who holds no role.
    assert await _members(client, body["id"]) == {str(ana.id)}


async def test_granting_the_role_adds_the_member(admin_client, new_user, client, new_role):
    ana = await new_user("Ana")
    mods = await new_role("Moderator")
    room = (await (await _create_room(client, "mods", role_ids=[mods.id])).get_json())["id"]
    assert await _members(client, room) == set()

    assert (await _grant_via_route(client, mods, ana)).status_code == 200
    assert await _members(client, room) == {str(ana.id)}


async def test_revoking_the_role_removes_the_member(admin_client, new_user, client, new_role):
    ana = await new_user("Ana")
    mods = await new_role("Moderator")
    room = (await (await _create_room(client, "mods", role_ids=[mods.id])).get_json())["id"]
    await _grant_via_route(client, mods, ana)

    res = await client.delete(f"/api/roles/{mods.id}/members/{ana.id}")
    assert res.status_code == 200
    assert await _members(client, room) == set()


async def test_losing_one_of_two_qualifying_roles_keeps_you_in(
    admin_client, new_user, client, new_role
):
    """Not a special case in the code, and it should not be one: the question
    asked on revocation is "what do they qualify for now", which answers this
    without knowing it is a hard case."""
    ana = await new_user("Ana")
    mods = await new_role("Moderator")
    curators = await new_role("Curator")
    room = (
        await (await _create_room(client, "staff", role_ids=[mods.id, curators.id])).get_json()
    )["id"]
    await _grant_via_route(client, mods, ana)
    await _grant_via_route(client, curators, ana)
    assert await _members(client, room) == {str(ana.id)}

    await client.delete(f"/api/roles/{mods.id}/members/{ana.id}")
    assert await _members(client, room) == {str(ana.id)}


async def test_narrowing_an_audience_removes_those_who_no_longer_qualify(
    admin_client, new_user, client, new_role, grant_role
):
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    mods = await new_role("Moderator")
    await grant_role(mods, ana)
    room = (await (await _create_room(client, "general")).get_json())["id"]
    assert {str(ana.id), str(boris.id)} <= await _members(client, room)

    res = await client.patch(
        f"/api/admin/rooms/{room}", json={"auto_role_ids": [str(mods.id)]}
    )
    assert res.status_code == 200, await res.get_json()
    assert await _members(client, room) == {str(ana.id)}


async def test_widening_to_everyone_enrols_the_community(admin_client, new_user, client, new_role):
    ana = await new_user("Ana")
    mods = await new_role("Moderator")
    room = (await (await _create_room(client, "mods", role_ids=[mods.id])).get_json())["id"]
    assert await _members(client, room) == set()

    res = await client.patch(f"/api/admin/rooms/{room}", json={"auto_role_ids": []})
    assert res.status_code == 200, await res.get_json()
    assert {str(admin_client.id), str(ana.id)} <= await _members(client, room)


async def test_a_new_account_joins_only_the_rooms_it_qualifies_for(
    admin_client, new_user, client, password, new_role
):
    """Registration goes through the real route, because the enrolment call it
    makes is the thing under test."""
    mods = await new_role("Moderator")
    everyone = (await (await _create_room(client, "general")).get_json())["id"]
    scoped = (await (await _create_room(client, "mods", role_ids=[mods.id])).get_json())["id"]
    # The lane's default is invite-only, and an invite flow is not what this
    # test is about.
    opened = await client.patch("/api/admin/settings", json={"registration_mode": "open"})
    assert opened.status_code == 200, await opened.get_json()

    res = await client.post(
        "/api/auth/register",
        json={"email": f"{uuid.uuid4().hex}@example.test", "password": password,
              "display_name": "Newcomer"},
    )
    assert res.status_code in (200, 201), await res.get_json()

    joined = await _members(client, everyone)
    assert len(joined) >= 2
    assert await _members(client, scoped) == set()


async def test_hand_editing_an_audience_rooms_members_is_refused(
    admin_client, new_user, client
):
    """Refused, not ignored. This is the structural end of the bug where an
    admin could remove somebody from a room the UI called mandatory — the ×
    beside their name deleted a membership nothing would ever restore."""
    ana = await new_user("Ana")
    room = (await (await _create_room(client, "general")).get_json())["id"]
    assert str(ana.id) in await _members(client, room)

    added = await client.post(f"/api/admin/rooms/{room}/members", json={"user_id": str(ana.id)})
    assert added.status_code == 409
    assert (await added.get_json())["error"] == "derived_membership"

    removed = await client.delete(f"/api/admin/rooms/{room}/members/{ana.id}")
    assert removed.status_code == 409
    # And the membership the × would have destroyed is still there.
    assert str(ana.id) in await _members(client, room)


async def test_a_hand_managed_room_is_still_hand_managed(admin_client, new_user, client):
    """The other kind, unchanged. A room is one or the other and never both."""
    ana = await new_user("Ana")
    res = await _create_room(client, "private", auto_join=False)
    assert res.status_code == 201, await res.get_json()
    room = (await res.get_json())["id"]
    # The creator runs it; nobody else arrives on their own.
    assert await _members(client, room) == {str(admin_client.id)}

    added = await client.post(f"/api/admin/rooms/{room}/members", json={"user_id": str(ana.id)})
    assert added.status_code == 200
    assert await _members(client, room) == {str(admin_client.id), str(ana.id)}


async def test_roles_on_a_hand_managed_room_are_refused(admin_client, client, new_role):
    mods = await new_role("Moderator")
    res = await _create_room(client, "private", auto_join=False, role_ids=[mods.id])
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "roles_need_audience"


async def test_an_unknown_role_is_refused(admin_client, client):
    res = await _create_room(client, "mods", role_ids=[uuid.uuid4()])
    assert res.status_code == 404
    assert (await res.get_json())["error"] == "role_not_found"


async def test_deleting_a_rooms_only_role_does_not_open_it_to_everyone(
    admin_client, new_user, client, new_role
):
    """The hazard hiding behind the FK cascade. "No roles" means everyone, so a
    room scoped to one deleted role would silently become readable by the whole
    community — through a deletion on a screen that says nothing about rooms.

    It turns hand-managed instead: the room stops growing and keeps exactly the
    members it had. Nobody gains access they were not already granted."""
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    mods = await new_role("Moderator")
    room = (await (await _create_room(client, "mods", role_ids=[mods.id])).get_json())["id"]
    await _grant_via_route(client, mods, ana)
    assert await _members(client, room) == {str(ana.id)}

    assert (await client.delete(f"/api/roles/{mods.id}")).status_code == 200

    res = await client.get("/api/admin/rooms")
    room_row = next(r for r in (await res.get_json())["items"] if r["id"] == room)
    assert room_row["auto_join"] is False
    assert room_row["auto_role_ids"] == []
    # Ana kept; Boris — who never qualified — did NOT arrive.
    assert await _members(client, room) == {str(ana.id)}
    assert str(boris.id) not in await _members(client, room)


async def test_deleting_one_of_several_roles_just_narrows(admin_client, new_user, client, new_role):
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    mods = await new_role("Moderator")
    curators = await new_role("Curator")
    room = (
        await (await _create_room(client, "staff", role_ids=[mods.id, curators.id])).get_json()
    )["id"]
    await _grant_via_route(client, mods, ana)
    await _grant_via_route(client, curators, boris)
    assert await _members(client, room) == {str(ana.id), str(boris.id)}

    assert (await client.delete(f"/api/roles/{mods.id}")).status_code == 200

    res = await client.get("/api/admin/rooms")
    room_row = next(r for r in (await res.get_json())["items"] if r["id"] == room)
    assert room_row["auto_join"] is True
    assert room_row["auto_role_ids"] == [str(curators.id)]
    assert await _members(client, room) == {str(boris.id)}
