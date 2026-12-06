"""Getting log lines into Postgres without ever being in a request's way.

The whole feature is worthless if it costs anything to have. An operator turns
on a log to find out why the app is slow; a log that makes the app slow is a
practical joke. So the rules here are strict, and they are all about what this
must NOT do:

* **It must not block.** `emit` puts a record on an in-memory queue and returns.
  No I/O, no `await`, no lock held across anything.
* **It must not raise.** `logging` swallows handler exceptions by default, which
  sounds like enough and is not: a handler that throws on every record produces
  a storm through `logging.raiseExceptions` and buries the real fault. This one
  cannot throw, deliberately, rather than relying on being caught.
* **It must not grow.** The queue is bounded. Past the bound, records are
  DROPPED — and counted, because a log that quietly stops recording is worse
  than no log at all. `dropped()` is what the admin surface reads so that
  "nothing has happened lately" can never silently mean "nothing is being
  written down".
* **It must not feed itself.** This module's own logger is refused. Without
  that, one failed flush logs an error, which enqueues a record, which fails to
  flush, which logs an error.

stdout keeps everything, unchanged. This is a convenient copy, not the copy —
the database is unreachable exactly when the database is what is broken, which
is the moment somebody most wants a log.
"""
from __future__ import annotations

import asyncio
import logging
import traceback
from collections import deque
from datetime import datetime, timezone

from roundtable.models.log_record import EXC_CHARS, LEVELS, MESSAGE_CHARS, LogRecord

logger = logging.getLogger("roundtable.logs")

# Enough to absorb a burst — a traceback storm, a restart replaying a backlog —
# without becoming a way to spend the process's memory. At roughly a kilobyte a
# record this is single-digit megabytes at its fullest.
MAX_QUEUED = 5000
# How long the flusher waits before writing a partial batch. Short enough that a
# line an operator is waiting for appears while they are still looking at the
# page; long enough that a quiet instance is not doing an INSERT a second.
FLUSH_SECONDS = 2.0
# Rows per INSERT. Bounds the statement size when a burst has filled the queue.
BATCH = 200

_queue: deque[dict] = deque()
_dropped = 0
_task: asyncio.Task | None = None


def dropped() -> int:
    """How many records the queue has refused since boot.

    Exposed rather than merely counted: a full queue is the one way this can
    lose data, and an operator reading a suspiciously quiet log deserves to be
    told that rather than left to trust it.
    """
    return _dropped


def queued() -> int:
    return len(_queue)


def enqueue(row: dict) -> None:
    """Take a row for later. Never blocks, never raises, never grows unbounded.

    Callable from anywhere, including from inside a request and from outside the
    event loop — a `deque.append` is atomic under the GIL, which is the whole
    reason this is a deque and not an `asyncio.Queue` (whose `put` wants a
    running loop and can raise).
    """
    global _dropped
    if len(_queue) >= MAX_QUEUED:
        _dropped += 1
        return
    _queue.append(row)


def _nearest_level(levelno: int) -> str:
    if levelno >= logging.CRITICAL:
        return "critical"
    if levelno >= logging.ERROR:
        return "error"
    if levelno >= logging.WARNING:
        return "warning"
    if levelno >= logging.INFO:
        return "info"
    return "debug"


class DatabaseLogHandler(logging.Handler):
    """A `logging` handler that hands records to `enqueue` and nothing else.

    Formatting happens here rather than in the flusher because a `LogRecord`'s
    `args` are only guaranteed valid at emit time — the objects they reference
    can be mutated or collected before a background task gets to them, which is
    a class of bug that shows up as a log line that is wrong about the past.

    `getMessage()` rather than `format()`, and that is not a shortcut:
    `Formatter.format` APPENDS the traceback to the message when `exc_info` is
    set. Using it stored every traceback twice — once in `message`, where the
    2000-character cap would truncate it mid-frame, and once in `exc_text`. The
    two columns exist precisely so the viewer can collapse one of them.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.name.startswith(logger.name):
                # See the module docstring: without this, a failing flush logs,
                # which enqueues, which fails to flush.
                return
            level = record.levelname.lower()
            if level not in LEVELS:
                # Custom levels exist and the column is CHECK-gated. Nearest
                # standard level below is a better answer than dropping the line
                # or failing the insert for the whole batch it lands in.
                level = _nearest_level(record.levelno)
            enqueue(
                {
                    "at": datetime.fromtimestamp(record.created, tz=timezone.utc),
                    "level": level,
                    "logger": record.name,
                    "message": record.getMessage()[:MESSAGE_CHARS],
                    # `traceback` directly rather than through the handler's
                    # formatter, so this does not depend on one having been set.
                    "exc_text": _exc_text(record),
                    "method": None,
                    "path": None,
                    "status": None,
                    "duration_ms": None,
                    "user_id": None,
                    "ip": None,
                }
            )
        except Exception:  # noqa: BLE001 - a log handler may never raise
            # Deliberately silent, and this is the one place that is right:
            # anything said here would go through logging, which is the thing
            # currently failing. stdout still has the record regardless.
            pass


def _exc_text(record: logging.LogRecord) -> str | None:
    """The record's traceback, or a `detail` passed as `extra` by a caller whose
    trace did not happen in this process (a phone's crash report)."""
    if record.exc_info:
        return "".join(traceback.format_exception(*record.exc_info))[:EXC_CHARS]
    detail = getattr(record, "detail", None)
    return detail[:EXC_CHARS] if isinstance(detail, str) and detail else None


async def flush_once() -> int:
    """Write everything waiting, in batches. Returns how many rows landed.

    Takes rows off the queue BEFORE the insert and does not put them back if it
    fails. Retrying would mean a database that is refusing writes gets the same
    batch forever while the queue behind it fills with the newer records an
    operator is more likely to want — and every failure is already on stdout.
    """
    from roundtable.models import async_session

    written = 0
    while _queue:
        batch = [_queue.popleft() for _ in range(min(BATCH, len(_queue)))]
        try:
            async with async_session() as db:
                await db.execute(LogRecord.__table__.insert(), batch)
                await db.commit()
            written += len(batch)
        except Exception:
            # Not re-queued, and not logged through `logging` — see above.
            return written
    return written


async def _loop() -> None:
    from roundtable.logs import settings_cache

    while True:
        await asyncio.sleep(FLUSH_SECONDS)
        try:
            # Refreshed from here rather than from the request hooks, which is
            # the whole point of the cache: the decision `after_request` makes
            # on every single response must not involve a database round trip.
            await settings_cache.refresh()
            await flush_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - the loop outlives any one failure
            pass


def install() -> None:
    """Attach the handler to the root logger, once.

    Level is left to the root logger's own threshold (`LOG_LEVEL`): the point is
    that this table holds what the application already decided was worth saying,
    not a second, differently-configured opinion about that.
    """
    root = logging.getLogger()
    if any(isinstance(h, DatabaseLogHandler) for h in root.handlers):
        return
    # No formatter set, and none wanted: the handler reads the message and the
    # traceback off the record itself, into two separate columns.
    root.addHandler(DatabaseLogHandler())


async def start_writer() -> None:
    global _task
    install()
    _task = asyncio.create_task(_loop())


async def stop_writer() -> None:
    """Stop flushing, after one last attempt.

    The final flush is the point: a clean shutdown that dropped the last two
    seconds of records would lose exactly the lines written while something was
    going wrong enough to warrant a restart.
    """
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
    try:
        await flush_once()
    except Exception:  # pragma: no cover - shutdown is not the place to raise
        pass
