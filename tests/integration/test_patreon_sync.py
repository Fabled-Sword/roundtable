"""Patreon tiers carry over: a tier's space and role follow the pledge.

These drive `reconcile` with what Patreon would say (Patreon user id → the
tiers they are entitled to) against a real database, with no network. Ana has
linked her Patreon account (id "p-ana"); the "Supporter" tier grants a space
and a role.
"""
import pytest
from sqlalchemy import select

from roundtable.models import async_session
from roundtable.models.auth_provider import AuthProvider
from roundtable.models.external_identity import UserExternalIdentity
from roundtable.models.group import GroupMember
from roundtable.models.notification import Notification
from roundtable.models.patreon import PatreonTier
from roundtable.models.role import UserRole
from roundtable.patreon import api
from roundtable.patreon.sync import reconcile

pytestmark = pytest.mark.integration

SLUG = "patreon"


@pytest.fixture
async def setup(new_user, new_group, new_role):
    ana = await new_user("Ana")
    space = await new_group("Supporters")
    role = await new_role("Supporter")
    async with async_session() as db:
        db.add(AuthProvider(
            kind="patreon", slug=SLUG, display_name="Patreon",
            issuer="https://www.patreon.com", client_id="client-id",
        ))
        db.add(UserExternalIdentity(user_id=ana.id, provider=SLUG, subject="p-ana"))
        db.add(PatreonTier(tier_id="t-1", title="Supporter", amount_cents=500, group_id=space.id, role_id=role.id))
        db.add(PatreonTier(tier_id="t-free", title="Free", amount_cents=0))
        await db.commit()
    return ana, space, role


async def _sync(entitled: dict[str, set[str]]):
    async with async_session() as db:
        outcome = await reconcile(db, SLUG, entitled)
        await db.commit()
        return outcome


async def _holds(user, space, role) -> tuple[bool, bool]:
    async with async_session() as db:
        in_space = await db.scalar(
            select(GroupMember).where(GroupMember.group_id == space.id, GroupMember.user_id == user.id)
        )
        has_role = await db.scalar(
            select(UserRole).where(UserRole.role_id == role.id, UserRole.user_id == user.id)
        )
        return in_space is not None, has_role is not None


async def _told(user) -> list[str]:
    async with async_session() as db:
        rows = await db.execute(
            select(Notification.kind).where(Notification.user_id == user.id).order_by(Notification.created_at)
        )
        return list(rows.scalars().all())


async def test_a_pledge_lets_the_patron_in_and_a_lapse_takes_it_back(setup):
    ana, space, role = setup

    outcome = await _sync({"p-ana": {"t-1"}, "p-stranger": {"t-1"}})
    assert await _holds(ana, space, role) == (True, True)
    assert (outcome.granted, outcome.patrons, outcome.linked) == (2, 2, 1)
    assert await _told(ana) == ["pledge_granted", "pledge_granted"]

    # Still a member of the campaign, but no longer entitled to the tier.
    await _sync({"p-ana": set()})
    assert await _holds(ana, space, role) == (False, False)
    assert (await _told(ana))[2:] == ["pledge_lapsed", "pledge_lapsed"]


async def test_what_the_patron_had_before_stays_when_the_pledge_ends(setup, add_group_member):
    ana, space, role = setup
    await add_group_member(space, ana)

    await _sync({"p-ana": {"t-1"}})
    await _sync({"p-ana": set()})

    # The space was hers before Patreon; only the role came from the pledge.
    assert await _holds(ana, space, role) == (True, False)


async def test_an_unmapped_tier_grants_nothing(setup):
    ana, space, role = setup
    await _sync({"p-ana": {"t-free"}})
    assert await _holds(ana, space, role) == (False, False)


async def test_an_empty_member_list_removes_nobody(setup):
    ana, space, role = setup
    await _sync({"p-ana": {"t-1"}})

    with pytest.raises(api.PatreonError):
        await _sync({})
    assert await _holds(ana, space, role) == (True, True)
