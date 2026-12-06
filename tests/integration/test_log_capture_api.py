"""The log actually reaching Postgres, and never reaching a member.

The unit tests next door pin the handler's promises against an in-memory queue.
These drive the real thing: a request that fails leaves a row, a healthy one does
not, and — the assertion that matters most — a capture path that is broken cannot
take a response down with it.
"""
import logging

import pytest

from roundtable.logs import capture
from roundtable.models import async_session
from roundtable.models.log_record import LogRecord
from sqlalchemy import select

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _drain():
    capture._queue.clear()
    capture._dropped = 0
    yield
    capture._queue.clear()
    capture._dropped = 0


async def _rows() -> list[LogRecord]:
    async with async_session() as db:
        return list((await db.execute(select(LogRecord).order_by(LogRecord.at))).scalars())


async def test_queued_records_reach_the_table():
    """The integration app fixture deliberately skips `before_serving`, so the
    handler is attached here rather than by the app's own startup."""
    capture.install()
    logging.getLogger("roundtable.test").error("the sweep fell over")

    written = await capture.flush_once()

    assert written >= 1
    rows = [r for r in await _rows() if "sweep fell over" in r.message]
    assert len(rows) == 1
    assert rows[0].level == "error"
    assert rows[0].logger == "roundtable.test"
    # An application line carries no request context, and that absence is
    # meaningful rather than missing data.
    assert rows[0].path is None


async def test_a_refused_request_leaves_a_row_a_member_can_be_asked_about(client):
    """The question support actually gets is "it didn't work last night", and
    this is the row that answers it — what they asked for, what they got."""
    await client.get("/api/welcome")  # 401: no session

    await capture.flush_once()

    rows = [r for r in await _rows() if r.path == "/api/welcome"]
    assert len(rows) == 1
    assert rows[0].status == 401
    assert rows[0].method == "GET"
    assert rows[0].duration_ms is not None
    assert rows[0].level == "warning"


async def test_a_healthy_request_is_not_recorded(client, new_user, sign_in):
    """The default that makes the table worth keeping. A small community's
    healthy traffic is the overwhelming majority of its requests and none of it
    has ever been looked at."""
    await sign_in(client, await new_user("Ada"))
    await capture.flush_once()

    res = await client.get("/api/welcome")
    await capture.flush_once()

    assert res.status_code == 200
    assert [r for r in await _rows() if r.path == "/api/welcome" and r.status == 200] == []


async def test_the_log_viewer_does_not_record_itself(client, admin_client):
    """A feedback loop that fills the log with the act of reading it."""
    await client.get("/api/admin/logs")

    await capture.flush_once()

    assert [r for r in await _rows() if (r.path or "").startswith("/api/admin/logs")] == []


async def test_a_broken_capture_never_costs_the_response(client, monkeypatch):
    """The promise the whole feature rests on.

    If recording a request can fail the request, the log has made the system
    less reliable rather than more — and it would do so precisely when things
    are already going wrong, which is when it is being read.
    """
    def explode(*_a, **_kw):
        raise RuntimeError("the log writer is having a bad day")

    # Patched on `capture`, which is what `requests.py` calls THROUGH — it
    # imports the module rather than binding the function, precisely so this is
    # patchable. Binding it (`from ... import enqueue`) would leave this test
    # passing while exercising nothing, which is the trap.
    monkeypatch.setattr(capture, "enqueue", explode)
    assert capture.enqueue is explode

    res = await client.get("/api/welcome")

    assert res.status_code == 401  # answered normally, not a 500
    # And nothing was recorded, so the swallow is real rather than the hook
    # having quietly not run at all.
    await capture.flush_once()
    assert [r for r in await _rows() if r.path == "/api/welcome"] == []


async def test_the_member_is_recorded_when_there_is_one(client, new_user, sign_in):
    """Half of "what was this member doing when it broke" — the other half is
    the path, and they are on one row so the question is one query."""
    ada = await new_user("Ada")
    await sign_in(client, ada)

    await client.get("/api/admin/settings")  # 403: signed in, not an admin
    await capture.flush_once()

    rows = [r for r in await _rows() if r.path == "/api/admin/settings"]
    assert len(rows) == 1
    assert str(rows[0].user_id) == str(ada.id)
    assert rows[0].ip
