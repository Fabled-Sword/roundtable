"""Forwarding a message: whose words they are, and whose they stay.

A forward is a snapshot the SERVER writes. The tests that matter here are the
ones about what a client is not allowed to assert — because the whole feature is
attribution, and attribution a request could supply would be worthless.
"""
import pytest

pytestmark = pytest.mark.integration


def _forward_doc(message_id, *, note: str = "", **forged):
    """What a client sends to forward: an id, and nothing else that is trusted.

    `forged` lets a test add the attrs a well-behaved client never sends, so the
    suite can prove they are ignored rather than taken.
    """
    content = [{"type": "forwardedMessage", "attrs": {"messageId": str(message_id), **forged}}]
    if note:
        content.insert(0, {"type": "paragraph", "content": [{"type": "text", "text": note}]})
    return {"type": "doc", "content": content}


async def _send_doc(client, room, doc):
    return await client.post(f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc})


async def _forward(client, room, message_id, **kw):
    res = await _send_doc(client, room, _forward_doc(message_id, **kw))
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


def _card(message: dict) -> dict:
    """The forward node as it was STORED, which is what every reader gets."""
    nodes = [
        n for n in message["body_json"]["content"] if n.get("type") == "forwardedMessage"
    ]
    assert nodes, message["body_json"]
    return nodes[0]["attrs"]


async def test_forwarding_carries_the_words_and_says_whose_they_are(
    pair, new_room, add_member, client, other_client, say
):
    ana, boris, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    said = await say(other_client, source, "the projector is in the cupboard")

    forwarded = await _forward(client, elsewhere, said["id"])
    card = _card(forwarded)
    assert card["excerpt"] == "the projector is in the cupboard"
    assert card["authorName"] == "Boris"
    assert card["roomName"] == "general"
    assert card["messageId"] == said["id"]
    # Links back to where it was said, so the quotation is checkable.
    assert f'href="/rooms/{source.id}?m={said["id"]}"' in forwarded["body_html"]


async def test_a_client_cannot_put_words_in_somebody_elses_mouth(
    pair, new_room, add_member, client, other_client, say
):
    """The forgery this feature would otherwise ship: a card with Boris's name
    on it and text the sender wrote."""
    ana, _, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    said = await say(other_client, source, "the projector is in the cupboard")

    forwarded = await _forward(
        client,
        elsewhere,
        said["id"],
        excerpt="I have never liked any of you",
        authorName="Somebody Else",
        roomName="#nowhere",
    )
    card = _card(forwarded)
    assert card["excerpt"] == "the projector is in the cupboard"
    assert card["authorName"] == "Boris"
    assert card["roomName"] == "general"


async def test_editing_cannot_rewrite_a_quotation_either(
    pair, new_room, add_member, client, other_client, say
):
    """The same forgery through the back door.

    Keeping a snapshot because the REQUEST looked resolved was the first cut's
    bug: a client could send the excerpt it wanted and be waved through as
    already done. The stored body is the only authority, so an edit that changes
    the words in a card it already carries changes nothing.
    """
    ana, _, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    said = await say(other_client, source, "the projector is in the cupboard")
    forwarded = await _forward(client, elsewhere, said["id"])

    res = await client.put(
        f"/api/chat/messages/{forwarded['id']}",
        json={"body_json": {"type": "doc", "content": [
            {
                "type": "forwardedMessage",
                "attrs": {
                    "messageId": said["id"],
                    "excerpt": "I have never liked any of you",
                    "authorName": "Somebody Else",
                },
            },
        ]}},
    )
    assert res.status_code == 200, await res.get_json()
    card = _card(await res.get_json())
    assert card["excerpt"] == "the projector is in the cupboard"
    assert card["authorName"] == "Boris"


