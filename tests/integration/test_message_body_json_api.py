"""The stored document, on the wire beside the rendered HTML.

An editor needs what a message IS, not what it looks like. The HTML keeps a
file's id but only an image's `src`, and a mention's handle rather than its user
id — so a body rebuilt from HTML is a guess, and guessing wrong deletes
somebody's picture. The phone rebuilt bodies exactly that way and silently
destroyed every mention, image and attachment in anything it edited (2771).

What matters here is that the doc travels AND that it is redacted wherever the
HTML is — it carries the same words, so anywhere the body is withheld this has
to be withheld too, or the redaction is theatre.
"""
import pytest

pytestmark = pytest.mark.integration


async def _messages(client, room):
    res = await client.get(f"/api/chat/rooms/{room.id}/messages")
    assert res.status_code == 200, await res.get_json()
    return (await res.get_json())["items"]


async def test_the_stored_document_rides_along(pair, client, say):
    _, _, room = pair
    await say(client, room, "the map is in the folder")
    body = (await _messages(client, room))[0]["body_json"]
    assert body is not None
    assert body["type"] == "doc"


async def test_it_is_the_document_the_message_was_made_from(pair, client, other_client):
    """Not a re-derivation of the HTML — the ids an editor needs are in it."""
    ana, _, room = pair
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "mention", "attrs": {"id": str(ana.id), "label": "Ana"}},
                    {"type": "text", "text": " look"},
                ],
            }
        ],
    }
    res = await other_client.post(f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc})
    assert res.status_code == 201, await res.get_json()
    body = (await _messages(client, room))[0]["body_json"]
    mention = body["content"][0]["content"][0]
    assert mention["type"] == "mention"
    # The USER ID, which the rendered HTML does not carry — it renders a handle.
    assert mention["attrs"]["id"] == str(ana.id)


async def test_a_blocked_author_sends_no_document_either(pair, client, other_client, say):
    """The tombstone withholds the words; the doc holds the same words."""
    _, boris, room = pair
    res = await client.put(f"/api/blocks/{boris.id}")
    assert res.status_code == 200, await res.get_json()
    await say(other_client, room, "something unwelcome")
    row = (await _messages(client, room))[0]
    assert row["blocked"] is True
    assert row["body_html"] == ""
    assert row["body_json"] is None


async def test_a_removed_message_withholds_its_document_from_everyone_else(
    pair, client, other_client, say
):
    """A deleted body reaches only its author and moderators. The doc has to
    follow the same rule, or the redaction is undone by the field beside it."""
    _, _, room = pair
    sent = await say(other_client, room, "never mind")
    res = await other_client.delete(f"/api/chat/messages/{sent['id']}")
    assert res.status_code in (200, 204), await res.get_json()
    row = next(m for m in await _messages(client, room) if m["id"] == sent["id"])
    assert row["removed"] is True
    assert row["body_html"] == ""
    assert row["body_json"] is None


async def test_its_author_still_gets_the_document_back(pair, other_client, say):
    """The author may restore what they removed, so they keep the body."""
    _, _, room = pair
    sent = await say(other_client, room, "never mind")
    await other_client.delete(f"/api/chat/messages/{sent['id']}")
    row = next(m for m in await _messages(other_client, room) if m["id"] == sent["id"])
    assert row["body_json"] is not None
