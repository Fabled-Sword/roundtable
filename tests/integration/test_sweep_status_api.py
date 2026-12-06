"""What the admin page can learn about recurring background work.

`jobs/queue.py` made a QUEUED failure survive as a dead row. The sweeps that run
on a schedule had no equivalent: a failure ended at `logger.exception`, so a
retention pass that had not happened since July looked exactly like one with
nothing to do.

The load-bearing assertions here are the upsert's, because the mistake this
replaces is precisely a record being destroyed at the moment it became useful —
a failure must not erase the memory of the last success.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from roundtable.jobs.sweeps import DAILY, all_runs, record
from roundtable.models import async_session
from roundtable.models.scheduled_run import RETENTION, SWEEPS, ScheduledRun

pytestmark = pytest.mark.integration


async def _row(name: str = RETENTION) -> ScheduledRun | None:
    async with async_session() as db:
        return (
            await db.execute(select(ScheduledRun).where(ScheduledRun.name == name))
        ).scalar_one_or_none()


@pytest.fixture(autouse=True)
async def _clean():
    yield
    async with async_session() as db:
        for row in await all_runs(db):
            await db.delete(row)
        await db.commit()


async def test_a_good_run_is_recorded():
    async with async_session() as db:
        await record(db, RETENTION, ok=True, every_seconds=DAILY)

    row = await _row()
    assert row is not None
    assert row.ok is True
    assert row.last_error is None
    assert row.last_ok_at is not None
    assert row.expected_interval_seconds == DAILY


async def test_a_failure_keeps_the_last_success():
    """The whole point. "Failed last night" and "has not worked since July" are
    both `ok = False`, and only `last_ok_at` separates them — so a failure must
    leave it standing. Overwriting it here would repeat the exact mistake the
    old queue made when it deleted `last_error` on giving up."""
    async with async_session() as db:
        await record(db, RETENTION, ok=True, every_seconds=DAILY)
    succeeded_at = (await _row()).last_ok_at

    async with async_session() as db:
        await record(db, RETENTION, ok=False, every_seconds=DAILY, error="disk on fire")

    row = await _row()
    assert row.ok is False
    assert row.last_error == "disk on fire"
    assert row.last_ok_at == succeeded_at


async def test_recovering_moves_the_success_forward():
    async with async_session() as db:
        await record(db, RETENTION, ok=False, every_seconds=DAILY, error="boom")
    assert (await _row()).last_ok_at is None

    async with async_session() as db:
        await record(db, RETENTION, ok=True, every_seconds=DAILY)

    row = await _row()
    assert row.ok is True
    assert row.last_ok_at is not None
    # The error is cleared rather than left as a footnote on a healthy row: a
    # stale error beside "ok" reads as an ongoing problem that isn't one.
    assert row.last_error is None


async def test_one_row_per_sweep_however_many_runs():
    async with async_session() as db:
        for _ in range(5):
            await record(db, RETENTION, ok=True, every_seconds=DAILY)
        rows = await all_runs(db)
    # Not a history table — a row per run would grow forever and need the very
    # retention pass it is reporting on.
    assert len([r for r in rows if r.name == RETENTION]) == 1


async def test_a_long_error_is_capped():
    """Enough to name the fault, not enough to make the row a log sink. Matches
    what `jobs.last_error` does with the same reasoning."""
    async with async_session() as db:
        await record(db, RETENTION, ok=False, every_seconds=DAILY, error="x" * 5000)
    assert len((await _row()).last_error) == 500


async def test_a_changed_cadence_is_picked_up():
    """The engagement recompute's interval is an admin setting. If the stored
    cadence did not follow it, staleness would be judged against a promise the
    sweep is no longer making."""
    async with async_session() as db:
        await record(db, RETENTION, ok=True, every_seconds=DAILY)
        await record(db, RETENTION, ok=True, every_seconds=900)
    assert (await _row()).expected_interval_seconds == 900


async def test_recording_never_raises():
    """It is called from inside the scheduler's own exception handling, so a
    failure here must not stack a second fault on the one being reported. A
    bookkeeping error that killed the loop would be strictly worse than the
    silence this replaces.

    The session is sabotaged rather than merely closed — a closed session
    re-opens on next use, so that would have passed without exercising anything.
    """

    class Broken:
        async def execute(self, *a, **kw):
            raise RuntimeError("database went away")

        async def commit(self):  # pragma: no cover - never reached
            raise AssertionError("should not commit after a failed execute")

    await record(Broken(), RETENTION, ok=True, every_seconds=DAILY)
    # And nothing was written, so a swallowed bookkeeping error cannot leave a
    # half-truth on the page either.
    assert await _row() is None


async def test_the_endpoint_lists_every_sweep_even_with_no_rows(client, admin_client):
    """A sweep that has NEVER run is the loudest version of this failure and the
    one a query over existing rows alone would hide entirely."""
    res = await client.get("/api/admin/sweeps")

    assert res.status_code == 200
    body = await res.get_json()
    assert [i["name"] for i in body["items"]] == list(SWEEPS)
    assert all(i["last_run_at"] is None for i in body["items"])
    # Never-run is not unhealthy: a fresh instance has not reached its first wake.
    assert body["healthy"] is True


async def test_a_failing_sweep_makes_the_page_unhealthy(client, admin_client):
    async with async_session() as db:
        await record(db, RETENTION, ok=False, every_seconds=DAILY, error="nope")

    body = await (await client.get("/api/admin/sweeps")).get_json()

    assert body["healthy"] is False
    row = next(i for i in body["items"] if i["name"] == RETENTION)
    assert row["ok"] is False
    assert row["last_error"] == "nope"
    assert row["overdue"] is False


async def test_a_sweep_that_stopped_running_reads_as_overdue(client, admin_client):
    """No error, no exception, nothing raised anywhere — the scheduler simply
    is not running. Staleness is the only evidence, which is why a run is
    recorded on success too."""
    async with async_session() as db:
        await record(db, RETENTION, ok=True, every_seconds=DAILY)
        await db.execute(
            update(ScheduledRun)
            .where(ScheduledRun.name == RETENTION)
            .values(last_run_at=datetime.now(timezone.utc) - timedelta(days=9))
        )
        await db.commit()

    body = await (await client.get("/api/admin/sweeps")).get_json()

    assert body["healthy"] is False
    entry = next(i for i in body["items"] if i["name"] == RETENTION)
    assert entry["overdue"] is True
    # Green on its last outcome, and still broken. The two questions are
    # separate and the card has to ask both.
    assert entry["ok"] is True


async def test_a_stranger_cannot_read_the_sweep_status(client):
    res = await client.get("/api/admin/sweeps")
    assert res.status_code in (401, 403)
