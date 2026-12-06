"""Reading the log back through the admin endpoint.

The filters are the feature — a log you cannot narrow is a log nobody reads. So
these drive the questions an operator actually asks, against real rows: what is
broken, what happened to this member, what is wrong with one subsystem, what
happened in that half hour, and "I remember some of the wording".
"""
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest

from roundtable.models import async_session
from roundtable.models.log_record import LogRecord

pytestmark = pytest.mark.integration

NOW = datetime(2026, 8, 30, 12, 0, tzinfo=timezone.utc)


async def _write(**overrides) -> uuid.UUID:
    row_id = uuid.uuid4()
    fields = {
        "id": row_id,
        "at": NOW,
        "level": "info",
        "logger": "roundtable.test",
        "message": "something happened",
        "exc_text": None,
        "method": None,
        "path": None,
        "status": None,
        "duration_ms": None,
        "user_id": None,
        "ip": None,
        **overrides,
    }
    async with async_session() as db:
        db.add(LogRecord(**fields))
        await db.commit()
    return row_id


async def _get(client, query: str = "") -> dict:
    res = await client.get(f"/api/admin/logs{query}")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def test_a_stranger_cannot_read_the_log(client):
    """It holds addresses, member ids and tracebacks — the whole point of
    putting it behind admin."""
    res = await client.get("/api/admin/logs")
    assert res.status_code in (401, 403)


async def test_an_ordinary_member_cannot_read_it_either(client, new_user, sign_in):
    await sign_in(client, await new_user("Boris"))
    res = await client.get("/api/admin/logs")
    assert res.status_code == 403


async def test_newest_first(client, admin_client):
    await _write(message="older", at=NOW - timedelta(hours=1))
    await _write(message="newer", at=NOW)

    body = await _get(client)

    assert [i["message"] for i in body["items"]][:2] == ["newer", "older"]


async def test_a_level_filter_is_a_floor(client, admin_client):
    """The decision worth pinning. Asking for warnings and NOT being shown the
    error underneath it hides the worse version of the thing being looked for."""
    await _write(level="info", message="chatter")
    await _write(level="warning", message="odd")
    await _write(level="error", message="broken")

    body = await _get(client, "?level=warning")

    assert sorted(i["message"] for i in body["items"]) == ["broken", "odd"]


async def test_the_level_counts_ignore_the_level_filter(client, admin_client):
    """They are the level buttons' badges. Counted with the floor applied they
    would read zero beside every level except the one already selected, which is
    precisely the information an operator is using them to find."""
    await _write(level="info")
    await _write(level="error")
    await _write(level="error")

    body = await _get(client, "?level=error")

    assert len(body["items"]) == 2
    assert body["counts"]["error"] == 2
    assert body["counts"]["info"] == 1, "the count must survive the level filter"


async def test_a_logger_filter_matches_by_prefix(client, admin_client):
    """So `roundtable.media` finds `roundtable.media.transcode` without an
    operator having to know the module layout of what they are debugging."""
    await _write(logger="roundtable.media.transcode", message="mine")
    await _write(logger="roundtable.jobs", message="theirs")

    body = await _get(client, "?logger=roundtable.media")

    assert [i["message"] for i in body["items"]] == ["mine"]


async def test_search_reaches_into_the_traceback(client, admin_client):
    """Half of what somebody half-remembers is an exception class name, and that
    only ever appears in the traceback."""
    await _write(message="it broke", exc_text="Traceback...\nOversizeAnimationError: too big")

    body = await _get(client, "?q=OversizeAnimation")

    assert [i["message"] for i in body["items"]] == ["it broke"]


async def test_one_members_lines(client, admin_client, new_user):
    """"What happened to this member" — the support question, as one query."""
    ada = await new_user("Ada")
    await _write(user_id=ada.id, message="hers", status=403, path="/api/admin/settings")
    await _write(message="somebody else's")

    body = await _get(client, f"?user={ada.id}")

    assert [i["message"] for i in body["items"]] == ["hers"]
    assert body["items"][0]["status"] == 403


