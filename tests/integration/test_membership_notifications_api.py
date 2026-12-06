"""One notification per CAUSE, never one per room.

Membership notifications are nested as far as they can be: you gain a role, and
one notification says so and lists what it gives you access to.

So the counting matters as much as the content: a role opening three channels
must produce ONE notification. The first draft of this produced three, none of
which said why, and the reader would have had to infer the cause from the
coincidence of them landing together.

The other half is what stays SILENT. Everyone-style membership is not news —
being in the community's channels because you are in the community is the
default state of affairs, and six "you have been added to" on first login is a
worse welcome than none.
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _kinds(client) -> list[str]:
    res = await client.get("/api/notifications")
    assert res.status_code == 200, await res.get_json()
    return [n["kind"] for n in (await res.get_json())["items"]]


async def _one(client, kind: str) -> dict:
    """The single notification of a kind, asserting there is exactly one."""
    items = [
        n for n in (await (await client.get("/api/notifications")).get_json())["items"]
        if n["kind"] == kind
    ]
    assert len(items) == 1, f"expected one {kind}, got {len(items)}"
    return items[0]


async def _room(client, name="mods", *, auto_join=True, role_ids=(), member_ids=()):
    res = await client.post(
        "/api/admin/rooms",
        json={
            "name": name,
            "auto_join": auto_join,
            "auto_role_ids": [str(r) for r in role_ids],
            "member_ids": [str(m) for m in member_ids],
        },
    )
    assert res.status_code == 201, await res.get_json()
    return (await res.get_json())["id"]


async def test_gaining_a_role_is_one_notification_however_many_rooms_it_opens(
    admin_client, new_user, sign_in, other_client, client, new_role
):
    """The whole point. Three channels, one alert."""
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    mods = await new_role("Moderator")
    for name in ("mods", "staff", "escalations"):
        await _room(client, name, role_ids=[mods.id])

    res = await client.post(f"/api/roles/{mods.id}/members", json={"user_id": str(ana.id)})
    assert res.status_code == 200, await res.get_json()

    assert await _kinds(other_client) == ["role_granted"]


async def test_it_names_the_channels_the_role_opens(
    admin_client, new_user, sign_in, other_client, client, new_role
):
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    mods = await new_role("Moderator")
    await _room(client, "mods", role_ids=[mods.id])
    await _room(client, "staff", role_ids=[mods.id])
    await client.post(f"/api/roles/{mods.id}/members", json={"user_id": str(ana.id)})

    note = await _one(other_client, "role_granted")
    assert note["context"]["role"]["name"] == "Moderator"
    assert {r["name"] for r in note["context"]["rooms"]} == {"mods", "staff"}
    # No link: a member has no page for a role, and one arbitrary room chosen
    # out of two would be worse than none. The rooms carry their own ids.
    assert note["link"] is None


async def test_a_role_that_opens_nothing_still_says_you_gained_it(
    admin_client, new_user, sign_in, other_client, client, new_role
):
    """A title is a badge people wear. Gaining one is news on its own."""
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    plain = await new_role("Regular")
    await client.post(f"/api/roles/{plain.id}/members", json={"user_id": str(ana.id)})

    note = await _one(other_client, "role_granted")
    assert note["context"]["rooms"] == []


async def test_losing_a_role_says_so_and_names_what_closed(
    admin_client, new_user, sign_in, other_client, client, new_role
):
    """A channel vanishing from the rail with no word is the exact confusion
    this milestone exists to prevent."""
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    mods = await new_role("Moderator")
    await _room(client, "mods", role_ids=[mods.id])
    await client.post(f"/api/roles/{mods.id}/members", json={"user_id": str(ana.id)})

    res = await client.delete(f"/api/roles/{mods.id}/members/{ana.id}")
    assert res.status_code == 200
    assert await _kinds(other_client) == ["role_revoked", "role_granted"]
    note = await _one(other_client, "role_revoked")
    assert [r["name"] for r in note["context"]["rooms"]] == ["mods"]


async def test_being_named_into_a_room_by_an_admin_notifies(
    admin_client, new_user, sign_in, other_client, client
):
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    room = await _room(client, "planning", auto_join=False)

    res = await client.post(f"/api/admin/rooms/{room}/members", json={"user_id": str(ana.id)})
    assert res.status_code == 200, await res.get_json()

    note = await _one(other_client, "room_added")
    assert note["context"]["room"]["name"] == "planning"
    assert note["link"] == f"/rooms/{room}"
    assert note["actor"]["id"] == str(admin_client.id)


async def test_a_room_created_with_named_members_notifies_each_of_them(
    admin_client, new_user, sign_in, other_client, client
):
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    await _room(client, "planning", auto_join=False, member_ids=[ana.id])
    assert await _kinds(other_client) == ["room_added"]
    # And the admin who made it hears nothing about their own room.
    assert await _kinds(client) == []


async def test_a_group_message_notifies_the_people_named_in_it(
    new_user, sign_in, client, other_client
):
    """The member-facing half — `POST /api/chat/rooms` with member_ids is the
    app's "New group"."""
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    await sign_in(client, ana)
    await sign_in(other_client, boris)

    res = await client.post(
        "/api/chat/rooms",
        json={"kind": "standing", "name": "weekend trip", "member_ids": [str(boris.id)]},
    )
    assert res.status_code == 201, await res.get_json()

    note = await _one(other_client, "room_added")
    assert note["context"]["room"]["name"] == "weekend trip"
    assert note["actor"]["id"] == str(ana.id)
    # The person who started it is not told they started it.
    assert await _kinds(client) == []


async def test_re_adding_an_existing_member_says_nothing(
    admin_client, new_user, sign_in, other_client, client
):
    """A no-op should not produce an alert about nothing happening."""
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    room = await _room(client, "planning", auto_join=False, member_ids=[ana.id])
    assert len(await _kinds(other_client)) == 1

    await client.post(f"/api/admin/rooms/{room}/members", json={"user_id": str(ana.id)})
    assert len(await _kinds(other_client)) == 1


async def test_an_everyone_room_notifies_nobody(
    admin_client, new_user, sign_in, other_client, client
):
    """Being in the community's channels because you are in the community is not
    news — it is the default state of affairs."""
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    await _room(client, "general")
    assert await _kinds(other_client) == []


async def test_registration_notifies_nobody(admin_client, client, other_client, password):
    """Six "you have been added to" on first login is a worse welcome than
    none."""
    await _room(client, "general")
    await _room(client, "announcements")
    await client.patch("/api/admin/settings", json={"registration_mode": "open"})

    email = f"{uuid.uuid4().hex}@example.test"
    res = await client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "Newcomer"},
    )
    assert res.status_code in (200, 201), await res.get_json()

    # Signed in separately, because registering does not take over the calling
    # client's session — `client` is still Ada, and reading her inbox would
    # prove nothing about the newcomer's.
    signed = await other_client.post("/api/auth/login", json={"email": email, "password": password})
    assert signed.status_code == 200, await signed.get_json()
    assert await _kinds(other_client) == []


async def test_widening_an_audience_to_everyone_notifies_nobody(
    admin_client, new_user, sign_in, other_client, client, new_role
):
    ana = await new_user("Ana")
    await sign_in(other_client, ana)
    mods = await new_role("Moderator")
    room = await _room(client, "mods", role_ids=[mods.id])

    res = await client.patch(f"/api/admin/rooms/{room}", json={"auto_role_ids": []})
    assert res.status_code == 200, await res.get_json()
    assert await _kinds(other_client) == []
