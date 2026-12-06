"""Where you and another member already overlap.

The middle section of a member profile, and the one part of it whose wrong
answer is invisible: a room the viewer does not belong to renders exactly like
one they do, and nothing on the page tells them apart. So most of this module
is the scoping rule — one test per way the intersection could be wider than it
should be — and only the tail is about shape.
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _shared(client, user) -> dict:
    res = await client.get(f"/api/users/{user.id}/shared-rooms")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def _names(client, user) -> list[str]:
    return [r["name"] for r in (await _shared(client, user))["items"]]


async def test_a_room_they_are_in_and_you_are_not_stays_hidden(
    pair, client, new_room, add_member
):
    """The leak that matters. Boris's other channel is his business, and a
    viewer shown one would have no way to know they had been handed it."""
    _, boris, _ = pair
    elsewhere = await new_room("boris-only")
    await add_member(elsewhere, boris)

    assert "boris-only" not in await _names(client, boris)


async def test_a_room_only_you_are_in_is_not_common_ground(
    pair, client, new_room, add_member
):
    """The mirror image: an intersection computed from the wrong side."""
    ana, boris, _ = pair
    mine = await new_room("ana-only")
    await add_member(mine, ana)

    assert "ana-only" not in await _names(client, boris)


async def test_a_room_neither_of_you_is_in_is_absent(
    pair, client, new_user, new_room, add_member
):
    ana, boris, _ = pair
    stranger = await new_user("Cleo")
    theirs = await new_room("cleo-only")
    await add_member(theirs, stranger)

    assert "cleo-only" not in await _names(client, boris)


async def test_the_dm_between_you_is_not_shared_ground(pair, client):
    """A DM is a conversation, not somewhere you both are — and the only DM the
    two of you can share is the one with each other, so counting it would put
    "you're both in: Boris" on Boris's own page."""
    _, boris, _ = pair
    res = await client.post("/api/chat/rooms", json={"kind": "dm", "user_id": str(boris.id)})
    assert res.status_code == 201, await res.get_json()

    body = await _shared(client, boris)

    assert [r["kind"] for r in body["items"]] == ["standing"]
    assert body["total"] == 1, "the DM is not counted either"


async def test_the_shared_room_you_do_have_is_there(pair, client):
    _, boris, room = pair

    body = await _shared(client, boris)

    assert [r["id"] for r in body["items"]] == [str(room.id)]
    assert body["total"] == 1


async def test_a_shared_channel_carries_the_space_it_belongs_to(
    pair, client, new_room, add_member, new_group
):
    """Several spaces will each have a `general`; "# general" alone does not say
    which community you are both in."""
    ana, boris, _ = pair
    space = await new_group("Cartography")
    channel = await new_room("general", group=space)
    await add_member(channel, ana)
    await add_member(channel, boris)

    row = next(r for r in (await _shared(client, boris))["items"] if r["id"] == str(channel.id))

    assert row["group"] == {"id": str(space.id), "name": "Cartography"}


async def test_a_community_room_reports_no_space(pair, client):
    """NULL group is the main space, and the client draws nothing rather than a
    heading for a space that does not exist."""
    _, boris, _ = pair

    assert (await _shared(client, boris))["items"][0]["group"] is None


async def test_blocking_them_does_not_empty_the_list(pair, client):
    """A block hides what somebody says, not that they exist. The
    rooms are not something they said, and the viewer opened this page on
    purpose — very possibly to unblock them."""
    _, boris, room = pair
    res = await client.put(f"/api/blocks/{boris.id}")
    assert res.status_code == 200, await res.get_json()

    assert [r["id"] for r in (await _shared(client, boris))["items"]] == [str(room.id)]


async def test_your_own_page_reports_no_common_ground(pair, client):
    """The intersection with yourself is every room you are in — a true answer
    to a question nobody asked, under a heading that would then be a lie."""
    ana, _, _ = pair

    assert await _shared(client, ana) == {"items": [], "total": 0}


async def test_an_unknown_member_is_a_404_not_an_empty_section(client, pair):
    res = await client.get(f"/api/users/{uuid.uuid4()}/shared-rooms")

    assert res.status_code == 404


async def test_signing_in_is_required(app, pair):
    """There is no viewer to intersect with, so there is no answer to give."""
    _, boris, _ = pair
    res = await app.test_client().get(f"/api/users/{boris.id}/shared-rooms")

    assert res.status_code == 401


async def test_the_list_is_capped_but_the_total_is_not(
    pair, client, new_room, add_member
):
    """A member you share twenty channels with reads "and 12 more", not a wall —
    so the page is short and the count behind it is honest."""
    ana, boris, _ = pair
    for i in range(10):
        room = await new_room(f"shared-{i}")
        await add_member(room, ana)
        await add_member(room, boris)

    body = await _shared(client, boris)

    assert body["total"] == 11, "the one from the fixture, plus ten"
    assert len(body["items"]) == 8


async def test_the_liveliest_shared_room_comes_first(
    pair, client, other_client, new_room, add_member, say
):
    """Creation order would put the room you both actually live in behind a
    channel neither of you has opened in a month."""
    ana, boris, first = pair
    second = await new_room("quieter")
    await add_member(second, ana)
    await add_member(second, boris)
    await say(other_client, first, "still talking here")

    assert (await _names(client, boris))[0] == "general"
