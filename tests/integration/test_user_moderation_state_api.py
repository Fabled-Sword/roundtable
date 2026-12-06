"""Reading whether a member is suspended, without reading their email.

`POST /users/{id}/suspend` is gated on the `moderate_users` CAPABILITY, but the
only route that revealed suspension state was `GET /api/admin/users` — admin
only, and answering with `to_admin_dict`, which carries every member's email.
A delegated moderator could therefore suspend somebody and then had no way to
see that they already had.

Widening the list route would have handed the whole directory's email addresses
to every delegated moderator to fix a button, so this endpoint answers the
narrow question instead. These tests are mostly about what it must NOT return
and who must NOT reach it.
"""
import pytest

from roundtable.models import async_session
from roundtable.models.role import Role, RoleCapability, UserRole

pytestmark = pytest.mark.integration


async def _grant_capability(user, capability: str = "moderate_users") -> None:
    """Give [user] a role carrying [capability] — the delegated-moderator case,
    which is the whole reason this endpoint exists."""
    async with async_session() as db:
        role = Role(name=f"Mods {capability}", color="#B44")
        db.add(role)
        await db.flush()
        db.add(RoleCapability(role_id=role.id, capability=capability))
        db.add(UserRole(user_id=user.id, role_id=role.id))
        await db.commit()


async def _state(client, target):
    return await client.get(f"/api/admin/users/{target.id}/moderation")


async def test_delegated_moderator_can_read_it(new_user, sign_in, client):
    mod = await new_user("Mod")
    await _grant_capability(mod)
    await sign_in(client, mod)
    target = await new_user("Target")

    res = await _state(client, target)

    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["suspended_at"] is None
    assert body["suspended_until"] is None
    assert body["suspension_reason"] is None


async def test_it_answers_nothing_but_the_suspension(new_user, sign_in, client):
    """The point of the endpoint. If this ever grows a field, it has to be one
    somebody deciding a suspension needs — not one that merely came along.

    `cited` was the first addition to meet that bar (2026-08-21): a moderator
    reviewing another moderator's suspension needs to know what it answered, and
    that it answered NOTHING is the answer they most need. It carries the
    reported content and the rule named, never the reporter — this endpoint
    exists because the alternative leaked email addresses, so a field that
    identified people would be the same mistake in a new place."""
    mod = await new_user("Mod")
    await _grant_capability(mod)
    await sign_in(client, mod)
    target = await new_user("Target")

    body = await (await _state(client, target)).get_json()

    assert set(body) == {"suspended_at", "suspended_until", "suspension_reason", "cited"}
    assert body["cited"] is None


async def test_a_suspension_shows_with_its_reason(new_user, sign_in, client):
    mod = await new_user("Mod")
    await _grant_capability(mod)
    await sign_in(client, mod)
    target = await new_user("Target")

    suspended = await client.post(
        f"/api/admin/users/{target.id}/suspend",
        json={"reason": "kept posting the same link", "days": 3},
    )
    assert suspended.status_code == 200, await suspended.get_json()

    body = await (await _state(client, target)).get_json()

    assert body["suspended_at"] is not None
    assert body["suspended_until"] is not None
    assert body["suspension_reason"] == "kept posting the same link"


async def test_lifting_it_clears_the_state(new_user, sign_in, client):
    mod = await new_user("Mod")
    await _grant_capability(mod)
    await sign_in(client, mod)
    target = await new_user("Target")
    await client.post(f"/api/admin/users/{target.id}/suspend", json={"reason": "spam"})

    await client.post(f"/api/admin/users/{target.id}/unsuspend")

    body = await (await _state(client, target)).get_json()
    assert body["suspended_at"] is None
    assert body["suspension_reason"] is None


async def test_an_ordinary_member_is_refused(new_user, sign_in, client):
    """Suspension state is moderation state. Someone who cannot act on it has
    no business reading who is suspended."""
    nosy = await new_user("Nosy")
    await sign_in(client, nosy)
    target = await new_user("Target")

    assert (await _state(client, target)).status_code == 403


async def test_a_content_moderator_is_refused(new_user, sign_in, client):
    """`moderate_content` removes posts; `moderate_users` suspends people. The
    gate here is the one that matches the ACTION this state is read for."""
    mod = await new_user("Mod")
    await _grant_capability(mod, "moderate_content")
    await sign_in(client, mod)
    target = await new_user("Target")

    assert (await _state(client, target)).status_code == 403


async def test_an_unknown_member_is_not_found(new_user, sign_in, client):
    mod = await new_user("Mod")
    await _grant_capability(mod)
    await sign_in(client, mod)

    res = await client.get("/api/admin/users/00000000-0000-0000-0000-000000000000/moderation")

    assert res.status_code == 404