async def test_a_time_window(client, admin_client):
    await _write(message="before", at=NOW - timedelta(days=2))
    await _write(message="during", at=NOW)

    # `quote`, because an aware ISO timestamp ends in `+00:00` and `+` is how a
    # query string spells a space. Sent raw it arrives as `...00:00 00:00`,
    # fails to parse, and the filter matches everything — which is exactly how
    # this shipped and what the next two tests are about.
    since = quote((NOW - timedelta(hours=1)).isoformat())
    body = await _get(client, f"?since={since}")

    assert [i["message"] for i in body["items"]] == ["during"]


async def test_an_unencoded_offset_still_filters(client, admin_client):
    """The client's mistake, and a copied URL's, repaired rather than ignored.

    Anchored to a trailing `HH:MM`, so the legitimate space-separated form is
    untouched — which the naive test below still proves.
    """
    await _write(message="before", at=NOW - timedelta(days=2))
    await _write(message="during", at=NOW)

    raw = (NOW - timedelta(hours=1)).isoformat()  # deliberately NOT encoded
    body = await _get(client, f"?since={raw}")

    assert [i["message"] for i in body["items"]] == ["during"]
    assert body["ignored"] == []


async def test_a_naive_timestamp_is_read_as_utc(client, admin_client):
    """What a date picker sends. Comparing naive against an aware column raises
    rather than comparing wrongly, so it would take the page down instead of
    filtering it."""
    await _write(message="during", at=NOW)

    naive = (NOW - timedelta(hours=1)).replace(tzinfo=None).isoformat()
    body = await _get(client, f"?since={naive}")

    assert [i["message"] for i in body["items"]] == ["during"]


async def test_an_unparseable_filter_shows_the_log_rather_than_an_error(client, admin_client):
    """These come from a picker and a text box. Somebody halfway through typing
    a date should see an unfiltered list, not an error where their logs were."""
    await _write(message="still here")

    body = await _get(client, "?since=halfway-through-ty&status=abc&user=nonsense&level=banana")

    assert [i["message"] for i in body["items"]] == ["still here"]


async def test_a_filter_that_could_not_be_understood_says_so(client, admin_client):
    """Leniency without silence.

    Ignoring a half-typed date is right; being QUIET about it is not — a `since`
    that matched everything looked exactly like one that worked, which is how
    the unencoded-offset bug shipped and passed review. The UI can now say the
    date was not understood instead of showing an unfiltered list that looks
    filtered.
    """
    await _write(message="still here")

    body = await _get(client, "?since=halfway-through-ty&status=abc&user=nonsense&level=banana")

    assert sorted(body["ignored"]) == ["level", "since", "status", "user"]


async def test_filters_that_were_understood_are_not_reported(client, admin_client):
    await _write(message="still here")

    body = await _get(client, "?level=info&status=200")

    assert body["ignored"] == []


async def test_paging_does_not_drop_a_row_that_shares_a_timestamp(client, admin_client):
    """A flush writes a batch that can share `at` to the microsecond. Keyed on
    time alone, the page boundary would drop or repeat one — and the dropped
    line is as likely as any to be the one being looked for."""
    for i in range(5):
        await _write(message=f"line {i}", at=NOW)

    first = await _get(client, "?limit=2")
    second = await _get(client, f"?limit=2&cursor={first['next_cursor']}")
    third = await _get(client, f"?limit=2&cursor={second['next_cursor']}")

    seen = [i["message"] for page in (first, second, third) for i in page["items"]]
    assert sorted(seen) == ["line 0", "line 1", "line 2", "line 3", "line 4"]
    assert len(seen) == len(set(seen)), "a row was repeated across pages"


async def test_the_writers_health_rides_along(client, admin_client):
    """A full queue drops records. An operator reading a suspiciously quiet log
    has to be able to tell "nothing happened" from "nothing is being written
    down" — so the counter travels with every page."""
    body = await _get(client)

    assert "dropped" in body
    assert "queued" in body
