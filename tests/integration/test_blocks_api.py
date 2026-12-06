"""What a block actually reaches.

A block that holds in the transcript but leaks in search, or in a reply excerpt,
or in a notification, is worse than no block at all: the member believed they
were done with this person and then met them somewhere they weren't braced for.
So these tests are less about the block list than about the places it has to be
consulted — one test per leak.

The block is ONE-WAY. The blocked member's experience is
asserted to be unchanged, because that is the design and not an oversight.
"""
import pytest

pytestmark = pytest.mark.integration


async def _block(client, user):
    res = await client.put(f"/api/blocks/{user.id}")
    assert res.status_code == 200, await res.get_json()


async def _messages(client, room):
    res = await client.get(f"/api/chat/rooms/{room.id}/messages")
    assert res.status_code == 200, await res.get_json()
    return (await res.get_json())["items"]


async def test_a_blocked_members_message_becomes_a_tombstone_not_a_gap(
    pair, client, other_client, say
):
    """A gap would leave the replies around it reading as non-sequiturs."""
    _, boris, room = pair
    await say(other_client, room, "something Ana would rather not read")
    await _block(client, boris)

    items = await _messages(client, room)

    assert len(items) == 1, "the message is still there"
    assert items[0]["blocked"] is True
    assert items[0]["body_html"] == ""
    # The name and picture go too: a row reading "Blocked message" over their
    # face delivers the person several times a screen.
    assert items[0]["author"] is None


async def test_the_blocked_member_sees_no_change_at_all(pair, client, other_client, say):
    """One-way is the design. Being blocked must not be detectable."""
    _, boris, room = pair
    await say(client, room, "Ana speaking")
    await _block(client, boris)

    items = await _messages(other_client, room)

    assert [i["blocked"] for i in items] == [False]
    assert items[0]["body_html"] != ""
    assert items[0]["author"] is not None


async def test_a_reply_excerpt_does_not_smuggle_the_words_back(pair, client, other_client, say):
    """The excerpt is the one place a hidden message is quoted into the
    transcript anyway."""
    _, boris, room = pair
    original = await say(other_client, room, "the words themselves")
    await _block(client, boris)
    await say(client, room, "replying", reply_to=original["id"])

    items = await _messages(client, room)
    reply = next(i for i in items if i.get("reply_to"))

    assert reply["reply_to"]["excerpt"] == "blocked message"
    assert "the words themselves" not in str(reply["reply_to"])


async def test_their_reaction_leaves_the_count_entirely(pair, client, other_client, say):
    """The count is the only part of a reaction most viewers ever see, so
    leaving it in lets them keep tapping and be felt every time."""
    _, boris, room = pair
    mine = await say(client, room, "mine")
    res = await other_client.post(
        "/api/reactions",
        json={"target_type": "message", "target_id": mine["id"], "emoji": "👍"},
    )
    assert res.status_code in (200, 201), await res.get_json()

    assert (await _messages(client, room))[0]["reactions"], "visible before the block"

    await _block(client, boris)
    assert (await _messages(client, room))[0]["reactions"] == []


async def test_a_mention_from_a_blocked_member_does_not_notify(pair, client, other_client):
    ana, boris, room = pair
    await _block(client, boris)
    res = await other_client.post(
        f"/api/chat/rooms/{room.id}/messages",
        json={"body_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [
                {"type": "mention", "attrs": {"id": str(ana.id), "label": "Ana"}},
            ]},
        ]}},
    )
    assert res.status_code == 201, await res.get_json()

    res = await client.get("/api/notifications")
    assert res.status_code == 200
    assert (await res.get_json())["items"] == []


