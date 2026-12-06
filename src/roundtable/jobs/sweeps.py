"""Run a nightly sweep and leave a record of how it went.

The scheduled half of "background work fails invisibly". `jobs/queue.py` solved
this for QUEUED work by keeping a dead row instead of deleting it; the sweeps
that ride the daily wake in `notifications/digest.py` had no equivalent, so
their failure terminated in `logger.exception` and stopped there. On a
self-hosted box nobody tails logs, so the observable behaviour of a retention
pass that has not run since July is silence.

Swallowing the exception is correct and stays — one bad night must not kill the
loop and take every following night with it. What was missing is the other
half: nothing recorded that the night was bad.

**Overdue is a first-class outcome here, not an error.** The loop catches
per-sweep exceptions in order to survive them, which means the one failure it
structurally cannot report is itself dying — the task cancelled, or the process
up with the scheduler not running — because nothing raises when nothing runs.
That has no error text by construction; the only evidence is a timestamp that
stopped moving. So a run is recorded on success as well as failure, and
`is_overdue` reads the silence.
"""
import logging
import traceback
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from roundtable.models import async_session
from roundtable.models.scheduled_run import ScheduledRun

logger = logging.getLogger(__name__)

# Matches `jobs.last_error`. Enough to name the fault, not enough to turn the
# row into somewhere logs accumulate.
ERROR_CHARS = 500

# A sweep is late once it has missed its own cadence twice over. Two rather than
# one because a single miss is explained by clock drift, a slow run, or a
# restart landing near the wake — and a card that cries wolf is one an operator
# stops reading, which would put us back where we started.
OVERDUE_FACTOR = 2

# Cadence of the sweeps that ride the nightly wake. The engagement recompute
# does not use this: its interval is an admin setting, so it passes its own.
DAILY = int(timedelta(days=1).total_seconds())


async def record(
    db, name: str, *, ok: bool, every_seconds: int, error: str | None = None
) -> None:
    """Upsert the outcome of one sweep. Never raises.

    Called from inside the scheduler's own exception handling, so it must not be
    able to stack a second failure on the one it is reporting — bookkeeping that
    killed the loop would be strictly worse than the silence it replaces.
    """
    now = datetime.now(timezone.utc)
    try:
        stmt = insert(ScheduledRun).values(
            name=name,
            last_run_at=now,
            ok=ok,
            last_error=(error or "")[:ERROR_CHARS] or None,
            # Only a good night sets this. On a bad one the column is left
            # alone below, so the last success survives — which is what lets a
            # reader tell "failed last night" from "has not worked since July".
            last_ok_at=now if ok else None,
            expected_interval_seconds=every_seconds,
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[ScheduledRun.name],
                set_={
                    "last_run_at": stmt.excluded.last_run_at,
                    "ok": stmt.excluded.ok,
                    "last_error": stmt.excluded.last_error,
                    # Refreshed every run so an admin changing the engagement
                    # interval is reflected without anything else happening.
                    "expected_interval_seconds": stmt.excluded.expected_interval_seconds,
                    # Kept rather than overwritten on failure. Writing the
                    # incoming NULL here would erase the record of the last good
                    # run at exactly the moment it becomes the useful number —
                    # the same mistake the old queue made when it deleted
                    # `last_error` on giving up.
                    "last_ok_at": stmt.excluded.last_ok_at if ok else ScheduledRun.last_ok_at,
                },
            )
        )
        await db.commit()
    except Exception:  # pragma: no cover - bookkeeping must not break the loop
        logger.exception("could not record %s sweep outcome", name)


async def run_and_record(name: str, run, *, every_seconds: int = DAILY) -> None:
    """Run one sweep, keep the loop alive, and say what happened either way."""
    try:
        await run()
    except Exception:
        logger.exception("%s sweep failed", name)
        async with async_session() as db:
            await record(
                db, name, ok=False, every_seconds=every_seconds, error=traceback.format_exc()
            )
    else:
        async with async_session() as db:
            await record(db, name, ok=True, every_seconds=every_seconds)


def is_overdue(row: ScheduledRun | None, *, now: datetime | None = None) -> bool:
    """Has this sweep gone quiet?

    Measured against the cadence the sweep recorded for itself, so the nightly
    pair and the admin-tunable engagement recompute are both judged against what
    they actually promised rather than one shared guess.

    `None` — no row at all — is deliberately NOT overdue. A fresh instance, or
    one whose first wake has not come round yet, has simply not run anything;
    reporting that as a fault on day one would teach an operator to ignore the
    card before it ever says something true.
    """
    if row is None:
        return False
    now = now or datetime.now(timezone.utc)
    last = row.last_run_at
    # Postgres hands these back aware, but a naive value from a fixture or an
    # older row would raise on subtraction rather than compare wrongly. Treat it
    # as UTC, which is what everything writing this column uses.
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    grace = timedelta(seconds=max(row.expected_interval_seconds, 1) * OVERDUE_FACTOR)
    return now - last > grace


async def all_runs(db) -> list[ScheduledRun]:
    result = await db.execute(select(ScheduledRun).order_by(ScheduledRun.name))
    return list(result.scalars().all())
