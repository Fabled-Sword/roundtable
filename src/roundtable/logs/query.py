"""Reading the log back — the half an operator actually touches.

The filters here are chosen from the questions a self-hosted operator really
asks, not from what the columns happen to allow:

* *"what is broken right now"* — level, at or above a threshold;
* *"what happened to this member"* — one member's lines, whatever their level;
* *"what is wrong with uploads"* — a logger prefix, or a path;
* *"what happened around nine last night"* — a time window;
* *"I remember some of the wording"* — a substring of the message.

They compose, because a real investigation narrows on two or three at once.

**Level is a floor, not an equality.** Asking for warnings and being shown
warnings but not errors is the kind of filter that hides the thing you were
looking for — so `level=warning` means warning, error and critical.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, func, or_, select

from roundtable.models.log_record import LEVEL_ORDER, LEVELS, LogRecord

# One screenful and a bit. Small enough that the query stays cheap on a table
# that is the largest in the schema by design, and that a filter typed by
# accident returns quickly rather than dragging a hundred thousand rows back.
PAGE_SIZE = 100
MAX_PAGE_SIZE = 500


def levels_at_or_above(level: str | None) -> list[str] | None:
    """The level names a floor admits, or None for "no level filter".

    Returned as a name list rather than compared numerically because the column
    stores names — this keeps the ordering knowledge in one place instead of
    putting a CASE expression in the query.
    """
    if not level or level not in LEVEL_ORDER:
        return None
    floor = LEVEL_ORDER[level]
    return [name for name in LEVELS if LEVEL_ORDER[name] >= floor]


def level_term(level: str | None):
    """The WHERE term for a level floor, or None for "any level".

    Kept separate from the rest of the filters rather than folded in, because
    the two consumers want different things: the listing applies it, and the
    per-level counts must NOT — a count that had already been narrowed to the
    selected level would read zero beside every other one, which is exactly the
    information an operator is using it to find.
    """
    admitted = levels_at_or_above(level)
    return None if admitted is None else LogRecord.level.in_(admitted)


def build_filters(
    *,
    logger: str | None = None,
    q: str | None = None,
    path: str | None = None,
    status: int | None = None,
    user_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list:
    """Everything EXCEPT the level floor. Empty list means "everything"."""
    terms = []
    if logger:
        # Prefix, not equality: `roundtable.media` should find
        # `roundtable.media.transcode` without an operator having to know the
        # module layout of the thing they are debugging.
        terms.append(LogRecord.logger.startswith(logger))
    if q:
        # Case-insensitive substring over the message AND the traceback: half of
        # what somebody half-remembers is an exception class name, which only
        # ever appears in the traceback.
        needle = f"%{q}%"
        terms.append(or_(LogRecord.message.ilike(needle), LogRecord.exc_text.ilike(needle)))
    if path:
        terms.append(LogRecord.path.startswith(path))
    if status is not None:
        terms.append(LogRecord.status == status)
    if user_id is not None:
        terms.append(LogRecord.user_id == user_id)
    if since is not None:
        terms.append(LogRecord.at >= since)
    if until is not None:
        terms.append(LogRecord.at <= until)
    return terms


def _page(query, cursor, limit):
    """Keyset window on `(at, id)`, matching the gallery's shared shape.

    Keyed on the pair, not on time alone: a flush writes a batch of records that
    can share a timestamp to the microsecond, and ordering by `at` by itself
    would drop or repeat one of them at every page boundary. Which for a log is
    worse than it sounds — the dropped line is as likely as any to be the one
    being looked for.
    """
    if cursor is not None:
        ts, row_id = cursor
        query = query.where(
            or_(
                LogRecord.at < ts,
                and_(LogRecord.at == ts, LogRecord.id < row_id),
            )
        )
    return query.order_by(LogRecord.at.desc(), LogRecord.id.desc()).limit(limit + 1)


async def search(db, *, filters: list, cursor=None, limit: int = PAGE_SIZE):
    """`(rows, next_cursor)`, newest first. `filters` already includes the level
    term if one was asked for."""
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    rows = (
        await db.execute(_page(select(LogRecord).where(*filters), cursor, limit))
    ).scalars().all()
    if len(rows) > limit:
        rows = list(rows[:limit])
        return rows, (rows[-1].at, rows[-1].id)
    return list(rows), None


async def level_counts(db, filters: list) -> dict:
    """How many of each level match — pass the filters WITHOUT the level term.

    These are the level buttons' badges: "there are 3 errors in what you are
    looking at" is what tells an operator where to go next, and it has to be
    true of the search minus the level choice rather than of the search
    including it.
    """
    rows = (
        await db.execute(
            select(LogRecord.level, func.count()).where(*filters).group_by(LogRecord.level)
        )
    ).all()
    counts = {name: 0 for name in LEVELS}
    for name, n in rows:
        counts[name] = n
    return counts
