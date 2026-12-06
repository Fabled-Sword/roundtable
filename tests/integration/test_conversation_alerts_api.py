"""The phone's conversation list: which unread conversations its shade shows.

chat/alerts.py decides, from the member's notify level, which unread messages
earn a notification. These tests send real messages between two signed-in
members (`pair`: Ana on `client`, Boris on `other_client`) and read the list back
as Boris's phone would.
"""
import pytest

pytestmark = pytest.mark.integration


async def _alerts(client) -> list:
    res = await client.get("/api/chat/rooms/alerts")
    assert res.status_code == 200
    return (await res.get_json())["items"]


async def test_a_room_set_to_every_message_notifies_with_the_text(
    pair, client, other_client, say, set_notify_level,
):
    _, _, room = pair
    await set_notify_level(other_client, room, "all")
    await say(client, room, "lunch at noon?")

    items = await _alerts(other_client)
    assert [i["room"]["id"] for i in items] == [str(room.id)]
    assert items[0]["unread"] == 1
    assert "lunch at noon?" in items[0]["messages"][0]["body_html"]


async def test_at_the_default_level_only_a_message_naming_you_notifies(
    pair, client, other_client, say,
):
    _, boris, room = pair
    await say(client, room, "general chatter")
    assert await _alerts(other_client) == []

    naming = {"type": "doc", "content": [{"type": "paragraph", "content": [
        {"type": "mention", "attrs": {"id": str(boris.id)}}, {"type": "text", "text": " look"},
    ]}]}
    res = await client.post(f"/api/chat/rooms/{room.id}/messages", json={"body_json": naming})
    assert res.status_code == 201
    items = await _alerts(other_client)
    assert len(items) == 1
    assert len(items[0]["messages"]) == 1
    assert "general chatter" not in items[0]["messages"][0]["body_html"]


async def test_reading_the_room_clears_it(pair, client, other_client, say, set_notify_level):
    _, _, room = pair
    await set_notify_level(other_client, room, "all")
    await say(client, room, "hello")
    assert len(await _alerts(other_client)) == 1

    res = await other_client.post(f"/api/chat/rooms/{room.id}/read")
    assert res.status_code == 200
    assert await _alerts(other_client) == []


async def test_your_own_messages_never_notify_you(pair, client, say, set_notify_level):
    _, _, room = pair
    await set_notify_level(client, room, "all")
    await say(client, room, "talking to myself")
    assert await _alerts(client) == []


async def test_replying_clears_it(pair, client, other_client, say, set_notify_level):
    """A reply from the notification is an ordinary send, and sending marks the
    room read for its sender: that is what takes the conversation away."""
    _, _, room = pair
    await set_notify_level(other_client, room, "all")
    await say(client, room, "you around?")
    assert len(await _alerts(other_client)) == 1

    await say(other_client, room, "yes")
    assert await _alerts(other_client) == []
