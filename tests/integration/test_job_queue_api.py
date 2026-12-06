"""What happens to a job that never succeeds.

The queue used to DELETE a job once it ran out of attempts, which meant the
error it had recorded was destroyed at the exact moment the failure stopped
being transient. A permanently broken handler was therefore indistinguishable
from an idle one — the only trace was a log line, on a box nobody tails.

These pin the replacement: the row survives, it stops being claimable, and an
operator can read it. The counting is the assertion, because this class of bug
has no other symptom.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from roundtable.jobs.queue import MAX_ATTEMPTS, _claim, _defer, enqueue
from roundtable.models import async_session
from roundtable.models.job import DEAD, PENDING, Job

pytestmark = pytest.mark.integration


async def _give_up(db, job: Job, error: str, attempts: int = MAX_ATTEMPTS) -> None:
    """Push a job over the edge.

    `_defer` reads the attempt count off the job it is handed, because the claim
    query is what increments it. These rows were never claimed, so the count is
    set here — explicitly, since which side of MAX_ATTEMPTS it lands on is the
    thing several of these tests are about.
    """
    job.attempts = attempts
    await _defer(db, job, error)


async def _queue_one(kind: str = "unfurl", target_type: str = "message") -> Job:
    target_id = uuid.uuid4()
    async with async_session() as db:
        await enqueue(db, kind, target_type, target_id)
        await db.commit()
        return (
            await db.execute(select(Job).where(Job.target_id == target_id))
        ).scalar_one()


async def test_a_job_that_gives_up_keeps_its_error():
    job = await _queue_one()
    async with async_session() as db:
        await _give_up(db, job, "InvalidImageError('not a valid image')")

    async with async_session() as db:
        row = await db.get(Job, job.id)
    assert row is not None, "a dead job must survive — deleting it was the bug"
    assert row.state == DEAD
    assert row.died_at is not None
    assert "InvalidImageError" in (row.last_error or "")


async def test_a_dead_job_is_never_claimed_again():
    """Kept, but inert. Retrying it forever would be the other failure mode."""
    job = await _queue_one()
    async with async_session() as db:
        await _give_up(db, job, "boom")

    async with async_session() as db:
        claimed = await _claim(db, "unfurl", 10, datetime.now(timezone.utc))
    assert all(row.id != job.id for row in claimed)


async def test_a_failure_short_of_the_limit_still_retries():
    """The other side of the boundary — one bad moment must not be permanent."""
    job = await _queue_one()
    async with async_session() as db:
        await _give_up(db, job, "transient", attempts=1)

    async with async_session() as db:
        row = await db.get(Job, job.id)
    assert row.state == PENDING
    assert row.died_at is None
    assert row.last_error == "transient"
    # Pushed into the future, so the worker doesn't spin on it.
    assert row.run_after > datetime.now(timezone.utc)


async def test_asking_again_revives_a_dead_job():
    """A re-queue is new information — the thing that failed may be exactly what
    just changed, so an edit must not be refused by the corpse of an old pass."""
    job = await _queue_one()
    async with async_session() as db:
        await _give_up(db, job, "boom")

    async with async_session() as db:
        row = await db.get(Job, job.id)
        await enqueue(db, row.kind, row.target_type, row.target_id)
        await db.commit()

    async with async_session() as db:
        revived = await db.get(Job, job.id)
        # Same row, not a second one: the unique constraint is per kind+target.
        count = len((await db.execute(select(Job))).scalars().all())
    assert revived.state == PENDING
    assert revived.attempts == 0
    assert revived.died_at is None and revived.last_error is None
    assert count == 1


async def test_two_kinds_can_queue_against_one_target():
    """The widened unique constraint. A message's unfurl pass and a transcode of
    an image inside it are different work and must not evict each other."""
    target_id = uuid.uuid4()
    async with async_session() as db:
        await enqueue(db, "unfurl", "message", target_id)
        await enqueue(db, "transcode", "message", target_id)
        await db.commit()
        rows = (await db.execute(select(Job).where(Job.target_id == target_id))).scalars().all()
    assert {r.kind for r in rows} == {"unfurl", "transcode"}


async def test_the_admin_surface_reports_what_died(client, admin_client):
    job = await _queue_one()
    async with async_session() as db:
        await _give_up(db, job, "InvalidImageError('not a valid image')")

    res = await client.get("/api/admin/jobs/dead")
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["total"] == 1
    assert body["items"][0]["kind"] == "unfurl"
    assert "InvalidImageError" in body["items"][0]["last_error"]


async def test_a_healthy_queue_reports_nothing(client, admin_client):
    """The normal state. An empty list here is the good outcome, and the card
    renders nothing at all for it rather than an empty state."""
    await _queue_one()
    res = await client.get("/api/admin/jobs/dead")
    body = await res.get_json()
    assert body["total"] == 0
    assert body["items"] == []


async def test_retention_sweeps_dead_jobs_once_they_are_old():
    """Kept is not kept forever, or this becomes the growth it exists to warn
    about. A RECENT failure must survive the same sweep."""
    from roundtable.retention import DEAD_JOB_DAYS, run_retention_once

    old = await _queue_one(target_type="message")
    recent = await _queue_one(target_type="post")
    async with async_session() as db:
        await _give_up(db, old, "ancient")
        await _give_up(db, recent, "yesterday")
        stale = datetime.now(timezone.utc) - timedelta(days=DEAD_JOB_DAYS + 1)
        (await db.get(Job, old.id)).died_at = stale
        await db.commit()

    await run_retention_once()

    async with async_session() as db:
        assert await db.get(Job, old.id) is None
        assert await db.get(Job, recent.id) is not None
