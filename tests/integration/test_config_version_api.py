"""What a running instance says about which build it is.

`APP_VERSION` was baked into the image by the Dockerfile and read by NOTHING —
no health field, no admin line, no reader anywhere in the source. The build knew
its own version and had no way to say it, which made "which version are you on?"
a question only the person holding the deploy could answer.

It is public on purpose. The instinct to gate it as information disclosure does
not survive contact: the JS bundle and its asset hashes fingerprint the build to
anyone who looks, while hiding the number costs a member the one sentence that
makes a bug report actionable.

What the line READS as is pinned on the client, in
frontend/src/utils/__tests__/buildLine.test.ts. What is pinned here is the
contract: two optional fields, absent rather than blank.
"""
import pytest

from roundtable.config import Config

pytestmark = pytest.mark.integration


@pytest.fixture
def build(monkeypatch):
    """Stand in for what the image build baked in."""

    def _set(version: str = "", channel: str = ""):
        monkeypatch.setattr(Config, "APP_VERSION", version)
        monkeypatch.setattr(Config, "APP_CHANNEL", channel)

    return _set


async def test_a_build_that_knows_itself_says_both(client, build):
    build(version="2026.08.28.1634", channel="dev")

    res = await client.get("/api/config")

    assert res.status_code == 200
    body = await res.get_json()
    assert body["version"] == "2026.08.28.1634"
    assert body["channel"] == "dev"


async def test_a_stranger_is_told_too(client, build):
    """No session, and that is the point — the version rides the same public
    bootstrap payload as `service` and the login providers."""
    build(version="2026.08.28.1634", channel="stable")

    res = await client.get("/api/config")

    assert res.status_code == 200
    assert (await res.get_json())["version"] == "2026.08.28.1634"


async def test_a_build_that_cannot_say_omits_the_keys(client, build):
    """A hand-run `docker build`, or an image from before the derivation. Absent,
    not blank: the client tells "no version key" apart from "a version that is
    empty" only if we never send the second one."""
    build()

    res = await client.get("/api/config")

    assert res.status_code == 200
    body = await res.get_json()
    assert "version" not in body
    assert "channel" not in body


async def test_a_channel_without_a_version_still_reports_the_channel(client, build):
    """The two are independent fields, not a pair. Half an answer beats none."""
    build(channel="dev")

    res = await client.get("/api/config")

    body = await res.get_json()
    assert "version" not in body
    assert body["channel"] == "dev"


async def test_the_service_marker_is_untouched(client, build):
    """The app refuses a server address whose /api/config does not carry this,
    so adding fields beside it must not disturb it."""
    build(version="2026.08.28.1634", channel="dev")

    res = await client.get("/api/config")

    assert (await res.get_json())["service"] == "roundtable"
