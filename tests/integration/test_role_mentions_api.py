"""Who a `@role` actually reaches.

There is no `@everyone`/`@here`, and role mentions stay. What makes that safe
is not a capability gate — it is that the audience is bounded three ways, and
every one of those bounds already existed. So these tests are about the
INTERSECTION: a role mention must not be a way around a notify level, a block,
or an operator's decision that a role isn't mentionable.

The expansion happens at build time (content/compose.py) precisely so those rules
apply unchanged. These prove they still do.
"""
import uuid

import pytest

from roundtable.models import async_session
from roundtable.models.block import Block
from roundtable.models.chat import RoomMember
from roundtable.models.role import Role
from sqlalchemy import update

pytestmark = pytest.mark.integration


async def _set_level(room, user, level: str) -> None:
    async with async_session() as db:
        await db.execute(
            update(RoomMember)
            .where(RoomMember.room_id == room.id, RoomMember.user_id == user.id)
            .values(notify_level=level)
        )
        await db.commit()


async def _ping_role(client, room, role: Role):
    """Send a message whose only content is `@role`."""
    res = await client.post(
        f"/api/chat/rooms/{room.id}/messages",
        json={"body_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [
                {"type": "roleMention", "attrs": {"id": str(role.id), "label": role.name}},
            ]},
        ]}},
    )
    assert res.status_code == 201, await res.get_json()
    return await res.get_json()


@pytest.fixture
async def room_of_two(new_user, new_room, add_member, sign_in, client, other_client):
    """Ana holds the role and reads on `client`; Boris does the pinging."""
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    room = await new_room("general")
    await add_member(room, ana)
    await add_member(room, boris)
    await sign_in(client, ana)
    await sign_in(other_client, boris)
    return ana, boris, room


async def test_a_role_mention_reaches_the_roles_members(room_of_two, client, other_client, notifications, new_role, grant_role):
    ana, _, room = room_of_two
    role = await new_role()
    await grant_role(role, ana)

    await _ping_role(other_client, room, role)

    assert [n["kind"] for n in await notifications(client)] == ["mention"]


async def test_it_renders_as_the_roles_own_chip(room_of_two, other_client, new_role):
    _, _, room = room_of_two
    role = await new_role()

    sent = await _ping_role(other_client, room, role)

    assert 'class="mention mention--role"' in sent["body_html"]
    # Off the role itself, not a literal. The claim is "the chip wears the
    # role's own name", and spelling that name twice only tests the spelling.
    assert f"@{role.name}" in sent["body_html"]


async def test_someone_not_in_the_role_is_not_reached(room_of_two, client, other_client, notifications, new_role):
    """The bound that makes this not-an-everyone: membership of the role."""
    _, _, room = room_of_two
    role = await new_role()
    # Nobody granted it.

    await _ping_role(other_client, room, role)

    assert await notifications(client) == []


async def test_a_none_level_member_still_hears_nothing(room_of_two, client, other_client, notifications, new_role, grant_role):
    """`none` means none, even for this — the setting would be worthless if a
    role mention could route around it."""
    ana, _, room = room_of_two
    role = await new_role()
    await grant_role(role, ana)
    await _set_level(room, ana, "none")

    await _ping_role(other_client, room, role)

    assert await notifications(client) == []


async def test_a_mentions_level_member_does_hear_it(room_of_two, client, other_client, notifications, new_role, grant_role):
    """The other half of the same rule: being addressed by role IS being
    addressed, which is the whole point of the feature."""
    ana, _, room = room_of_two
    role = await new_role()
    await grant_role(role, ana)
    await _set_level(room, ana, "mentions")

    await _ping_role(other_client, room, role)

    assert len(await notifications(client)) == 1


async def test_a_block_survives_a_role_mention(room_of_two, client, other_client, notifications, new_role, grant_role):
    """Otherwise `@role` is a way to reach someone who asked not to hear from
    you — which would make the block worth less than nothing."""
    ana, boris, room = room_of_two
    role = await new_role()
    await grant_role(role, ana)
    async with async_session() as db:
        db.add(Block(blocker_id=ana.id, blocked_id=boris.id))
        await db.commit()

    await _ping_role(other_client, room, role)

    assert await notifications(client) == []


async def test_an_unmentionable_role_reaches_nobody(room_of_two, client, other_client, notifications, new_role, grant_role):
    """The operator's switch, and the reason `@everyone` staying out of the
    product is enforceable rather than a convention."""
    ana, _, room = room_of_two
    role = await new_role("Members", mentionable=False)
    await grant_role(role, ana)

    sent = await _ping_role(other_client, room, role)

    assert await notifications(client) == []
    # …and it degrades to plain text, indistinguishable from a deleted role.
    assert "mention--role" not in sent["body_html"]


async def test_being_named_and_in_the_role_is_still_one_notification(
    room_of_two, client, other_client, notifications, new_role, grant_role
):
    ana, _, room = room_of_two
    role = await new_role()
    await grant_role(role, ana)

    res = await other_client.post(
        f"/api/chat/rooms/{room.id}/messages",
        json={"body_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [
                {"type": "mention", "attrs": {"id": str(ana.id), "label": "Ana"}},
                {"type": "roleMention", "attrs": {"id": str(role.id), "label": role.name}},
            ]},
        ]}},
    )
    assert res.status_code == 201

    assert len(await notifications(client)) == 1


async def test_a_role_that_does_not_exist_is_harmless(room_of_two, client, other_client, notifications):
    _, _, room = room_of_two
    ghost = Role(id=uuid.uuid4(), name="Ghosts", color="#000")

    sent = await _ping_role(other_client, room, ghost)

    assert await notifications(client) == []
    assert "mention--role" not in sent["body_html"]


async def test_the_picker_offers_roles_before_people(room_of_two, client, new_role):
    """Few roles, many people — a role would otherwise be pushed off the end by
    the names that matched, and a feature nobody sees offered is a feature
    nobody knows exists."""
    await new_role("Moderators")

    res = await client.get("/api/mentions/search?q=mod")
    assert res.status_code == 200
    items = (await res.get_json())["items"]

    assert items[0]["type"] == "role"
    assert items[0]["label"] == "Moderators"


async def test_the_picker_hides_an_unmentionable_role(room_of_two, client, new_role):
    await new_role("Members", mentionable=False)

    res = await client.get("/api/mentions/search?q=member")
    assert (await res.get_json())["items"] == []
