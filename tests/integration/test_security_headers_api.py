"""What the browser is told to refuse, on every response this app makes.

Three headers, set once in `security/headers.py` and applied by an
`after_request` hook. There was nothing before this: no framing rule, no
referrer policy, no content-type pinning anywhere in the app.

The reason this is a test file rather than three lines somebody trusts: a header
that stops being sent breaks NOTHING. The app keeps working, every other test
keeps passing, and the only symptom is that a protection is gone. That is the
same class of failure as the fonts guard and the log's dropped-record banner —
so the assertions below are deliberately spread across the response kinds that
get built by different code paths, because "it works on /api/config" has never
been the question.
"""
import os

import pytest

pytestmark = pytest.mark.integration

EXPECTED = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
}


def assert_carries_all_three(res, what: str):
    for name, value in EXPECTED.items():
        assert res.headers.get(name) == value, f"{what}: {name} was {res.headers.get(name)!r}"


class TestEveryKindOfResponse:
    """One case per code path that builds a response, because they differ."""

    async def test_an_api_answer(self, client):
        res = await client.get("/api/config")

        assert res.status_code == 200
        assert_carries_all_three(res, "/api/config")

    async def test_the_spa_shell(self, client):
        # Served by `send_file`/`send_from_directory` rather than by a view
        # returning a dict — a different response object entirely. (In the test
        # image there is no built frontend, so this is the 404 that path
        # returns; the point stands: it is the frontend blueprint's response.)
        res = await client.get("/")

        assert_carries_all_three(res, "the SPA route")

    async def test_a_404(self, client):
        res = await client.get("/api/there-is-no-such-route")

        assert res.status_code == 404
        assert_carries_all_three(res, "a 404")

    async def test_a_refusal(self, client):
        # The case most likely to be missed: an early return that never reaches
        # a handler. A response the app makes in order to say no is still a
        # response a browser renders.
        res = await client.get("/media/2026/08/nothing_800.webp")

        assert res.status_code == 401
        assert_carries_all_three(res, "an unauthenticated refusal")

    async def test_a_file_served_off_disk(self, client, new_user, sign_in):
        """The response `nosniff` exists for.

        A member-uploaded file leaving the server is the whole reason the
        content-type header is pinned — this is the path where a browser
        guessing "that looks like HTML" would run somebody's upload on our
        origin, with the reader's cookies attached.
        """
        from roundtable.config import Config

        relpath = "2026/08/headers_800.webp"
        path = os.path.join(Config.MEDIA_ROOT, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"bytes served verbatim")

        await sign_in(client, await new_user("Ada"))
        res = await client.get(f"/media/{relpath}")

        assert res.status_code == 200
        assert_carries_all_three(res, "a served rendition")


class TestTheOneThatIsEasyToBreakLater:
    async def test_frame_ancestors_is_in_the_enforcing_header(self, client):
        """Step 2 adds the rest of the policy in report-only mode, and this is
        the trap waiting there: browsers IGNORE `frame-ancestors` in
        `Content-Security-Policy-Report-Only`. Folding the two headers into one
        report-only header would read as a tidy-up, pass every other test here,
        and switch framing protection off.
        """
        res = await client.get("/api/config")

        assert "frame-ancestors 'none'" in res.headers.get("Content-Security-Policy", "")
        report_only = res.headers.get("Content-Security-Policy-Report-Only", "")
        assert "frame-ancestors" not in report_only, (
            "frame-ancestors is ignored in a report-only policy — it must stay in the "
            "enforcing header"
        )


class TestTheTwoSwitches:
    """enforcement and HSTS are admin settings, both off until set.

    Every case puts the switch back, through the same route: the header hook
    reads a per-worker cache, and a switch left on would leak into every test
    that runs after this one in the same process.
    """

    async def _set(self, client, **values):
        res = await client.patch("/api/admin/settings", json=values)
        assert res.status_code == 200, await res.get_json()

    async def test_enforcing_sends_the_whole_policy(self, client, new_user, sign_in):
        await sign_in(client, await new_user("Admin", is_admin=True))
        try:
            await self._set(client, csp_enforce=True)
            res = await client.get("/api/config")

            assert "default-src 'self'" in res.headers["Content-Security-Policy"]
            assert "frame-ancestors 'none'" in res.headers["Content-Security-Policy"]
            assert "Content-Security-Policy-Report-Only" not in res.headers
        finally:
            await self._set(client, csp_enforce=False)

    async def test_hsts_needs_the_switch_and_https(self, client, new_user, sign_in):
        await sign_in(client, await new_user("Admin", is_admin=True))
        try:
            await self._set(client, hsts_enabled=True)

            over_https = await client.get("/api/config", headers={"X-Forwarded-Proto": "https"})
            plain = await client.get("/api/config")

            assert over_https.headers.get("Strict-Transport-Security") == "max-age=31536000"
            assert "Strict-Transport-Security" not in plain.headers
        finally:
            await self._set(client, hsts_enabled=False)

    async def test_off_by_default(self, client):
        res = await client.get("/api/config", headers={"X-Forwarded-Proto": "https"})

        assert "Strict-Transport-Security" not in res.headers
        assert "Content-Security-Policy-Report-Only" in res.headers


async def test_a_browser_report_is_accepted_from_anyone(client):
    res = await client.post(
        "/api/csp-report",
        data='{"csp-report": {"effective-directive": "img-src", "blocked-uri": "https://x.test/a.png"}}',
        headers={"Content-Type": "application/csp-report"},
    )

    assert res.status_code == 204


async def test_a_malformed_report_is_not_an_error(client):
    res = await client.post("/api/csp-report", data="not json", headers={"Content-Type": "application/csp-report"})

    assert res.status_code == 204
