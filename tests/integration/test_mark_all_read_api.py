"""The way out of a rail that sorts by unread.

Unread-first ordering means one channel nobody will ever open sits at the top
forever, and the only way to dismiss it was to go in and read it — a chore the
rail invented. `POST /api/chat/rooms/read` clears the lot.

The count it returns is the promise being tested here: conversations that really
went quiet, not rooms I happen to be in.
"""
import pytest

pytestmark = pytest.mark.integration


async def _mark_all(client):
    res = await client.post("/api/chat/rooms/read")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def _unread(client):
    res = await client.get("/api/chat/rooms")
    assert res.status_code == 200, await res.get_json()
    return {r["id"]: r["unread_count"] for r in (await res.get_json())["items"]}


async def test_one_call_clears_every_room(
    pair, new_room, add_member, client, other_client, say
):
    ana, boris, first = pair
    second = await new_room("planning")
    for user in (ana, boris):
        await add_member(second, user)
    await say(other_client, first, "one")
    await say(other_client, second, "two")
    assert sum((await _unread(client)).values()) == 2

    assert (await _mark_all(client))["rooms"] == 2
    assert sum((await _unread(client)).values()) == 0


async def test_the_count_is_rooms_that_went_quiet_not_rooms_i_am_in(
    pair, new_room, add_member, client, other_client, say
):
    """A room nobody has spoken in was never unread, so clearing it is not news."""
    ana, boris, noisy = pair
    silent = await new_room("archive")
    for user in (ana, boris):
        await add_member(silent, user)
    await say(other_client, noisy, "anyone about?")

    assert (await _mark_all(client))["rooms"] == 1


async def test_marking_all_read_twice_is_a_no_op(pair, client, other_client, say):
    _, _, room = pair
    await say(other_client, room, "anyone about?")
    assert (await _mark_all(client))["rooms"] == 1
    assert (await _mark_all(client))["rooms"] == 0


async def test_my_own_messages_never_made_a_room_unread(pair, client, say):
    """Same definition the rail's count uses — others' messages, not mine."""
    _, _, room = pair
    await say(client, room, "just thinking out loud")
    assert (await _mark_all(client))["rooms"] == 0


async def test_it_clears_only_my_rail(pair, client, other_client, say):
    """Boris is still owed his unread — reading is per-person."""
    _, _, room = pair
    await say(other_client, room, "anyone about?")
    await say(client, room, "here")
    await _mark_all(client)
    assert sum((await _unread(other_client)).values()) == 1


async def test_a_message_after_the_clear_is_unread_again(pair, client, other_client, say):
    _, _, room = pair
    await say(other_client, room, "anyone about?")
    await _mark_all(client)
    await say(other_client, room, "still here?")
    assert sum((await _unread(client)).values()) == 1


async def test_a_signed_out_visitor_cannot_call_it(app):
    res = await app.test_client().post("/api/chat/rooms/read")
    assert res.status_code in (401, 403)
