"""Deferred work that cannot be lost, and failures that cannot be silent.

One table, several kinds of work. A handler registers what it does and how many
of its jobs may run at once; everything else here — claiming, backing off,
giving up, being seen to have given up — is written once for all of them.

Three properties, in the order they matter:

- **It can't gate.** The job is queued inside the write's transaction and the
  work happens afterwards on a worker loop. The response has already gone out.
- **It can't be lost.** The queue row commits atomically with the content, so
  "the message exists but nothing remembers to unfurl it" is not a reachable
  state — not across a crash, a deploy, or a worker restart mid-fetch. A job
  whose worker dies is reclaimed once its lock goes stale.
- **It can't fail quietly.** A job that exhausts its attempts is marked `dead`
  and KEPT, with its error. The previous queue deleted it, which meant the one
  piece of evidence about a permanent failure was destroyed at the moment it
  became permanent, leaving a log line nobody reads. See `_defer`.
- **It can't fail privately.** Keeping the error where an OPERATOR can find it
  is only half of it. A kind may register `on_dead`, which runs once when the
  job is given up on, so the thing the job was about can record its own failure
  where the person waiting on it is actually looking. Without it a dead
  transcode left its asset `pending` — a spinner, forever, behind an admin page
  the member cannot see.

Why one queue rather than one per kind: the failures need a single place an
operator can look. Two tables means two admin surfaces, or one surface joining
two schemas that will drift apart.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.models import async_session
from roundtable.models.job import DEAD, PENDING, Job

logger = logging.getLogger("roundtable.jobs")

# How often a worker looks for due jobs when nothing has nudged it. The nudge
# (see `kick`) covers the common case in milliseconds; this is the floor that
# guarantees a job queued by ANOTHER worker still runs promptly.
POLL_SECONDS = 15.0
# A claim older than this is treated as abandoned (the worker died mid-job), so
# it must outlast the longest a handler can run: a transcode may be given up to
# `media.transcode.ANIMATED_TIMEOUT_MAX`. Shorter, and a second worker would
# start the same job while the first is still on it.
STALE_LOCK = timedelta(minutes=15)
# Backoff between attempts: 1m, 2m, 4m, 8m… capped.
RETRY_BASE = timedelta(minutes=1)
RETRY_MAX = timedelta(hours=1)
# After this many failures the job is dead-lettered.
MAX_ATTEMPTS = 6

# kind -> (handler, batch size, on_dead). Batch is per-kind because the kinds
# differ in what they are waiting on: unfurl makes outbound HTTP and there is no
# value in one worker hoarding the queue, while a transcode is CPU-bound in a
# child process and claiming several at once only queues them behind each other.
Handler = Callable[[object, str, uuid.UUID], Awaitable[None]]
OnDead = Callable[[object, str, uuid.UUID, str], Awaitable[None]]
_handlers: dict[str, tuple[Handler, int, OnDead | None]] = {}

_task: asyncio.Task | None = None
# Set by `kick()` to wake the loop immediately instead of waiting out the poll.
_wake = asyncio.Event()


def register(
    kind: str, handler: Handler, *, batch: int, on_dead: OnDead | None = None
) -> None:
    """Declare who does the work for `kind`. Idempotent — re-registering the
    same kind replaces it, so a reimported module can't double up.

    `on_dead(db, target_type, target_id, error)` runs exactly once, when the job
    is dead-lettered, and is where a kind reconciles its TARGET with the fact
    that the work will never happen. Optional because not every kind has one: an
    unfurl that dies leaves a message with no card, which is what a message with
    no links looks like and needs no correcting.
    """
    _handlers[kind] = (handler, batch, on_dead)


def _load_handlers() -> None:
    """Import the modules that register handlers.

    Deferred rather than imported at module scope: the handlers pull in the
    render stack and the route modules that enqueue jobs import this one, so a
    top-level import would close a cycle.
    """
    from roundtable.links import backfill  # noqa: F401
    from roundtable.media import transcode  # noqa: F401


def retry_delay(attempts: int) -> timedelta:
    """Exponential backoff, capped. `attempts` is the count INCLUDING the one
    that just failed, so the first retry waits one base interval.

    The EXPONENT is clamped, not just the result: `timedelta * 2**n` raises
    OverflowError well before `min()` would get a chance to clamp it, and a
    defensive helper shouldn't blow up on an argument it was handed.
    """
    if attempts < 1:
        return RETRY_BASE
    delay = RETRY_BASE * (2 ** min(attempts - 1, 20))
    return min(delay, RETRY_MAX)


async def enqueue(db, kind: str, target_type: str, target_id) -> None:
    """Queue work for something being written.

    Call this INSIDE the request's transaction, before its commit — that is what
    makes the work durable rather than merely asynchronous. Re-queueing a target
    that already has a pending job of this kind resets it, so an edit is one
    more pass over the final content rather than a second pass racing the first.

    A re-queue also REVIVES a dead job: asking again is new information, and the
    thing that failed may be exactly what just changed.
    """
    now = datetime.now(timezone.utc)
    stmt = pg_insert(Job).values(
        id=uuid.uuid4(),
        kind=kind,
        target_type=target_type,
        target_id=target_id,
        state=PENDING,
        attempts=0,
        run_after=now,
    )
    await db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_jobs_target",
            set_={
                "state": PENDING,
                "attempts": 0,
                "run_after": now,
                "locked_at": None,
                "died_at": None,
                "last_error": None,
            },
        )
    )


def kick() -> None:
    """Nudge this worker to drain the queue now rather than at the next poll.

    Purely a latency optimisation — the job is already committed, so losing the
    nudge (no loop running yet, another worker's process) costs a few seconds,
    never the work.
    """
    _wake.set()


async def _claim(db, kind: str, batch: int, now: datetime) -> list:
    """Atomically take up to `batch` due jobs of one kind. `FOR UPDATE SKIP
    LOCKED` lets several workers drain the queue together without ever handing
    the same job to two of them.

    Dead jobs are excluded by `state = 'pending'`, which is what makes keeping
    them cost nothing at claim time.
    """
    rows = (
        await db.execute(
            text(
                """
                UPDATE jobs SET locked_at = :now, attempts = attempts + 1
                WHERE id IN (
                    SELECT id FROM jobs
                    WHERE state = 'pending'
                      AND kind = :kind
                      AND run_after <= :now
                      AND (locked_at IS NULL OR locked_at < :stale)
                    ORDER BY run_after
                    LIMIT :batch
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING id, kind, target_type, target_id, attempts
                """
            ),
            {"now": now, "stale": now - STALE_LOCK, "batch": batch, "kind": kind},
        )
    ).all()
    await db.commit()
    return rows


async def _finish(db, job_id) -> None:
    """Done. The row has served its purpose and goes."""
    await db.execute(delete(Job).where(Job.id == job_id))
    await db.commit()


async def _defer(db, job, error: str) -> None:
    """Back a failed job off — or dead-letter it once it has had enough tries.

    Dead-lettering, not deleting. A permanently failed job is the only record
    that anything went wrong, and deleting it threw that record away at the one
    moment it mattered. The row stays, inert, until either somebody looks at it
    in admin or retention sweeps it.
    """
    if job.attempts >= MAX_ATTEMPTS:
        logger.warning("job %s dead after %s attempts: %s", job.id, job.attempts, error)
        await db.execute(
            text(
                "UPDATE jobs SET state = :dead, locked_at = NULL, died_at = :now,"
                " last_error = :err WHERE id = :id"
            ),
            {"dead": DEAD, "now": datetime.now(timezone.utc), "err": error[:500], "id": job.id},
        )
        await db.commit()
        await _notify_dead(job, error[:500])
        return
    await db.execute(
        text(
            "UPDATE jobs SET locked_at = NULL, run_after = :when, last_error = :err"
            " WHERE id = :id"
        ),
        {
            "when": datetime.now(timezone.utc) + retry_delay(job.attempts),
            "err": error[:500],
            "id": job.id,
        },
    )
    await db.commit()


async def _notify_dead(job, error: str) -> None:
    """Let the kind reconcile its target with a job that will never run.

    Its own session, and its own try/except. This runs on the failure path, so a
    reconciler that throws must not take the dead-lettering with it — the row is
    already written and is the operator's record either way. Swallowing here
    costs the member's surface; raising would cost both.
    """
    entry = _handlers.get(job.kind)
    on_dead = entry[2] if entry else None
    if on_dead is None:
        return
    try:
        async with async_session() as db:
            await on_dead(db, job.target_type, job.target_id, error)
    except Exception:  # pragma: no cover - the dead row is already the record
        logger.exception("on_dead failed for %s job %s", job.kind, job.id)


async def drain() -> int:
    """Run every currently-due job, across every kind. Returns how many ran.

    Retrying is expected to be safe: a handler that failed partway through must
    find the remaining work on its next attempt rather than redoing what it
    already did. `_unfurl_one` gets this from `pending_urls` skipping carded
    URLs; a new handler owes the same property.
    """
    now = datetime.now(timezone.utc)
    total = 0
    for kind, (handler, batch, _on_dead) in list(_handlers.items()):
        async with async_session() as db:
            jobs = await _claim(db, kind, batch, now)
        total += len(jobs)

        for job in jobs:
            async with async_session() as db:
                try:
                    await handler(db, job.target_type, job.target_id)
                except Exception as exc:  # pragma: no cover - retried, not raised
                    logger.exception("%s job failed for %s %s", kind, job.target_type, job.target_id)
                    await db.rollback()
                    async with async_session() as retry_db:
                        await _defer(retry_db, job, repr(exc))
                    continue
                await _finish(db, job.id)
    return total


async def _loop() -> None:
    while True:
        try:
            # Keep draining while anything ran — a backlog after a restart
            # shouldn't trickle out one batch per poll interval. This terminates
            # because a job either finishes (row deleted), backs off (run_after
            # moves into the future) or dies (no longer claimable).
            while await drain() > 0:
                pass
        except Exception:  # pragma: no cover - keep the loop alive
            logger.exception("job drain failed")
        _wake.clear()
        try:
            await asyncio.wait_for(_wake.wait(), timeout=POLL_SECONDS)
        except asyncio.TimeoutError:
            pass


async def start_worker() -> None:
    global _task
    _load_handlers()
    _task = asyncio.create_task(_loop())


async def stop_worker() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