async def _search(client, term: str, kind: str) -> dict:
    res = await client.get(f"/api/search?q={term}&type={kind}")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def test_search_drops_them_rather_than_tombstoning(pair, client, other_client, say):
    """A tombstone earns its place in a transcript; in a list of results it is a
    row saying only "someone you blocked matched your search".

    The total matters as much as the page. This endpoint pages by offset and
    puts a count in its "see all" header, so a filter applied to the rows after
    the database chose them would leave a header advertising matches no amount
    of paging could reach.
    """
    _, boris, room = pair
    await say(other_client, room, "pumpernickel")
    await _block(client, boris)

    found = await _search(client, "pumpernickel", "messages")
    assert found["items"] == []
    assert found["total"] == 0


async def test_they_are_still_findable_as_a_person(pair, client, other_client):
    """A block hides what somebody says, not that they exist.

    The counterpart to the two tests around it, and the reason they are not one
    rule applied five times: hide the person as well and the block becomes the
    only action in the app you cannot undo by going to look for whoever you took
    it against. The @mention picker does drop them — but picking a name there
    ADDRESSES that person, which is the thing being blocked. Finding them here
    only shows you a profile.
    """
    _, boris, _ = pair
    await _block(client, boris)

    found = await _search(client, "Boris", "people")

    assert [i["id"] for i in found["items"]] == [str(boris.id)]
    assert found["total"] == 1


async def test_a_promotion_of_theirs_is_not_findable_either(
    pair, client, other_client, doc
):
    """The stream drops a blocked author's threads; search has to agree, or the
    block holds in the one place the member looks and leaks in the other."""
    _, boris, room = pair
    said = await other_client.post(
        f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc("about the bread")}
    )
    assert said.status_code == 201, await said.get_json()
    promoted = await other_client.post(
        "/api/promotions",
        json={
            "title": "pumpernickel, decided",
            "room_id": str(room.id),
            "message_ids": [(await said.get_json())["id"]],
        },
    )
    assert promoted.status_code == 201, await promoted.get_json()

    before = await _search(client, "pumpernickel", "posts")
    assert len(before["items"]) == 1

    await _block(client, boris)

    after = await _search(client, "pumpernickel", "posts")
    assert after["items"] == []
    assert after["total"] == 0


async def test_neither_of_them_can_open_a_new_dm(pair, client, other_client):
    """One-way for reading, but not for starting a private channel — otherwise
    the block is a rule the other person can ignore by picking another room."""
    ana, boris, _ = pair
    await _block(client, boris)

    mine = await client.post("/api/chat/rooms", json={"kind": "dm", "user_id": str(boris.id)})
    theirs = await other_client.post("/api/chat/rooms", json={"kind": "dm", "user_id": str(ana.id)})

    assert mine.status_code == 403
    assert theirs.status_code == 403


async def test_they_are_not_offered_as_someone_to_mention(pair, client, other_client):
    _, boris, _ = pair
    found = await (await client.get("/api/users/search?q=Boris")).get_json()
    assert [i["id"] for i in found["items"]] == [str(boris.id)]

    await _block(client, boris)

    after = await (await client.get("/api/users/search?q=Boris")).get_json()
    assert after["items"] == []


async def test_blocking_is_idempotent_and_reversible(pair, client):
    _, boris, _ = pair

    await _block(client, boris)
    await _block(client, boris)
    listing = await (await client.get("/api/blocks")).get_json()
    assert [i["id"] for i in listing["items"]] == [str(boris.id)]

    assert (await client.delete(f"/api/blocks/{boris.id}")).status_code == 200
    assert (await client.delete(f"/api/blocks/{boris.id}")).status_code == 200
    assert (await (await client.get("/api/blocks")).get_json())["items"] == []


async def test_you_cannot_block_yourself(pair, client):
    """It would quietly hide your own messages from you."""
    ana, _, _ = pair
    assert (await client.put(f"/api/blocks/{ana.id}")).status_code == 400


async def test_a_block_list_is_private_to_its_owner(pair, client, other_client):
    _, boris, _ = pair
    await _block(client, boris)

    assert (await (await other_client.get("/api/blocks")).get_json())["items"] == []
