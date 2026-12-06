"""The log settings, readable without awaiting anything.

`after_request` runs on every single response, and the decision it makes there —
is this request worth a row, and how do I resolve its address — depends on
operator settings. Opening a session to ask would put a database round trip in
front of every response in the application, to serve a feature whose entire
promise is that it costs nothing to have.

So the values live in module state, refreshed by the log writer's own background
loop (`capture._loop`), and the hooks read them synchronously. Same trade the
suspension cache already makes and for the same reason: a setting an operator
just changed takes effect within `REFRESH_SECONDS` on each worker rather than
instantly. For "start recording everything, then go and reproduce it" that is
indistinguishable from instant.

Defaults are the shipped ones, so a worker that has not loaded yet — or cannot,
because the database is the thing being debugged — behaves sensibly rather than
not at all.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

# Long enough not to be a query worth counting, short enough that flipping the
# switch and going to reproduce something works on the first try.
REFRESH_SECONDS = timedelta(seconds=30)

_capture_all = False
# 1 = the required TLS proxy alone, which is what a stock deployment has
# (docs/reverse-proxy.md). Matches the column's own default.
_hops = 1
# security/headers.py reads these on every response, for the same reason.
_csp_enforce = False
_hsts = False
_loaded_at: datetime | None = None


def capture_all_requests() -> bool:
    return _capture_all


def proxy_hops() -> int:
    return _hops


def csp_enforce() -> bool:
    return _csp_enforce


def hsts_enabled() -> bool:
    return _hsts


def is_stale(now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return _loaded_at is None or now - _loaded_at > REFRESH_SECONDS


async def refresh(force: bool = False) -> None:
    """Reload from `site_settings`. Never raises.

    Swallowing is correct here rather than merely convenient: this is called
    from the log writer's loop, and a database that cannot answer is the exact
    situation where the logging must carry on doing whatever it can with the
    values it already had.
    """
    global _capture_all, _hops, _csp_enforce, _hsts, _loaded_at
    if not force and not is_stale():
        return
    try:
        from roundtable.invites.service import get_settings
        from roundtable.models import async_session

        async with async_session() as db:
            settings = await get_settings(db)
            _capture_all = bool(settings.log_capture_all_requests)
            _hops = settings.trusted_proxy_hops
            _csp_enforce = bool(settings.csp_enforce)
            _hsts = bool(settings.hsts_enabled)
        _loaded_at = datetime.now(timezone.utc)
    except Exception:  # noqa: BLE001 - keep the last known values
        pass