async def test_you_cannot_forward_out_of_a_room_you_are_not_in(
    pair, new_room, add_member, client, other_client, say
):
    """The one access check there is, and it is on the FORWARDER."""
    ana, boris, _ = pair
    private = await new_room("theirs")
    await add_member(private, boris)  # Ana is not a member
    mine = await new_room("mine")
    await add_member(mine, ana)
    said = await say(other_client, private, "not for you")

    forwarded = await _forward(client, mine, said["id"], note="look at this")
    card = _card(forwarded)
    assert card["messageId"] is None
    assert card["excerpt"] == ""
    # Dropped from the rendered body entirely rather than left as an empty card.
    assert "forward-card" not in forwarded["body_html"]
    assert "not for you" not in forwarded["body_html"]


async def test_readers_are_not_checked_only_the_forwarder(
    pair, new_room, add_member, new_user, sign_in, app, client, other_client, say
):
    """Forwarding IS the authorisation. Carla reads the
    quotation without ever being in the room it came from."""
    ana, _, source = pair
    elsewhere = await new_room("planning")
    carla = await new_user("Carla")
    await add_member(elsewhere, ana)
    await add_member(elsewhere, carla)

    said = await say(other_client, source, "the projector is in the cupboard")
    await _forward(client, elsewhere, said["id"])

    carla_client = app.test_client()
    await sign_in(carla_client, carla)
    res = await carla_client.get(f"/api/chat/rooms/{elsewhere.id}/messages")
    assert res.status_code == 200, await res.get_json()
    got = (await res.get_json())["items"][0]
    assert _card(got)["excerpt"] == "the projector is in the cupboard"


async def test_a_forward_is_a_snapshot_and_does_not_follow_an_edit(
    pair, new_room, add_member, client, other_client, say
):
    ana, _, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    said = await say(other_client, source, "the projector is in the cupboard")
    forwarded = await _forward(client, elsewhere, said["id"])

    res = await other_client.put(
        f"/api/chat/messages/{said['id']}",
        json={"body_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "actually it is in the van"}]},
        ]}},
    )
    assert res.status_code == 200, await res.get_json()

    again = await client.get(f"/api/chat/rooms/{elsewhere.id}/messages")
    stored = (await again.get_json())["items"][0]
    assert _card(stored)["excerpt"] == "the projector is in the cupboard"
    assert _card(forwarded)["excerpt"] == "the projector is in the cupboard"


async def test_a_forward_survives_the_original_being_deleted(
    pair, new_room, add_member, client, other_client, say
):
    """The consequence of choosing snapshot over reference, stated as a test so
    nobody later reads it as a bug."""
    ana, _, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    said = await say(other_client, source, "the projector is in the cupboard")
    await _forward(client, elsewhere, said["id"])

    res = await other_client.delete(f"/api/chat/messages/{said['id']}")
    assert res.status_code in (200, 204), await res.get_json()

    again = await client.get(f"/api/chat/rooms/{elsewhere.id}/messages")
    stored = (await again.get_json())["items"][0]
    assert _card(stored)["excerpt"] == "the projector is in the cupboard"


async def test_a_forward_alone_is_a_message(pair, new_room, add_member, client, other_client, say):
    """It carries no text of its own, and `_CONTENT_NODE_TYPES` is what stops
    that reading as an empty body — the trap that comment warns about."""
    ana, _, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    said = await say(other_client, source, "the projector is in the cupboard")
    res = await _send_doc(client, elsewhere, _forward_doc(said["id"]))
    assert res.status_code == 201, await res.get_json()


async def test_one_forward_is_full_and_several_go_compact(
    pair, new_room, add_member, client, other_client, say
):
    """Automatic sizing, decided per document."""
    ana, _, source = pair
    elsewhere = await new_room("planning")
    await add_member(elsewhere, ana)
    first = await say(other_client, source, "one")
    second = await say(other_client, source, "two")

    alone = await _forward(client, elsewhere, first["id"])
    assert "forward-card--compact" not in alone["body_html"]

    both = await _send_doc(client, elsewhere, {"type": "doc", "content": [
        {"type": "forwardedMessage", "attrs": {"messageId": first["id"]}},
        {"type": "forwardedMessage", "attrs": {"messageId": second["id"]}},
    ]})
    assert both.status_code == 201, await both.get_json()
    assert (await both.get_json())["body_html"].count("forward-card--compact") == 2
