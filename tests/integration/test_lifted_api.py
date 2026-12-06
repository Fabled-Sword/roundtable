"""What the community kept of what somebody said.

The profile is the browsable home for a member's contribution, and promotion
changed what that means: a post
is now a promotion of a stretch of CONVERSATION, made by somebody else. So the
profile lists promotions that hold something the member said.

Two things carry real risk and get the weight here. The visibility filter —
without it a public profile would surface private spaces' transcripts, which is
the same bug test_promotion_visibility was written for. And which messages
count: only the ones the promotion holds, not everything said near them.
"""
import uuid

import pytest

pytestmark = pytest.mark.integration


async def _lifted_ids(client, user) -> list[str]:
    res = await client.get(f"/api/users/{user.id}/lifted")
    assert res.status_code == 200, await res.get_json()
    return [p["id"] for p in (await res.get_json())["items"]]


async def test_a_members_words_appear_on_their_own_profile(pair, say, promote, client, other_client):
    """The whole point: Boris lifts a stretch of Ana's conversation, and it
    shows up as hers even though he made the post."""
    ana, boris, room = pair
    said = await say(client, room, "The bridge is out until Thursday")
    post_id = await promote(other_client, room, said["id"])
    assert post_id in await _lifted_ids(client, ana)


async def test_it_is_attributed_to_everybody_who_spoke_in_the_stretch(
    pair, say, promote, client, other_client,
):
    """A promoted stretch is usually a CONVERSATION. Listing it on both profiles
    is right — it was a thing they did together — which is exactly why the
    section is headed by what the community kept rather than by what either of
    them filed."""
    ana, boris, room = pair
    said = await say(client, room, "Shall we move it to Thursday?")
    await say(other_client, room, "Thursday works")
    post_id = await promote(other_client, room, said["id"])
    assert post_id in await _lifted_ids(client, ana)
    assert post_id in await _lifted_ids(client, boris)


async def test_one_promotion_is_listed_once_however_much_they_said(
    pair, say, promote, client, other_client,
):
    """The dedupe. A join to `messages` would list a promotion once per message
    of theirs inside it; the query uses EXISTS, so one row per post falls out
    structurally rather than needing a DISTINCT somebody has to remember."""
    ana, boris, room = pair
    said = await say(client, room, "One")
    await say(client, room, "Two")
    await say(client, room, "Three")
    post_id = await promote(other_client, room, said["id"])
    assert (await _lifted_ids(client, ana)).count(post_id) == 1


async def test_somebody_who_said_nothing_in_the_stretch_is_not_credited(
    pair, new_user, say, promote, client, other_client,
):
    ana, boris, room = pair
    said = await say(client, room, "Just me talking")
    await promote(other_client, room, said["id"])
    bystander = await new_user("Nobody")
    assert await _lifted_ids(client, bystander) == []


async def test_a_private_spaces_conversation_stays_out_of_a_strangers_view(
    new_user, new_group, new_room, add_member, add_group_member, sign_in,
    say, promote, client, other_client,
):
    """The reason this reading was safe to build at all.

    A promotion inherits its room's space, so a space's channel becomes a group
    post — and `readable_by` is what keeps it from a non-member. Without that
    predicate a PUBLIC profile page would hand out private transcripts, which is
    the bug test_promotion_visibility exists for, reached through a new door.
    """
    ana = await new_user("Ana")
    outsider = await new_user("Ben")
    group = await new_group("The Homies", visibility="private")
    room = await new_room("general", group=group)
    await add_group_member(group, ana, role="owner")
    await add_member(room, ana)
    await sign_in(client, ana)
    await sign_in(other_client, outsider)

    said = await say(client, room, "Members only, this")
    post_id = await promote(client, room, said["id"])

    # Ana can see it on her own profile...
    assert post_id in await _lifted_ids(client, ana)
    # ...and Ben, looking at the same profile, cannot.
    assert post_id not in await _lifted_ids(other_client, ana)


async def test_talking_in_a_different_room_does_not_credit_them(
    pair, new_room, add_member, say, promote, client, other_client,
):
    """Only the promoted messages credit anyone: talking at the same time in
    another room does not put you in this room's promotion."""
    ana, boris, room = pair
    elsewhere = await new_room("lobby")
    await add_member(elsewhere, ana)
    said = await say(other_client, room, "Boris, in here")
    post_id = await promote(other_client, room, said["id"])
    await say(client, elsewhere, "Ana, over there")
    assert post_id not in await _lifted_ids(client, ana)
    assert post_id in await _lifted_ids(client, boris)


async def test_a_deleted_promotion_stops_being_listed(pair, say, promote, client, other_client):
    ana, boris, room = pair
    said = await say(client, room, "Say something quotable")
    post_id = await promote(other_client, room, said["id"])
    assert (await other_client.delete(f"/api/posts/{post_id}")).status_code in (200, 204)
    assert post_id not in await _lifted_ids(client, ana)


async def test_an_unknown_member_is_a_miss(pair, client):
    # `pair` for the sign-in, not for the room: an unauthenticated client gets
    # 401 from the guard before the route can answer 404, which is what this
    # test caught about itself.
    res = await client.get(f"/api/users/{uuid.uuid4()}/lifted")
    assert res.status_code == 404


async def test_a_member_nobody_has_promoted_gets_an_empty_list_not_an_error(
    pair, say, client,
):
    """The ordinary case, and the one the empty state is written for: plenty of
    members talk every day in channels nobody promotes."""
    ana, boris, room = pair
    await say(client, room, "Nobody lifts this")
    assert await _lifted_ids(client, ana) == []
