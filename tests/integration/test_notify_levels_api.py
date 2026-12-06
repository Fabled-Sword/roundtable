"""Notification levels, end to end: who gets a row when a message lands.

The pure rule is covered in tests/test_notify_levels.py. What needs a database
is the half that was actually broken: the bell ROW was written for every mention
regardless of the member's setting, while only the push consulted it. Proving
the rule is applied needs rows, two members and a real send.

Mentions here are built as real mention NODES, not `@name` text — that is what
the composer sends and the only thing collect_mentions() sees. Writing them as
text would make every assertion below pass for the wrong reason.
"""
import pytest

pytestmark = pytest.mark.integration


def _mention_doc(user_id, trailing: str = " are you there") -> dict:
    return {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "mention", "attrs": {"id": str(user_id)}},
                    {"type": "text", "text": trailing},
                ],
            }
        ],
    }


async def _mention(client, room, user_id):
    res = await client.post(
        f"/api/chat/rooms/{room.id}/messages", json={"body_json": _mention_doc(user_id)}
    )
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


async def _kinds(client) -> list:
    res = await client.get("/api/notifications")
    assert res.status_code == 200
    return [n["kind"] for n in (await res.get_json())["items"]]


async def _two_in_a_room(new_user, new_room, add_member, sign_in, client, other_client):
    speaker = await new_user("Ana")
    listener = await new_user("Ben")
    room = await new_room()
    await add_member(room, speaker)
    await add_member(room, listener)
    await sign_in(client, speaker)
    await sign_in(other_client, listener)
    return speaker, listener, room


async def test_being_named_lights_the_bell_at_the_default_level(
    client, other_client, new_user, new_room, add_member, sign_in
):
    """The control case. Without it the silenced test below could pass because
    the mention never registered rather than because the level was honoured."""
    _, listener, room = await _two_in_a_room(
        new_user, new_room, add_member, sign_in, client, other_client
    )
    await _mention(client, room, listener.id)
    assert await _kinds(other_client) == ["mention"]


async def test_a_silenced_room_does_not_light_the_bell_even_for_a_mention(
    client, other_client, new_user, new_room, add_member, sign_in, set_notify_level,
):
    """The defect this file exists for: `muted` was honoured by the push and
    ignored by the row, so a silenced room still notified."""
    _, listener, room = await _two_in_a_room(
        new_user, new_room, add_member, sign_in, client, other_client
    )
    await set_notify_level(other_client, room, "none")
    await _mention(client, room, listener.id)
    assert await _kinds(other_client) == []


async def test_a_plain_message_is_not_a_notification_at_any_level(
    client, other_client, say, new_user, new_room, add_member, sign_in, set_notify_level,
):
    """`all` changes what gets PUSHED, not what the inbox collects. The bell is
    a list of things addressed to you; a channel you asked to hear everything
    from would otherwise fill it with a copy of the transcript."""
    _, listener, room = await _two_in_a_room(
        new_user, new_room, add_member, sign_in, client, other_client
    )
    await set_notify_level(other_client, room, "all")
    await say(client, room, "just thinking out loud")
    assert await _kinds(other_client) == []


async def test_an_invalid_level_is_refused(client, new_user, new_room, add_member, sign_in):
    """The column is CHECK-gated; the route refuses before the database has to."""
    user = await new_user()
    room = await new_room()
    await add_member(room, user)
    await sign_in(client, user)

    res = await client.post(f"/api/chat/rooms/{room.id}/notify-level", json={"level": "loud"})
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_level"


async def test_the_level_is_served_with_the_room(
    client, new_user, new_room, add_member, sign_in, set_notify_level,
):
    """The clients render the control from this field, and it defaults to
    mentions — which is what everyone had before the column existed."""
    user = await new_user()
    room = await new_room()
    await add_member(room, user)
    await sign_in(client, user)

    rooms = (await (await client.get("/api/chat/rooms")).get_json())["items"]
    mine = next(r for r in rooms if r["id"] == str(room.id))
    assert mine["notify_level"] == "mentions"
    assert "muted" not in mine

    await set_notify_level(client, room, "all")
    rooms = (await (await client.get("/api/chat/rooms")).get_json())["items"]
    assert next(r for r in rooms if r["id"] == str(room.id))["notify_level"] == "all"
