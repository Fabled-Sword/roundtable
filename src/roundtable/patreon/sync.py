"""Patreon tiers carry over: who is entitled to which tier decides who is in
which space and holds which role.

Every hour, and right after a patron signs in with Patreon:

1. Read every member of the campaign and the tiers Patreon says they are
   entitled to now.
2. Find each one's account here through the Patreon sign-in they linked.
   A patron who has not signed in yet is skipped until they do.
3. Work out what their tiers grant (the admin's tier → space and role map),
   compare it with what the sync granted before, and apply the difference:
   let them in where a pledge started or moved up, take it back where it lapsed.

Only what the sync added is ever taken back (`PatreonGrant`), and someone who
leaves a space or is removed from it by hand is not put back while the grant
stands. A patron is told, in one notification per space or role, either way.

Nothing changes on a failed read. Patreon unreachable, an expired connection
or a page that fails leaves every membership as it was, and the error is shown
on the admin card. Patreon listing no members at all, while people hold
grants, is treated the same way: it is far likelier to be a fault than every
patron leaving in the same hour.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.chat.audience import reconcile_member
from roundtable.groups import membership
from roundtable.models import async_session, engine
from roundtable.models.auth_provider import AuthProvider
from roundtable.models.external_identity import UserExternalIdentity
from roundtable.models.group import Group
from roundtable.models.patreon import (
    GRANT_ROLE,
    GRANT_SPACE,
    PatreonCampaign,
    PatreonGrant,
    PatreonTier,
)
from roundtable.models.role import Role, UserRole
from roundtable.notifications.emit import notify
from roundtable.patreon import api

logger = logging.getLogger(__name__)

EVERY_SECONDS = 60 * 60
# Let the app finish starting before the first read.
_STARTUP_DELAY_SECONDS = 120
# Refreshed this long before Patreon's expiry, so a sync never starts with a
# token that lapses halfway through the member pages.
_REFRESH_AHEAD = timedelta(days=1)
# Distinct from every other advisory lock in the app; held for one sync, so two
# workers, or the hourly run and a sign-in, never apply the same change twice.
_LOCK_KEY = 0x5054_5249  # "PTRI"
_ERROR_CHARS = 500

_task: asyncio.Task | None = None
_kicked: set[asyncio.Task] = set()


@dataclass(frozen=True)
class Outcome:
    granted: int
    revoked: int
    patrons: int
    linked: int


def wanted(
    entitled: dict[str, set[str]],
    accounts: dict[str, object],
    tiers: list[PatreonTier],
) -> set[tuple[object, str, object]]:
    """(user id, kind, target id) for every grant the members' tiers call for.

    `entitled` is Patreon user id → tier ids, `accounts` is Patreon user id →
    the account here. Tiers with nothing mapped, and patrons without an
    account, contribute nothing.
    """
    by_tier = {t.tier_id: t for t in tiers}
    out: set[tuple[object, str, object]] = set()
    for patreon_id, tier_ids in entitled.items():
        user_id = accounts.get(patreon_id)
        if user_id is None:
            continue
        for tier_id in tier_ids:
            tier = by_tier.get(tier_id)
            if tier is None:
                continue
            if tier.group_id is not None:
                out.add((user_id, GRANT_SPACE, tier.group_id))
            if tier.role_id is not None:
                out.add((user_id, GRANT_ROLE, tier.role_id))
    return out


async def _grant(db, user_id, kind: str, target_id) -> bool:
    """Give one space or role. False when they already had it by other means,
    in which case it is not recorded and a lapse will not take it away."""
    if kind == GRANT_SPACE:
        if await db.get(Group, target_id) is None:
            return False
        added = await membership.add_member(db, target_id, user_id)
    else:
        if await db.get(Role, target_id) is None:
            return False
        inserted = await db.execute(
            pg_insert(UserRole)
            .values(user_id=user_id, role_id=target_id)
            .on_conflict_do_nothing()
            .returning(UserRole.role_id)
        )
        added = inserted.first() is not None
        if added:
            await reconcile_member(db, user_id)
    if not added:
        return False
    db.add(PatreonGrant(user_id=user_id, kind=kind, target_id=target_id))
    await notify(
        db,
        user_id,
        kind="pledge_granted",
        source_type="group" if kind == GRANT_SPACE else "role",
        source_id=target_id,
    )
    return True


async def _revoke(db, user_id, kind: str, target_id) -> None:
    """Take back one grant. A target deleted since is only forgotten."""
    await db.execute(
        delete(PatreonGrant).where(
            PatreonGrant.user_id == user_id,
            PatreonGrant.kind == kind,
            PatreonGrant.target_id == target_id,
        )
    )
    if kind == GRANT_SPACE:
        if await db.get(Group, target_id) is None:
            return
        await membership.remove_member(db, target_id, user_id)
    else:
        if await db.get(Role, target_id) is None:
            return
        await db.execute(delete(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == target_id))
        await reconcile_member(db, user_id)
    await notify(
        db,
        user_id,
        kind="pledge_lapsed",
        source_type="group" if kind == GRANT_SPACE else "role",
        source_id=target_id,
    )


async def reconcile(db, provider_slug: str, entitled: dict[str, set[str]]) -> Outcome:
    """Make memberships match `entitled` (Patreon user id → tier ids). Does not commit."""
    tiers = list((await db.execute(select(PatreonTier))).scalars().all())
    accounts: dict[str, object] = {}
    if entitled:
        accounts = dict(
            (
                await db.execute(
                    select(UserExternalIdentity.subject, UserExternalIdentity.user_id).where(
                        UserExternalIdentity.provider == provider_slug,
                        UserExternalIdentity.subject.in_(list(entitled)),
                    )
                )
            ).all()
        )
    granted = {
        (g.user_id, g.kind, g.target_id)
        for g in (await db.execute(select(PatreonGrant))).scalars().all()
    }
    if not entitled and granted:
        raise api.PatreonError("Patreon listed no members; nothing was removed")
    want = wanted(entitled, accounts, tiers)
    added = 0
    for user_id, kind, target_id in sorted(want - granted, key=str):
        added += await _grant(db, user_id, kind, target_id)
    gone = granted - want
    for user_id, kind, target_id in sorted(gone, key=str):
        await _revoke(db, user_id, kind, target_id)
    patrons = sum(1 for tier_ids in entitled.values() if tier_ids)
    linked = sum(1 for pid, tier_ids in entitled.items() if tier_ids and pid in accounts)
    return Outcome(granted=added, revoked=len(gone), patrons=patrons, linked=linked)


async def store_tiers(db, campaign: api.Campaign) -> None:
    """Bring the tier list in line with Patreon's, keeping each tier's mapping."""
    known = {t.tier_id: t for t in (await db.execute(select(PatreonTier))).scalars().all()}
    current = {t.tier_id for t in campaign.tiers}
    for tier in campaign.tiers:
        row = known.get(tier.tier_id)
        if row is None:
            db.add(PatreonTier(tier_id=tier.tier_id, title=tier.title, amount_cents=tier.amount_cents))
        else:
            row.title = tier.title
            row.amount_cents = tier.amount_cents
    for tier_id, row in known.items():
        if tier_id not in current:
            await db.delete(row)
    await db.flush()


async def _fresh_token(db, row: PatreonCampaign, provider: AuthProvider) -> str:
    if row.token_expires_at - datetime.now(timezone.utc) > _REFRESH_AHEAD:
        return row.access_token
    tokens = await api.refresh(row.refresh_token, provider.client_id, provider.client_secret)
    row.access_token = tokens.access_token
    row.refresh_token = tokens.refresh_token
    row.token_expires_at = tokens.expires_at
    # Kept even if the sync then fails: Patreon has already retired the old pair.
    await db.commit()
    return tokens.access_token


async def _sync(db, row: PatreonCampaign) -> None:
    provider = await db.get(AuthProvider, row.provider_id)
    if provider is None:
        raise api.ConnectionExpired("The Patreon sign-in provider was removed")
    token = await _fresh_token(db, row, provider)
    campaign = await api.fetch_campaign(token)
    entitled = await api.fetch_entitlements(token, row.campaign_id)
    row.name = campaign.name
    await store_tiers(db, campaign)
    outcome = await reconcile(db, provider.slug, entitled)
    row.patron_count = outcome.patrons
    row.linked_count = outcome.linked
    if outcome.granted or outcome.revoked:
        logger.info("patreon sync: %d granted, %d taken back", outcome.granted, outcome.revoked)


async def run_once() -> None:
    """One sync, if a campaign is connected and no other sync is running.

    The lock is held on a connection of its own: the sync commits partway (a
    refreshed token is saved at once), and a session returns its connection
    to the pool on commit, which would strand a lock taken through it.
    """
    async with engine.connect() as lock:
        if not (await lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY})).scalar():
            return
        try:
            await _run_locked()
        finally:
            await lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
            await lock.commit()


async def _run_locked() -> None:
    async with async_session() as db:
        row = await db.scalar(select(PatreonCampaign))
        if row is None:
            return
        try:
            await _sync(db, row)
            row.last_error = None
        except api.PatreonError as exc:
            await db.rollback()
            row = await db.scalar(select(PatreonCampaign))
            if row is None:
                return
            row.last_error = str(exc)[:_ERROR_CHARS]
            logger.warning("patreon sync: %s", exc)
        row.last_synced_at = datetime.now(timezone.utc)
        await db.commit()


def kick() -> None:
    """Start a sync now without waiting for it, so a patron who just signed in
    finds their spaces at once rather than within the hour."""
    task = asyncio.create_task(_safe_run())
    _kicked.add(task)
    task.add_done_callback(_kicked.discard)


async def _safe_run() -> None:
    try:
        await run_once()
    except Exception:  # a failed sync must not take the loop or a request with it
        logger.exception("patreon sync failed")


async def _scheduler() -> None:
    await asyncio.sleep(_STARTUP_DELAY_SECONDS)
    while True:
        await _safe_run()
        await asyncio.sleep(EVERY_SECONDS)


async def start_scheduler() -> None:
    global _task
    _task = asyncio.create_task(_scheduler())


async def stop_scheduler() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
