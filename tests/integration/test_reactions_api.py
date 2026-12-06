"""Reacting to a message, and who is allowed to.

The defect this covers: /api/reactions accepted only `post`, so every react in a
channel — and on a promoted card, whose bar targets the anchor MESSAGE — came
back 400 and the client's silent catch turned it into a button that did nothing.
The schema's check constraint has allowed 'message'
since it was written and every read path already loads message summaries; only
the write end disagreed, which is precisely the kind of gap a unit test on
either side would have missed.

The audience arm is here for the same reason as the promotion-visibility suite:
reacting is a write that everyone in the audience then sees, so "can you name
its id" was never the right question.
"""
import pytest

pytestmark = pytest.mark.integration


async def _react(client, target_id: str, emoji: str = "👍", target_type: str = "message"):
    return await client.post(
        "/api/reactions",
        json={"target_type": target_type, "target_id": target_id, "emoji": emoji},
    )


async def _served_reactions(client, room, message_id: str) -> list:
    res = await client.get(f"/api/chat/rooms/{room.id}/messages")
    assert res.status_code == 200
    items = (await res.get_json())["items"]
    return next(m["reactions"] for m in items if m["id"] == message_id)


async def test_a_reaction_on_a_message_is_stored_and_served(
    client, say, new_user, new_room, add_member, sign_in
):
    user = await new_user("Ana")
    room = await new_room()
    await add_member(room, user)
    await sign_in(client, user)
    message_id = (await say(client, room))["id"]

    res = await _react(client, message_id)
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["reacted"] is True
    assert body["reactions"] == [{"emoji": "👍", "count": 1, "you": True}]

    # And it is still there on the next read, which is the half the client's own
    # optimistic update can't prove.
    assert await _served_reactions(client, room, message_id) == [
        {"emoji": "👍", "count": 1, "you": True}
    ]


async def test_reacting_again_takes_it_back(
    client, say, new_user, new_room, add_member, sign_in
):
    user = await new_user()
    room = await new_room()
    await add_member(room, user)
    await sign_in(client, user)
    message_id = (await say(client, room))["id"]

    await _react(client, message_id)
    again = await _react(client, message_id)
    assert again.status_code == 200
    assert (await again.get_json())["reacted"] is False
    assert (await again.get_json())["reactions"] == []
    assert await _served_reactions(client, room, message_id) == []


async def test_you_is_answered_per_viewer(
    client, other_client, say, new_user, new_room, add_member, sign_in
):
    """Two members, one reaction: the count is shared, `you` is not. It rides
    every serialized message, so getting it wrong would put a highlighted button
    on someone who never pressed it."""
    ana = await new_user("Ana")
    ben = await new_user("Ben")
    room = await new_room()
    await add_member(room, ana)
    await add_member(room, ben)
    await sign_in(client, ana)
    await sign_in(other_client, ben)

    message_id = (await say(client, room))["id"]
    await _react(client, message_id)

    assert await _served_reactions(client, room, message_id) == [
        {"emoji": "👍", "count": 1, "you": True}
    ]
    assert await _served_reactions(other_client, room, message_id) == [
        {"emoji": "👍", "count": 1, "you": False}
    ]


async def test_an_outsider_cannot_react_to_a_message(
    client, other_client, say, new_user, new_room, add_member, sign_in
):
    """404 rather than 403: a stranger who can name a message id learns nothing
    about whether it exists (same rule as reading one)."""
    member = await new_user("Ana")
    outsider = await new_user("Mal")
    room = await new_room()
    await add_member(room, member)
    await sign_in(client, member)
    await sign_in(other_client, outsider)

    message_id = (await say(client, room))["id"]

    res = await _react(other_client, message_id)
    assert res.status_code == 404
    assert await _served_reactions(client, room, message_id) == []


async def test_a_promoted_anchor_reaches_people_outside_the_room(
    client, other_client, say, new_user, new_room, add_member, sign_in
):
    """Promotion is how a channel's conversation reaches people who aren't in
    it, and the card shows the anchor's reactions — and offers the buttons — to
    everyone the post reaches. Room membership alone would leave that audience
    with a row of buttons that silently do nothing, which is the defect this
    whole file exists for, one layer along."""
    member = await new_user("Ana")
    reader = await new_user("Ben")
    room = await new_room()
    await add_member(room, member)
    await sign_in(client, member)
    await sign_in(other_client, reader)

    said = await say(client, room, "Worth a wider look")
    promoted = await client.post(
        "/api/promotions",
        json={"title": "Worth a wider look", "room_id": str(room.id), "message_ids": [said["id"]]},
    )
    assert promoted.status_code == 201, await promoted.get_json()

    res = await _react(other_client, said["id"])
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["reactions"] == [{"emoji": "👍", "count": 1, "you": True}]


async def test_an_unknown_target_type_is_still_refused(
    client, new_user, sign_in
):
    """The list grew by one, not into anything with an id."""
    user = await new_user()
    await sign_in(client, user)
    res = await _react(client, "00000000-0000-0000-0000-000000000000", target_type="comment")
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_target_type"


async def _reactors(client, target_id: str, emoji: str = "👍", target_type: str = "message"):
    return await client.get(
        "/api/reactions/reactors",
        query_string={"target_type": target_type, "target_id": target_id, "emoji": emoji},
    )


async def test_who_reacted_names_them_oldest_first(pair, client, other_client, say):
    """The count says how many; this says who — and who is the half that decides
    whether the reader cares.

    Oldest first because the first person to react is the interesting one: they
    are who everybody after them agreed with.
    """
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    assert (await _react(other_client, message_id)).status_code == 200
    assert (await _react(client, message_id)).status_code == 200

    res = await _reactors(client, message_id)
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["emoji"] == "👍"
    assert [u["display_name"] for u in body["users"]] == ["Boris", "Ana"]


async def test_who_reacted_answers_per_emoji(pair, client, other_client, say):
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    await _react(other_client, message_id, "👍")
    await _react(client, message_id, "🎉")

    got = await (await _reactors(client, message_id, "🎉")).get_json()
    assert [u["display_name"] for u in got["users"]] == ["Ana"]


async def test_who_reacted_is_empty_for_an_emoji_nobody_used(pair, client, say):
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]

    got = await (await _reactors(client, message_id, "🔥")).get_json()
    assert got["users"] == []


async def test_who_reacted_needs_the_standing_to_read_it(
    client, other_client, say, new_user, new_room, add_member, sign_in
):
    """Names are more than a count, so this cannot be the weaker check: an
    outsider holding a message id would otherwise learn who is in a room."""
    member = await new_user("Ana")
    outsider = await new_user("Mallory")
    room = await new_room()
    await add_member(room, member)
    await sign_in(client, member)
    await sign_in(other_client, outsider)
    message_id = (await say(client, room))["id"]
    await _react(client, message_id)

    res = await _reactors(other_client, message_id)
    assert res.status_code == 404


async def test_who_reacted_drops_somebody_you_blocked(pair, client, other_client, say):
    """The same rule the COUNT already follows: a blocked member must not keep
    appearing under the viewer's words."""
    ana, boris, room = pair
    message_id = (await say(client, room))["id"]
    await _react(other_client, message_id)
    assert (await client.put(f"/api/blocks/{boris.id}")).status_code == 200

    got = await (await _reactors(client, message_id)).get_json()
    assert got["users"] == []
