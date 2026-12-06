"""Being promoted is worth being told about.

Promoting notified nobody — including the people whose words were lifted into
the stream. A REPLY notifies nobody: a reply is how you point at what you are
answering in a cluttered channel, not how you address somebody. A promotion is
the opposite — rare, deliberate, and the signal that a lot of people are
talking about something.
"""
import pytest

pytestmark = pytest.mark.integration


async def _promote(client, room, message_id, title="Kit"):
    res = await client.post(
        "/api/promotions",
        json={"title": title, "room_id": str(room.id), "message_ids": [message_id]},
    )
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


async def test_being_promoted_tells_the_people_who_were_talking(pair, client, other_client, say, notifications):
    _, _, room = pair
    said = await say(other_client, room, "the projector is in the cupboard")
    post = await _promote(client, room, said["id"])

    got = await notifications(other_client)
    assert [n["kind"] for n in got] == ["promoted"]
    # It points at the POST: what happened is that a stretch of conversation
    # became a thread, and no single message is the thing to land on.
    assert got[0]["source_type"] == "post"
    assert got[0]["source_id"] == post["id"]
    assert got[0]["link"] == f"/posts/{post['id']}"


async def test_the_promoter_is_not_told_about_their_own_act(pair, client, other_client, say, notifications):
    _, _, room = pair
    said = await say(other_client, room, "the projector is in the cupboard")
    await _promote(client, room, said["id"])
    assert await notifications(client) == []


async def test_promoting_only_your_own_words_tells_nobody(pair, client, other_client, say, notifications):
    """No recipients rather than a notification to yourself — the common case
    when somebody promotes something they said."""
    _, _, room = pair
    mine = await say(client, room, "here is the plan")
    await _promote(client, room, mine["id"])
    assert await notifications(client) == []
    assert await notifications(other_client) == []


async def test_each_person_is_told_once_however_much_they_said(pair, client, other_client, say, notifications):
    """A promoted stretch is many messages; being in it is one piece of news."""
    _, _, room = pair
    first = await say(other_client, room, "one")
    await say(other_client, room, "two")
    await say(other_client, room, "three")
    await _promote(client, room, first["id"])
    assert len(await notifications(other_client)) == 1


async def test_somebody_who_blocked_the_promoter_is_not_told(pair, client, other_client, say, notifications):
    """`promoted` is a PERSONAL kind, so a block reaches it like any other."""
    ana, _, room = pair
    said = await say(other_client, room, "the projector is in the cupboard")
    res = await other_client.put(f"/api/blocks/{ana.id}")
    assert res.status_code == 200, await res.get_json()
    await _promote(client, room, said["id"])
    assert await notifications(other_client) == []
