"""Reaching a message that isn't on the first page.

Every "go to message" in the product — the quote above a reply, a gathered
reply, a notification link — ends here. The client used to walk back a page at a
time watching for the id to appear; `?until=` does it in one request, and the
interesting part is the honesty of the answer: when the message is further back
than the bound, the client has to be TOLD, because a jump that silently scrolls
somewhere else reads as the app going to the wrong message.
"""
import pytest

from roundtable.chat.routes import PAGE_SIZE

pytestmark = pytest.mark.integration


@pytest.fixture
async def room_with_history(new_user, new_room, add_member, sign_in, client, say):
    """A room holding more than one page: the room, the id of its OLDEST
    message, and the member reading it."""
    ana = await new_user("Ana")
    room = await new_room("general")
    await add_member(room, ana)
    await sign_in(client, ana)
    first = await say(client, room, "the first thing anyone said")
    for i in range(PAGE_SIZE + 5):
        await say(client, room, f"filler {i}")
    return room, first["id"], ana


async def _page(client, room, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    res = await client.get(f"/api/chat/rooms/{room.id}/messages?{query}")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def test_the_oldest_message_is_not_on_the_first_page(client, room_with_history):
    """The premise. Without this the rest of the file proves nothing."""
    room, oldest, _ = room_with_history
    page = await _page(client, room)
    assert oldest not in [m["id"] for m in page["items"]]
    assert page["next_cursor"] is not None


async def test_until_reaches_back_to_the_named_message(client, room_with_history):
    room, oldest, _ = room_with_history
    first = await _page(client, room)
    page = await _page(client, room, cursor=first["next_cursor"], until=oldest)
    assert page["reached"] is True
    assert oldest in [m["id"] for m in page["items"]]


async def test_a_reached_page_still_offers_a_cursor(client, room_with_history):
    """The window stops AT the anchor, which is not the same as the room having
    no more history — dropping the cursor there would strand "Load earlier"
    exactly when someone has just jumped deep into the past."""
    room, oldest, _ = room_with_history
    first = await _page(client, room)
    page = await _page(client, room, cursor=first["next_cursor"], until=oldest)
    assert page["next_cursor"] is not None


async def test_an_ordinary_page_is_unchanged_and_says_nothing_about_reaching(client, room_with_history):
    """`reached` is meaningless without an anchor, and must not read as true."""
    room, _, _ = room_with_history
    page = await _page(client, room)
    assert page["reached"] is False
    assert len(page["items"]) == PAGE_SIZE


async def test_an_anchor_from_another_room_is_refused(client, room_with_history, new_room, add_member):
    """The anchor is matched on room as well as id. Without that, a member of
    ANY room could hand over a message id from a room they are not in and learn
    from the response whether it exists."""
    _room, oldest, ana = room_with_history
    elsewhere = await new_room("other")
    await add_member(elsewhere, ana)
    res = await client.get(f"/api/chat/rooms/{elsewhere.id}/messages?until={oldest}")
    assert res.status_code == 404
    assert (await res.get_json())["error"] == "no_such_message"


async def test_a_malformed_until_is_a_400_not_a_500(client, room_with_history):
    room, _, _ = room_with_history
    res = await client.get(f"/api/chat/rooms/{room.id}/messages?until=not-a-uuid")
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_until"
