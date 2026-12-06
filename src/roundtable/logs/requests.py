"""One row for a request that went wrong, so support has something to read.

The question a self-hosted operator actually gets is "it didn't work for me last
night" — and answering it needs the request, not the application's own
narration. Method, path, status, how long it took, who it was, where from.

**Only requests that failed or were slow**, unless the operator turns on
`log_capture_all_requests` while chasing something. That default is the
difference between a table worth keeping and one that is mostly presence pings:
counted honestly, a small community's healthy traffic is the overwhelming
majority of its requests and none of it has ever been looked at.

Nothing here is allowed to affect the response. The hook runs after the handler
has produced one, enqueues in memory, and returns it untouched — the same
contract as `logs/capture.py`, for the same reason.
"""
from __future__ import annotations

import time

from roundtable.logs import capture
from roundtable.models.log_record import ERROR, INFO, WARNING

# The name these rows carry in the viewer's `logger` column. Deliberately NOT
# under `roundtable.logs`: that prefix is what the handler refuses in order to
# avoid feeding itself, and a request row sharing it would read as the log
# talking about the log.
LOGGER_NAME = "roundtable.request"

# Slower than this and the request is worth a row even though it worked. Set
# where a person starts to notice: below it nobody has ever filed a complaint,
# above it is the shape of "the app feels slow" that is otherwise unmeasurable
# after the fact.
SLOW_MS = 2000

# Never recorded, whatever the settings say. The log viewer polling its own
# table is a feedback loop that fills the log with the act of reading it, and
# the health endpoint is a monitor hitting the box every few seconds forever.
_NEVER = ("/api/admin/logs", "/health")

_STARTED = "_rt_log_started_at"


def _level(status: int, slow: bool) -> str:
    if status >= 500:
        return ERROR
    if status >= 400 or slow:
        # A 4xx is the member being told no, which is usually correct and
        # occasionally the bug — worth keeping, not worth alarming about.
        return WARNING
    return INFO


def install(app) -> None:
    """Wire the two hooks. Called once from `create_app`."""

    @app.before_request
    async def _mark_start() -> None:
        from quart import g

        setattr(g, _STARTED, time.monotonic())

    @app.after_request
    async def _record(response):
        # Wrapped whole: this runs on every single response, and a bug in it
        # must cost a log line rather than the response the member is waiting
        # for. Silent for the reason capture.py is silent — complaining here
        # goes through logging, and logging is what is misbehaving.
        try:
            _capture(response)
        except Exception:  # noqa: BLE001 - never at the expense of the response
            pass
        return response


def _capture(response) -> None:
    from quart import g, request

    path = request.path
    if path.startswith(_NEVER):
        return

    started = getattr(g, _STARTED, None)
    duration_ms = int((time.monotonic() - started) * 1000) if started else None
    slow = duration_ms is not None and duration_ms >= SLOW_MS
    status = response.status_code
    if not (status >= 400 or slow or _capture_all()):
        return

    from roundtable.auth.sessions import current_user_id

    capture.enqueue(
        {
            "at": _now(),
            "level": _level(status, slow),
            "logger": LOGGER_NAME,
            "message": f"{request.method} {path} -> {status}",
            "exc_text": None,
            "method": request.method,
            "path": path,
            "status": status,
            "duration_ms": duration_ms,
            "user_id": current_user_id(),
            "ip": _ip(),
        }
    )


def _capture_all() -> bool:
    """Whether the operator has asked for every request.

    Read from a per-worker cache rather than the database: this is consulted on
    every response, and a settings SELECT per request is exactly the cost this
    module promised not to add. The cache means flipping the switch takes effect
    within `settings_cache.REFRESH_SECONDS` rather than instantly, which is the right trade
    for something an operator turns on and then goes looking.
    """
    from roundtable.logs.settings_cache import capture_all_requests

    return capture_all_requests()


def _ip() -> str | None:
    """The caller's address, resolved through the trusted-proxy hop count.

    Best-effort: `clientip.resolve_client_ip` is pure, but the hop count lives
    in settings, so this reads the same cache `_capture_all` does rather than
    touching the database from a response hook.
    """
    from quart import request

    from roundtable.clientip import resolve_client_ip
    from roundtable.logs.settings_cache import proxy_hops

    try:
        return resolve_client_ip(
            request.headers.get("X-Forwarded-For"), request.remote_addr, proxy_hops()
        )
    except Exception:  # noqa: BLE001 - an unparseable header is not worth a 500
        return None


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)
