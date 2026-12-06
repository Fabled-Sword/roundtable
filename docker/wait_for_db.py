#!/usr/bin/env python3
"""Wait for the database before migrating and serving.

Runs first in the image's command, so the app copes with its database starting
after it, or being slow to answer on slow storage, without a healthcheck or a
`depends_on` condition in the compose file. Swarm ignores `depends_on` anyway.

Bounded: after WAIT_S it gives up and exits non-zero, and the orchestrator's
default restart policy starts it again. A database that is merely slow is
waited for rather than treated as an error.
"""
import asyncio
import sys
import time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

# The same setting the app reads, default included.
from roundtable.config import Config

WAIT_S = 600
# Between attempts: starts short so a normal start is quick, grows so a long
# outage is not hammered.
FIRST_PAUSE_S = 1.0
MAX_PAUSE_S = 15.0


async def reachable(url: str) -> str | None:
    """None when the database answers, otherwise why not."""
    engine = create_async_engine(url, pool_pre_ping=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return None
    except Exception as exc:  # any failure to connect means "not yet"
        return f"{type(exc).__name__}: {exc}".splitlines()[0][:200]
    finally:
        await engine.dispose()


async def main() -> int:
    url = Config.DATABASE_URL
    deadline = time.monotonic() + WAIT_S
    pause = FIRST_PAUSE_S
    while True:
        problem = await reachable(url)
        if problem is None:
            return 0
        if time.monotonic() >= deadline:
            print(f"database not reachable after {WAIT_S}s: {problem}", file=sys.stderr)
            return 1
        print(f"waiting for the database: {problem}", file=sys.stderr)
        await asyncio.sleep(pause)
        pause = min(pause * 2, MAX_PAUSE_S)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
