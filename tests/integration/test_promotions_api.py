"""Promoting a stretch of a room, end to end.

Promotion is the only way anything enters the stream, and it is the app's most
expensive path to get wrong: when it 500'd the post and promotion
rows were already committed, so the failure left orphans behind and only the
response died. `tests/test_promotion_serialize.py` pins the call that broke;
these tests drive the route that makes the rows.
"""
import pytest

pytestmark = pytest.mark.integration


async def test_promoting_a_room_stretch_creates_a_post(
    client, say, new_user, new_room, add_member, sign_in
):
    user = await new_user("Ana")
    room = await new_room("planning")
    await add_member(room, user)
    await sign_in(client, user)

    said = await say(client, room, "Kickoff at six")

    res = await client.post(
        "/api/promotions",
        json={
            "title": "Kickoff plan",
            "room_id": str(room.id),
            "message_ids": [said["id"]],
            "tags": ["planning"],
        },
    )
    assert res.status_code == 201, await res.get_json()
    post = await res.get_json()

    assert post["tags"] == ["planning"]
    # A brand-new promotion carries no reactions. This is the field the bad
    # positional argument was trying to fill when the route 500'd.
    assert post["reactions"] == []
    # A lens onto the room, not a copy of it: the block names its origin and the
    # promoted messages ride along, read live.
    assert post["promotion"]["room_id"] == str(room.id)
    assert post["origin"] == {"room_id": str(room.id), "label": "planning"}
    assert [m["id"] for m in post["promotion"]["preview"]] == [said["id"]]


async def test_a_reply_in_the_promoted_range_carries_the_message_it_answers(
    client, say, new_user, new_room, add_member, sign_in
):
    """A promoted stretch is mostly replies, so a preview that renders them flat
    loses the shape of the exchange.

    The quoted excerpt is also the entity-decoding check: `body_html` is stored
    escaped, so an apostrophe survives the round trip only because the snapshot
    unescapes after stripping tags. Reading it back through the route is the one
    place both halves are proven together.
    """
    user = await new_user("Ana")
    room = await new_room("planning")
    await add_member(room, user)
    await sign_in(client, user)

    parent = await say(client, room, "I'm bringing the projector")
    reply = await say(client, room, "Then we're set", reply_to=parent["id"])

    res = await client.post(
        "/api/promotions",
        json={
            "title": "Kit",
            "room_id": str(room.id),
            "message_ids": [parent["id"], reply["id"]],
        },
    )
    assert res.status_code == 201, await res.get_json()
    preview = (await res.get_json())["promotion"]["preview"]

    quoted = next(m for m in preview if m["id"] == reply["id"])["reply_to"]
    assert quoted["id"] == parent["id"]
    assert quoted["excerpt"] == "I'm bringing the projector"
    assert quoted["author"]["display_name"] == "Ana"
    # The message being answered is itself promoted, and stays a plain line.
    assert next(m for m in preview if m["id"] == parent["id"])["reply_to"] is None


async def test_only_someone_in_the_room_can_promote_from_it(
    client, other_client, say, new_user, new_room, add_member, sign_in
):
    """You can only name a slice of a conversation you are actually in —
    otherwise promotion would be a way to republish a channel you were never
    admitted to."""
    member = await new_user("Ana")
    outsider = await new_user("Ben")
    room = await new_room("planning")
    await add_member(room, member)
    await sign_in(client, member)
    await sign_in(other_client, outsider)

    said = await say(client, room, "Members only")

    res = await other_client.post(
        "/api/promotions",
        json={"title": "Peek", "room_id": str(room.id), "message_ids": [said["id"]]},
    )
    assert res.status_code == 403


async def test_what_is_said_after_promoting_is_not_part_of_the_post(
    client, say, new_user, new_room, add_member, sign_in
):
    """A promotion holds the messages chosen when it was made. A later message
    in the room stays in the room; it does not grow the post."""
    user = await new_user("Ana")
    room = await new_room("planning")
    await add_member(room, user)
    await sign_in(client, user)

    said = await say(client, room, "Kickoff at six")
    res = await client.post(
        "/api/promotions",
        json={"title": "Kickoff", "room_id": str(room.id), "message_ids": [said["id"]]},
    )
    assert res.status_code == 201, await res.get_json()
    post_id = (await res.get_json())["id"]

    await say(client, room, "Unrelated: who has the keys?")
    post = await (await client.get(f"/api/posts/{post_id}")).get_json()
    assert post["promotion"]["message_ids"] == [said["id"]]
    assert [m["id"] for m in post["promotion"]["preview"]] == [said["id"]]


async def test_a_message_from_another_room_cannot_be_promoted_here(
    client, say, new_user, new_room, add_member, sign_in
):
    """Every promoted message must belong to the room named; otherwise a member
    of one room could lift words out of another into the stream."""
    user = await new_user("Ana")
    room = await new_room("planning")
    other = await new_room("lobby")
    await add_member(room, user)
    await add_member(other, user)
    await sign_in(client, user)

    here = await say(client, room, "In planning")
    there = await say(client, other, "In the lobby")
    res = await client.post(
        "/api/promotions",
        json={
            "title": "Mixed",
            "room_id": str(room.id),
            "message_ids": [here["id"], there["id"]],
        },
    )
    assert res.status_code == 404


async def test_the_suggestion_offers_the_messages_to_pick_from(
    client, say, new_user, new_room, add_member, sign_in
):
    """The promote dialog shows the suggested messages, ticked, among the
    channel's lines around them; every suggested one is among those shown."""
    user = await new_user("Ana")
    room = await new_room("planning")
    await add_member(room, user)
    await sign_in(client, user)

    first = await say(client, room, "Kickoff at six")
    second = await say(client, room, "Bring the projector")
    res = await client.get(f"/api/promotions/suggest?room={room.id}&message={second['id']}")
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    shown = [m["id"] for m in body["messages"]]
    assert shown == [first["id"], second["id"]]
    assert set(body["message_ids"]) <= set(shown)
