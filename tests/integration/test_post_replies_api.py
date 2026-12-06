"""Replies live on the post, not in the channel it was promoted from.

A reply sent from a promoted card used to land in the source channel, so an
answer written a week later turned up in today's conversation there. A reply is
now a message of the same room marked with its post: the post shows it, and the
channel's own reads leave it out.
"""
import pytest

pytestmark = pytest.mark.integration


async def _room_ids(client, room) -> list[str]:
    res = await client.get(f"/api/chat/rooms/{room.id}/messages")
    assert res.status_code == 200, await res.get_json()
    return [m["id"] for m in (await res.get_json())["items"]]


async def _unread(client, room) -> int:
    res = await client.get("/api/chat/rooms")
    assert res.status_code == 200, await res.get_json()
    return next(r for r in (await res.get_json())["items"] if r["id"] == str(room.id))["unread_count"]


async def test_a_reply_shows_on_the_post_and_not_in_the_channel(pair, say, promote, client, other_client):
    _, _, room = pair
    said = await say(client, room, "The projector is in the cupboard")
    post_id = await promote(client, room, said["id"])
    before = await _unread(client, room)

    reply = await say(other_client, room, "Which cupboard?", on_post=post_id)
    assert reply["thread_post_id"] == post_id

    assert reply["id"] not in await _room_ids(client, room)
    # Nor does it make the channel read as having something new.
    assert await _unread(client, room) == before

    post = await (await client.get(f"/api/posts/{post_id}")).get_json()
    assert post["promotion"]["reply_count"] == 1
    assert [m["id"] for m in post["promotion"]["replies"]] == [reply["id"]]
    replies = await (await client.get(f"/api/posts/{post_id}/replies")).get_json()
    assert [m["id"] for m in replies["items"]] == [reply["id"]]


async def test_a_reply_must_be_sent_from_the_room_the_post_came_from(
    pair, new_room, add_member, say, promote, client
):
    """Answering belongs to the members of the room a post was promoted from;
    sending it through another room would skip that check."""
    ana, _, room = pair
    elsewhere = await new_room("lobby")
    await add_member(elsewhere, ana)
    said = await say(client, room, "Kickoff at six")
    post_id = await promote(client, room, said["id"])

    line = {"type": "paragraph", "content": [{"type": "text", "text": "hi"}]}
    res = await client.post(
        f"/api/chat/rooms/{elsewhere.id}/messages",
        json={"body_json": {"type": "doc", "content": [line]}, "thread_post_id": post_id},
    )
    assert res.status_code == 404


async def test_the_channel_marks_a_promoted_message_with_its_post(pair, say, promote, client, other_client):
    """The way from the channel to the replies a promoted stretch gathered."""
    _, _, room = pair
    said = await say(client, room, "The projector is in the cupboard")
    post_id = await promote(client, room, said["id"])
    await say(other_client, room, "Which cupboard?", on_post=post_id)

    res = await client.get(f"/api/chat/rooms/{room.id}/messages")
    marked = next(m for m in (await res.get_json())["items"] if m["id"] == said["id"])
    assert marked["promoted_in"] == [{"post_id": post_id, "reply_count": 1}]


async def test_search_finds_a_reply_until_its_post_comes_down(pair, say, promote, client, other_client):
    """A reply is found like any message and carries its post, so the result
    opens the post rather than the channel. Once the post is taken down its
    replies are no longer results: there is nowhere left to open them."""
    _, _, room = pair
    said = await say(client, room, "Bring the lanterns")
    post_id = await promote(client, room, said["id"])
    reply = await say(other_client, room, "Lanterns packed in the van", on_post=post_id)

    async def found() -> list[dict]:
        res = await client.get("/api/search?q=van&type=messages")
        assert res.status_code == 200, await res.get_json()
        return [m for m in (await res.get_json())["items"] if m["id"] == reply["id"]]

    hits = await found()
    assert [m["thread_post_id"] for m in hits] == [post_id]

    assert (await client.delete(f"/api/posts/{post_id}")).status_code == 200
    assert await found() == []
