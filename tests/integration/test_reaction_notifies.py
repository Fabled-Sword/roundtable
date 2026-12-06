"""Being told somebody reacted to your words — and not being told twice.

Three rules live here, and the third is the one worth the suite:

1. A reaction on your message notifies you; your own does not, and taking one
   back does not.
2. A room set to `none` stays silent, because that level promises nothing and an
   emoji is not the exception to it.
3. **If you were looking at the room when it landed, the notification is written
   already READ.** That is what stops a bell lighting for something you just
   watched happen. It is a rule about a piece of ephemeral state the server only
   knows because the client said so (chat/viewing.py), so the tests drive it the
   way the client does — by setting the registry — and assert on the row, which
   is the part that survives.
"""
import pytest

from roundtable.chat import viewing

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _no_stale_viewers():
    """Nobody is looking at anything unless a test says so.

    The registry is process-global by design, so a test that leaves somebody
    "viewing" would silence the next test's notification and read as a bug in
    the code rather than in the suite.
    """
    yield
    viewing._viewing.clear()


async def _react(client, target_id: str, emoji: str = "👍"):
    return await client.post(
        "/api/reactions",
        json={"target_type": "message", "target_id": target_id, "emoji": emoji},
    )


async def test_a_reaction_on_your_message_notifies_you(pair, client, other_client, say, notifications):
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]

    assert (await _react(other_client, message_id)).status_code == 200

    items = await notifications(client)
    assert len(items) == 1
    assert items[0]["kind"] == "reaction"
    assert items[0]["actor"]["id"] == str(boris.id)
    assert items[0]["read"] is False
    # Lands on the message itself, not on the room — the same promise every
    # other message-sourced notification makes.
    assert items[0]["link"] == f"/rooms/{room.id}?m={message_id}"


async def test_watching_it_happen_leaves_it_already_read(pair, client, other_client, say, notifications):
    """The rule the whole feature turns on: seen is not the same as unread."""
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    # What the client says over the socket when the room is open.
    viewing.set_viewing(str(ana.id), str(room.id))

    assert (await _react(other_client, message_id)).status_code == 200

    items = await notifications(client)
    assert len(items) == 1, "the record is still kept — only the interruption is dropped"
    assert items[0]["read"] is True


async def test_looking_at_a_DIFFERENT_room_still_notifies(
    pair, client, other_client, say, new_room, add_member, notifications
):
    """The near-miss that would make the rule useless: 'connected' is not 'looking'."""
    ana, boris, room = pair
    elsewhere = await new_room("elsewhere")
    await add_member(elsewhere, ana)
    message_id = (await say(client, room))["id"]
    viewing.set_viewing(str(ana.id), str(elsewhere.id))

    assert (await _react(other_client, message_id)).status_code == 200

    items = await notifications(client)
    assert items[0]["read"] is False


async def test_leaving_the_room_puts_the_interruption_back(pair, client, other_client, say, notifications):
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    viewing.set_viewing(str(ana.id), str(room.id))
    # Backgrounded, switched away, closed the tab — all the same frame.
    viewing.set_viewing(str(ana.id), None)

    assert (await _react(other_client, message_id)).status_code == 200

    assert (await notifications(client))[0]["read"] is False


async def test_your_own_reaction_notifies_nobody(pair, client, say, notifications):
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]

    assert (await _react(client, message_id)).status_code == 200

    assert await notifications(client) == []


async def test_taking_a_reaction_back_announces_nothing(pair, client, other_client, say, notifications):
    """A notification that appears and vanishes is worse than one that never came."""
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    await _react(other_client, message_id)
    await _react(other_client, message_id)  # toggles it off

    items = await notifications(client)
    assert len(items) == 1, "the first react's notification stands; the un-react adds none"


async def test_a_silenced_room_stays_silent(pair, client, other_client, say, set_notify_level, notifications):
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    await set_notify_level(client, room, "none")

    assert (await _react(other_client, message_id)).status_code == 200

    assert await notifications(client) == []


async def test_mentions_level_still_hears_about_it(pair, client, other_client, say, set_notify_level, notifications):
    """`mentions` is the default, and a reaction on YOUR message is aimed at you.

    Gating this on a literal @ would have made the setting almost everyone has
    the one that never reports a reaction.
    """
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    await set_notify_level(client, room, "mentions")

    assert (await _react(other_client, message_id)).status_code == 200

    assert len(await notifications(client)) == 1
