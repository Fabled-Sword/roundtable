"""A phone's crash report reaches the admin Logs.

What is pinned: a report lands as one ERROR on `roundtable.client` with the
trace carried as its `detail` (capture stores that as the row's trace; see
test_log_capture), signed out works, junk is refused, and one device cannot
stream them. Read through caplog, not capture's queue, which the background
writer drains.
"""
import logging

import pytest

pytestmark = pytest.mark.integration

REPORT = {
    "kind": "exception",
    "summary": "java.lang.IllegalStateException: boom",
    "detail": "Thread: main\n\njava.lang.IllegalStateException: boom\n\tat a.b.C.d(C.kt:1)",
    "version": "2026.10.17.1800",
    "device": "Google Pixel 6 Pro (Android 17)",
}


@pytest.fixture
def crashes(caplog):
    caplog.set_level(logging.WARNING, logger="roundtable.client")
    return lambda: [r for r in caplog.records if r.name == "roundtable.client"]


async def test_a_report_becomes_one_error_with_its_trace(client, new_user, sign_in, crashes):
    user = await new_user("Ana")
    await sign_in(client, user)

    res = await client.post("/api/client/crash", json=REPORT)

    assert res.status_code == 204
    [record] = crashes()
    assert record.levelno == logging.ERROR
    assert "IllegalStateException: boom" in record.getMessage()
    assert f"for user {user.id}" in record.getMessage()
    assert "at a.b.C.d" in record.detail
    assert "at a.b.C.d" not in record.getMessage()


async def test_signed_out_is_accepted(client, crashes):
    res = await client.post("/api/client/crash", json=REPORT)

    assert res.status_code == 204
    assert "signed out" in crashes()[0].getMessage()


async def test_something_that_is_not_a_report_is_refused(client, crashes):
    for body in ({"kind": "exception"}, {"summary": "   "}, ["a list"]):
        res = await client.post("/api/client/crash", json=body)
        assert res.status_code == 400
    assert crashes() == []


async def test_one_device_cannot_stream_reports(client, new_user, sign_in):
    await sign_in(client, await new_user("Bo"))

    codes = [(await client.post("/api/client/crash", json=REPORT)).status_code for _ in range(6)]

    assert codes[:5] == [204] * 5
    assert codes[5] == 429


async def test_a_caught_background_error_is_a_warning_not_a_crash(client, new_user, sign_in, crashes):
    await sign_in(client, await new_user("Cy"))

    res = await client.post("/api/client/crash", json={**REPORT, "kind": "background"})

    assert res.status_code == 204
    [record] = crashes()
    assert record.levelno == logging.WARNING
    assert "caught a background error" in record.getMessage()


async def test_background_errors_do_not_spend_the_crash_limit(client, new_user, sign_in):
    await sign_in(client, await new_user("Di"))

    for _ in range(5):
        await client.post("/api/client/crash", json={**REPORT, "kind": "background"})
    res = await client.post("/api/client/crash", json=REPORT)

    assert res.status_code == 204
