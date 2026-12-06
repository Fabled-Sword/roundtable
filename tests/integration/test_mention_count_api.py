"""The rail's second number: how many unread messages ADDRESSED you.

`unread_count` says a room is busy. This says a room is waiting on you, and the
whole point of separating them is that the second one stays rare enough to mean
something. So the tests here are mostly about what must NOT raise it.
"""
import pytest


pytestmark = pytest.mark.integration


async def _rooms(client):
    res = await client.get("/api/chat/rooms")
    assert res.status_code == 200, await res.get_json()
    return {r["id"]: r for r in (await res.get_json())["items"]}


async def _counts(client, room):
    row = (await _rooms(client))[str(room.id)]
    return row["unread_count"], row["mention_count"]


async def _say_naming(other_client, room, user, text="are you around?"):
    """A message whose body actually contains a mention node for [user] —
    written as the composer would, so the server's own mention extraction is
    what gets exercised rather than a hand-inserted row."""
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "mention", "attrs": {"id": str(user.id), "label": "them"}},
                    {"type": "text", "text": f" {text}"},
                ],
            }
        ],
    }
    res = await other_client.post(f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc})
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


async def test_ordinary_chatter_raises_unread_but_not_mentions(pair, client, other_client, say):
    ana, boris, room = pair
    for _ in range(3):
        await say(other_client, room, "just thinking out loud")
    unread, mentions = await _counts(client, room)
    assert unread == 3
    assert mentions == 0


async def test_being_named_raises_both(pair, client, other_client, say):
    ana, boris, room = pair
    await say(other_client, room, "unrelated")
    await _say_naming(other_client, room, ana)
    unread, mentions = await _counts(client, room)
    assert unread == 2
    assert mentions == 1


async def test_reading_the_room_clears_both(pair, client, other_client):
    """The rule that makes the two marks coherent. If the count were cleared by
    reading the NOTIFICATION instead, a glance at the bell would empty a room's
    badge without anybody opening it."""
    ana, boris, room = pair
    await _say_naming(other_client, room, ana)
    assert (await _counts(client, room))[1] == 1
    res = await client.post(f"/api/chat/rooms/{room.id}/read")
    assert res.status_code in (200, 204), await res.get_json()
    assert await _counts(client, room) == (0, 0)


async def test_a_mention_before_you_last_read_does_not_count(pair, client, other_client):
    """Same window as the unread count — not "every time you were ever named"."""
    ana, boris, room = pair
    await _say_naming(other_client, room, ana)
    await client.post(f"/api/chat/rooms/{room.id}/read")
    await _say_naming(other_client, room, ana, text="and again")
    assert (await _counts(client, room))[1] == 1


async def test_naming_yourself_is_not_being_addressed(pair, client):
    ana, boris, room = pair
    await _say_naming(client, room, ana, text="note to self")
    assert (await _counts(client, room))[1] == 0


async def test_a_blocked_member_cannot_put_a_number_on_your_rail(pair, client, other_client):
    """A block has to reach the sidebar too. The count is the loudest mark the
    rail has, and it would be arriving from the one person you asked not to
    hear from."""
    ana, boris, room = pair
    res = await client.put(f"/api/blocks/{boris.id}")
    assert res.status_code == 200, await res.get_json()
    await _say_naming(other_client, room, ana)
    assert (await _counts(client, room))[1] == 0


async def test_a_deleted_message_stops_counting(pair, client, other_client):
    ana, boris, room = pair
    msg = await _say_naming(other_client, room, ana)
    assert (await _counts(client, room))[1] == 1
    res = await other_client.delete(f"/api/chat/messages/{msg['id']}")
    assert res.status_code in (200, 204), await res.get_json()
    assert (await _counts(client, room))[1] == 0


async def test_a_role_you_hold_counts_as_being_named(pair, client, other_client, new_role, grant_role):
    """An actual announcement uses Promote, so an @role in
    a channel is genuinely an address. The send path already treats it as one —
    this pins that the rail agrees."""
    ana, boris, room = pair
    role = await new_role()
    await grant_role(role, ana)
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "roleMention", "attrs": {"id": str(role.id), "label": role.name}},
                    {"type": "text", "text": " doors at seven"},
                ],
            }
        ],
    }
    res = await other_client.post(f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc})
    assert res.status_code == 201, await res.get_json()
    assert (await _counts(client, room))[1] == 1
