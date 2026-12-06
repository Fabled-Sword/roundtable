"""Sending and reading messages, end to end.

Both behaviours here were reported by the operator and fixed without a test that
could see the whole path. `tests/test_doc_body.py` proves the empty-body gate as
a pure function, but not that the send route consults it; redaction is decided
per viewer while serializing rows, which needs rows and two viewers.
"""
import pytest

pytestmark = pytest.mark.integration


async def test_a_message_with_a_body_is_stored_and_served(
    client, doc, new_user, new_room, add_member, sign_in
):
    user = await new_user("Ana")
    room = await new_room()
    await add_member(room, user)
    await sign_in(client, user)

    res = await client.post(
        f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc("Kickoff at six")}
    )
    assert res.status_code == 201, await res.get_json()
    sent = await res.get_json()
    assert "Kickoff at six" in sent["body_html"]

    listed = await client.get(f"/api/chat/rooms/{room.id}/messages")
    assert listed.status_code == 200
    items = (await listed.get_json())["items"]
    assert [m["id"] for m in items] == [sent["id"]]


async def test_a_bodyless_message_is_refused(
    client, doc, new_user, new_room, add_member, sign_in
):
    """The defect: a message arrived with nothing in it. A composer whose guard
    slips submits one empty paragraph — structurally a valid doc, visibly
    nothing — so the gate has to be on the server, and this proves the send route
    is behind it."""
    user = await new_user()
    room = await new_room()
    await add_member(room, user)
    await sign_in(client, user)

    empty_doc = {"type": "doc", "content": [{"type": "paragraph"}]}
    res = await client.post(
        f"/api/chat/rooms/{room.id}/messages", json={"body_json": empty_doc}
    )
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "empty_body"

    whitespace = await client.post(
        f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc("   ")}
    )
    assert whitespace.status_code == 400

    listed = await client.get(f"/api/chat/rooms/{room.id}/messages")
    assert (await listed.get_json())["items"] == []


async def test_a_removed_body_reaches_its_author_but_not_another_member(
    client, other_client, doc, new_user, new_room, add_member, sign_in
):
    """A removed message stays in the timeline as a tombstone for everyone, but
    its body is only for the author (and moderators), who may restore it.

    The body is redacted server-side rather than hidden by the client — hiding it
    in the client would be a view-source away from being no protection at all,
    which is the whole reason this assertion is about the wire and not the UI.
    """
    author = await new_user("Ana")
    onlooker = await new_user("Ben")
    room = await new_room()
    await add_member(room, author)
    await add_member(room, onlooker)
    await sign_in(client, author)
    await sign_in(other_client, onlooker)

    sent = await (
        await client.post(
            f"/api/chat/rooms/{room.id}/messages",
            json={"body_json": doc("Something regrettable")},
        )
    ).get_json()
    removed = await client.delete(f"/api/chat/messages/{sent['id']}")
    assert removed.status_code == 200

    mine = (await (await client.get(f"/api/chat/rooms/{room.id}/messages")).get_json())["items"][0]
    assert mine["removed"] is True
    assert "Something regrettable" in mine["body_html"]

    theirs = (
        await (await other_client.get(f"/api/chat/rooms/{room.id}/messages")).get_json()
    )["items"][0]
    assert theirs["id"] == mine["id"]
    assert theirs["removed"] is True
    assert theirs["body_html"] == ""
