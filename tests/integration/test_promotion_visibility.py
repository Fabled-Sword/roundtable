"""Who a promoted card reaches.

A post IS a promotion of a channel's conversation, so its audience is that
channel's space: a group's channel reaches that group's MEMBERS.
Every read path has to agree about that, because a rule enforced in
four places out of five is not a rule — and three of these paths did not enforce
it at all.

Written against a real database on purpose. The predicate is SQL, the row-level
check is a query, and the thing being protected is a transcript that only exists
once there are rows to protect.
"""
import pytest

pytestmark = pytest.mark.integration


async def _promote(client, room, doc, title: str = "What we decided", **extra) -> dict:
    said = await client.post(
        f"/api/chat/rooms/{room.id}/messages", json={"body_json": doc("Members only, this")}
    )
    assert said.status_code == 201, await said.get_json()
    payload = {
        "title": title,
        "room_id": str(room.id),
        "message_ids": [(await said.get_json())["id"]],
        **extra,
    }
    res = await client.post("/api/promotions", json=payload)
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


async def _feed_ids(client) -> list[str]:
    res = await client.get("/api/posts")
    assert res.status_code == 200
    return [p["id"] for p in (await res.get_json())["items"]]


async def _search_ids(client, term: str) -> list[str]:
    res = await client.get(f"/api/search?q={term}&type=posts")
    assert res.status_code == 200
    return [p["id"] for p in (await res.get_json())["items"]]


@pytest.mark.parametrize("visibility", ["private", "public"])
async def test_a_group_promotion_does_not_reach_a_non_member(
    client, other_client, doc, new_user, new_room, new_group,
    add_member, add_group_member, sign_in, visibility,
):
    """Both visibilities, because they used to differ and that was the bug.

    `visibility` decides who can find a group exists; it never decided who may
    read what was said inside it. A public group's stream was readable by anyone
    signed in, which made "listed in the directory" mean "transcripts readable
    by the whole instance".
    """
    insider = await new_user("Ana")
    outsider = await new_user("Ben")
    group = await new_group(visibility=visibility)
    await add_group_member(group, insider)
    room = await new_room("planning", group=group)
    await add_member(room, insider)
    await sign_in(client, insider)
    await sign_in(other_client, outsider)

    post = await _promote(client, room, doc, title="Kickoff plan")

    # Every way in, one at a time.
    permalink = await other_client.get(f"/api/posts/{post['id']}")
    assert permalink.status_code == 404
    assert post["id"] not in await _feed_ids(other_client)
    assert post["id"] not in await _search_ids(other_client, "Kickoff")
    stream = await other_client.get(f"/api/posts?group={group.id}")
    assert stream.status_code == 403
    history = await other_client.get(f"/api/history/post/{post['id']}")
    assert history.status_code == 404


async def test_a_member_reads_it_everywhere_a_non_member_cannot(
    client, doc, new_user, new_room, new_group, add_member, add_group_member, sign_in
):
    insider = await new_user("Ana")
    group = await new_group()
    await add_group_member(group, insider)
    room = await new_room("planning", group=group)
    await add_member(room, insider)
    await sign_in(client, insider)

    post = await _promote(client, room, doc, title="Kickoff plan")

    assert (await client.get(f"/api/posts/{post['id']}")).status_code == 200
    assert post["id"] in await _feed_ids(client)
    assert post["id"] in await _search_ids(client, "Kickoff")
    assert (await client.get(f"/api/posts?group={group.id}")).status_code == 200


async def test_a_main_space_promotion_still_reaches_the_community(
    client, other_client, doc, new_user, new_room, add_member, sign_in
):
    """The rule is about a group's channels. A channel in the main space has no
    narrower audience to inherit, so its promotions stay everyone's."""
    speaker = await new_user("Ana")
    anyone = await new_user("Ben")
    room = await new_room("general")
    await add_member(room, speaker)
    await sign_in(client, speaker)
    await sign_in(other_client, anyone)

    post = await _promote(client, room, doc, title="Kickoff plan")

    assert (await other_client.get(f"/api/posts/{post['id']}")).status_code == 200
    assert post["id"] in await _feed_ids(other_client)


async def test_an_announcement_is_the_deliberate_way_out_of_a_group(
    client, other_client, doc, new_user, new_room, new_group,
    add_member, add_group_member, sign_in,
):
    """The one arm that crosses the boundary, and it is meant to.

    Announcing reaches the whole community by design, which is
    why setting it takes the `moderate_content` capability rather than ownership
    of the group — anyone can own a group by creating one. Pinned here so the
    visibility tightening above cannot quietly take the feature with it.
    """
    announcer = await new_user("Ana", is_admin=True)
    outsider = await new_user("Ben")
    group = await new_group(visibility="private")
    await add_group_member(group, announcer)
    room = await new_room("planning", group=group)
    await add_member(room, announcer)
    await sign_in(client, announcer)
    await sign_in(other_client, outsider)

    post = await _promote(client, room, doc, title="Kickoff plan", is_announcement=True)

    assert (await other_client.get(f"/api/posts/{post['id']}")).status_code == 200
    assert post["id"] in await _feed_ids(other_client)
    # Still not a way into the rest of the group's stream.
    assert (await other_client.get(f"/api/posts?group={group.id}")).status_code == 403


async def test_a_permalink_needs_a_session_at_all(
    client, doc, new_user, new_room, add_member, sign_in, app
):
    """This route had no auth decorator: a post id was enough for anyone on the
    internet to read the conversation behind it."""
    speaker = await new_user("Ana")
    room = await new_room("general")
    await add_member(room, speaker)
    await sign_in(client, speaker)
    post = await _promote(client, room, doc)

    stranger = app.test_client()
    assert (await stranger.get(f"/api/posts/{post['id']}")).status_code == 401
