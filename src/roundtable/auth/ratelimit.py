import hmac
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from roundtable.config import Config
from roundtable.models.rate_limit import RateLimitEvent

# No window may be longer than this, because `retention.py` sweeps the table on
# it. The two numbers are one decision: a limiter with a window longer than the
# sweep would have its own evidence deleted underneath it and quietly stop
# limiting, which is the failure mode that leaves no trace. Enforced in check()
# rather than left as a comment for the same reason. The longest window in the
# app today is an hour.
MAX_WINDOW_SECONDS = 24 * 60 * 60


def identity(scope: str, value: str) -> str:
    """A bucket key for something that identifies a person.

    The limiter only ever compares bucket keys for equality — it has never had a
    use for the address or the mailbox itself. So it stops storing them: an
    `ip`/`email` goes in, and what lands in the table is a digest that answers
    "same one again?" and nothing else.

    Keyed, not a bare digest. IPv4 is four billion values; a plain SHA-256 of an
    address is a reversible encoding of it, undone with a laptop and an
    afternoon. HMAC under the instance's own secret is not.

    `scope` is inside the digest as well as outside it, so one address in
    `login:ip` and in `register:ip` produces two unrelated keys and the table
    cannot be used to follow somebody between surfaces.

    Config.SECRET_KEY is set at boot before anything serves (app.py), the same
    guarantee auth.tokens relies on.

    NOT for internal ids. The soundboard and client-update buckets carry a
    user_id and a room_id, and those stay readable on purpose: they are primary
    keys, already sitting in a dozen tables with foreign keys pointing at them,
    and anybody reading this table has the database anyway. Digesting them would
    cost a debugging affordance and protect nothing. An address or a mailbox is
    the other thing entirely — an identifier from OUTSIDE the system, which
    nothing else here stores, and which this table had been quietly accumulating.
    That difference is the whole reason this function exists; the retention sweep
    is what bounds the rest.
    """
    digest = hmac.new(
        Config.SECRET_KEY.encode("utf-8"), f"{scope}:{value}".encode("utf-8"), sha256
    ).hexdigest()
    # 128 bits — collision-proof for a counter table, and short enough to read
    # in a log line.
    return f"{scope}:{digest[:32]}"


class RateLimitExceeded(Exception):
    def __init__(self, bucket: str, retry_after_seconds: int):
        super().__init__(f"rate limit exceeded for {bucket}")
        self.bucket = bucket
        self.retry_after_seconds = retry_after_seconds


async def check(session: AsyncSession, bucket: str, limit: int, window_seconds: int) -> None:
    """Sliding-window gate: raise RateLimitExceeded if the bucket already holds
    `limit` events within the past `window_seconds`. Records nothing — pair
    with record() when only some outcomes should spend the budget (e.g. failed
    logins count, successful ones don't)."""
    if window_seconds > MAX_WINDOW_SECONDS:
        raise ValueError(
            f"window of {window_seconds}s outlives the retention sweep "
            f"({MAX_WINDOW_SECONDS}s), so this limiter would lose its own events"
        )
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=window_seconds)

    # Prune expired events for this bucket
    await session.execute(
        delete(RateLimitEvent).where(
            RateLimitEvent.bucket == bucket, RateLimitEvent.event_at < cutoff
        )
    )

    count = await session.scalar(
        select(func.count(RateLimitEvent.id)).where(RateLimitEvent.bucket == bucket)
    )

    if count >= limit:
        oldest = await session.scalar(
            select(func.min(RateLimitEvent.event_at)).where(RateLimitEvent.bucket == bucket)
        )
        retry_after = (
            int((oldest + timedelta(seconds=window_seconds) - now).total_seconds())
            if oldest
            else window_seconds
        )
        raise RateLimitExceeded(bucket, retry_after_seconds=max(retry_after, 1))


async def record(session: AsyncSession, bucket: str) -> None:
    """Spend one unit of a bucket's budget (the write half of check())."""
    session.add(RateLimitEvent(bucket=bucket, event_at=datetime.now(timezone.utc)))
    await session.flush()


async def check_and_record(session: AsyncSession, bucket: str, limit: int, window_seconds: int) -> None:
    """Sliding-window rate limiter where every attempt spends budget: raises
    RateLimitExceeded if the bucket has already hit `limit` events within the
    past `window_seconds`, otherwise records this event."""
    await check(session, bucket, limit, window_seconds)
    await record(session, bucket)
