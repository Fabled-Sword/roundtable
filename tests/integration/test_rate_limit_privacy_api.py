"""What the rate limiter writes down, and how long it keeps it.

The limiter works by counting rows in `rate_limit_events`, keyed by a bucket
string. Those bucket strings used to be `login:ip:203.0.113.7` and
`login:email:someone@example.com` — the address in the clear — and nothing ever
deleted them. `check()` prunes only the bucket it is asked about, so a bucket
nobody touched again kept its rows for good, and a counter table had become the
one place this deployment remembered every address that ever reached it, with no
policy and nothing that could show them to an operator.

There was no test on any of this. These are about the two properties that finding
turned into: what the table holds cannot be read back, and it does not
accumulate. The limiter still has to actually limit, so that is asserted in the
same breath — a privacy fix that quietly stopped limiting would be worse than
the problem.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from roundtable.auth.ratelimit import MAX_WINDOW_SECONDS, check_and_record, identity
from roundtable.models import async_session
from roundtable.models.rate_limit import RateLimitEvent
from roundtable.retention import run_retention_once

pytestmark = pytest.mark.integration

ADDRESS = "203.0.113.7"


async def _buckets() -> list[str]:
    async with async_session() as db:
        return list((await db.execute(select(RateLimitEvent.bucket))).scalars())


class TestWhatItWritesDown:
    def test_the_value_never_appears_in_the_key(self):
        key = identity("login:ip", ADDRESS)
        assert ADDRESS not in key
        # The scope stays readable — an operator looking at a bucket should be
        # able to tell a login gate from a registration gate.
        assert key.startswith("login:ip:")

    def test_the_same_value_always_lands_in_the_same_bucket(self):
        # The whole point: it must still be comparable, or it cannot count.
        assert identity("login:ip", ADDRESS) == identity("login:ip", ADDRESS)

    def test_two_values_do_not_collide(self):
        assert identity("login:ip", ADDRESS) != identity("login:ip", "198.51.100.9")

    def test_one_address_cannot_be_followed_between_surfaces(self):
        # The scope is inside the digest as well as in front of it, so the table
        # cannot be used to line up somebody's logins against their signups.
        login = identity("login:ip", ADDRESS).split(":")[-1]
        register = identity("register:ip", ADDRESS).split(":")[-1]
        assert login != register


class TestItStillLimits:
    async def test_the_budget_runs_out(self):
        bucket = identity("login:ip", ADDRESS)
        for _ in range(3):
            async with async_session() as db:
                await check_and_record(db, bucket, limit=3, window_seconds=900)
                await db.commit()

        from roundtable.auth.ratelimit import RateLimitExceeded

        with pytest.raises(RateLimitExceeded):
            async with async_session() as db:
                await check_and_record(db, bucket, limit=3, window_seconds=900)

    async def test_a_different_address_has_its_own_budget(self):
        async with async_session() as db:
            await check_and_record(db, identity("login:ip", ADDRESS), limit=1, window_seconds=900)
            await db.commit()
        # Would raise if the digests had folded two addresses together.
        async with async_session() as db:
            await check_and_record(
                db, identity("login:ip", "198.51.100.9"), limit=1, window_seconds=900
            )
            await db.commit()

    async def test_a_window_that_outlives_the_sweep_is_refused(self):
        # The guard exists because the failure it prevents is invisible: a
        # limiter whose window outlasts the sweep has its own evidence deleted
        # underneath it and silently stops limiting.
        with pytest.raises(ValueError, match="retention sweep"):
            async with async_session() as db:
                await check_and_record(
                    db, identity("login:ip", ADDRESS), limit=5, window_seconds=MAX_WINDOW_SECONDS + 1
                )


class TestItDoesNotAccumulate:
    async def test_the_sweep_takes_spent_events(self):
        old = datetime.now(timezone.utc) - timedelta(seconds=MAX_WINDOW_SECONDS + 60)
        async with async_session() as db:
            db.add(RateLimitEvent(id=uuid.uuid4(), bucket="login:ip:deadbeef", event_at=old))
            await db.commit()

        await run_retention_once()
        assert await _buckets() == []

    async def test_the_sweep_leaves_a_live_budget_alone(self):
        # The counterpart, and the one that matters: a sweep that took everything
        # would empty every budget nightly and look exactly as healthy.
        async with async_session() as db:
            await check_and_record(db, identity("login:ip", ADDRESS), limit=5, window_seconds=900)
            await db.commit()

        await run_retention_once()
        assert len(await _buckets()) == 1


class TestThroughTheRealRoute:
    async def test_a_failed_login_records_nobody_s_address(self, client, new_user):
        """The end of the finding: drive the real login route until it limits,
        then read the table and confirm nobody's address is in it."""
        user = await new_user("Ada")

        # Six bad guesses at one account: five spend the per-email budget, and
        # the sixth is refused.
        statuses = []
        for _ in range(6):
            res = await client.post(
                "/api/auth/login", json={"email": user.email, "password": "not-the-password"}
            )
            statuses.append(res.status_code)

        assert 429 in statuses, statuses
        buckets = await _buckets()
        # Both halves matter. Recording nothing would also pass an "is the
        # address absent" check, and would mean the limiter had stopped working.
        assert buckets, "the limiter recorded nothing at all"
        assert not any(user.email in b for b in buckets)
        assert not any("@" in b for b in buckets)
