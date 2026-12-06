"""What the phone is told about the build waiting for it.

Version NAMES used to carry the whole decision, and on 2026-08-24 that cost the
dev channel its updates outright — a `-dev` suffix made the app's parser reject
the string, so every dev build compared as "nothing newer" and said nothing
about why. The endpoint answers with three separate values now: a name to show,
an integer to compare, and a channel to report.

Parsing edges live in tests/test_client_sidecar.py, which needs no session. What
is pinned here is the CONTRACT the app reads — including the two shapes of
"nothing to offer", which must stay 404s rather than becoming errors.
"""
import json

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def bundled(tmp_path, monkeypatch):
    """Stand in for the APK + sidecar CI bakes into the image.

    The APK's bytes are never read — only its size is reported — so a short file
    is a faithful stand-in and a 25MB one would only be slower.
    """

    def _bundle(sidecar, apk: bytes = b"not really an apk"):
        body = sidecar if isinstance(sidecar, str) else json.dumps(sidecar)
        (tmp_path / "roundtable.apk").write_bytes(apk)
        (tmp_path / "roundtable.apk.version").write_text(body, encoding="utf-8")
        monkeypatch.setenv("ROUNDTABLE_CLIENT_APK_DIR", str(tmp_path))
        return tmp_path

    return _bundle


@pytest.fixture
async def member(new_user, sign_in, client):
    user = await new_user("Ana")
    await sign_in(client, user)
    return user


async def test_the_three_values_reach_the_app(client, member, bundled):
    bundled(
        {"version": "2026.08.28.1432", "version_code": 3505892, "channel": "dev"},
        apk=b"x" * 1234,
    )

    res = await client.get("/api/client/version")

    assert res.status_code == 200
    assert await res.get_json() == {
        "version": "2026.08.28.1432",
        "version_code": 3505892,
        "channel": "dev",
        "apk_url": "/api/client/apk",
        "size_bytes": 1234,
    }


async def test_a_build_that_cannot_say_its_channel_omits_the_key(client, member, bundled):
    """Absent, not blank. An APK built before the field existed says "I don't
    know" by not having the key, and every later reason to not know reuses that
    path instead of adding a second spelling of unknown."""
    bundled({"version": "2026.08.28.1432", "version_code": 3505892})

    res = await client.get("/api/client/version")

    assert res.status_code == 200
    assert "channel" not in await res.get_json()


async def test_an_unexpected_channel_is_reported_not_dropped(client, member, bundled):
    """Verbatim rather than checked against a list of known channels. A build
    claiming something surprising is more useful shown than silently discarded —
    the whole family of bugs behind this endpoint is things going quiet."""
    bundled({"version": "2026.08.28.1432", "version_code": 3505892, "channel": "canary"})

    res = await client.get("/api/client/version")

    assert (await res.get_json())["channel"] == "canary"


async def test_no_code_costs_the_code_and_not_the_answer(client, member, bundled):
    """Reports no code, which sends the app back to comparing names — degraded,
    but the update check still works. Answering 500 here would strand every
    phone on the instance."""
    bundled({"version": "2026.08.28.1432"})

    res = await client.get("/api/client/version")

    assert res.status_code == 200
    body = await res.get_json()
    assert body["version"] == "2026.08.28.1432"
    assert body["version_code"] is None


async def test_the_apk_checksum_reaches_the_app_and_only_a_real_one(client, member, bundled):
    digest = "AB" * 32
    bundled({"version": "2026.10.17.1700", "version_code": 3612000, "sha256": digest})
    res = await client.get("/api/client/version")
    assert (await res.get_json())["sha256"] == digest.lower()

    # Not a SHA-256: omitted, the same as a sidecar that predates the field.
    bundled({"version": "2026.10.17.1700", "version_code": 3612000, "sha256": "not-a-digest"})
    res = await client.get("/api/client/version")
    assert "sha256" not in await res.get_json()


@pytest.mark.parametrize("code", ["3505892", True, 3505892.0, None])
async def test_a_code_that_is_not_an_integer_is_no_code(client, member, bundled, code):
    """`True` is in this list on purpose: bool subclasses int in Python, so it
    passes a bare isinstance check and then compares as 1 — older than every
    real build, which reads as "you are up to date" forever."""
    bundled({"version": "2026.08.28.1432", "version_code": code})

    res = await client.get("/api/client/version")

    assert res.status_code == 200
    assert (await res.get_json())["version_code"] is None


async def test_a_sidecar_in_the_old_format_reads_as_no_channel(client, member, bundled):
    """The changeover window, made explicit. The sidecar is written by the
    Android repo and baked in beside the APK it describes, so a server meets an
    older one only between the two repos landing — and only until its next
    build. This is a 404 the app already shrugs at, not an error."""
    bundled("2026.08.24.1 3505892")

    res = await client.get("/api/client/version")

    assert res.status_code == 404
    assert (await res.get_json())["error"] == "no_client_version"


async def test_no_bundled_apk_is_a_miss_not_a_failure(client, member, tmp_path, monkeypatch):
    """Dev images carry no APK. That is "no update channel", which the app is
    built to shrug at — it must not read as an outage."""
    monkeypatch.setenv("ROUNDTABLE_CLIENT_APK_DIR", str(tmp_path))

    res = await client.get("/api/client/version")

    assert res.status_code == 404
    assert (await res.get_json())["error"] == "no_client_apk"


async def test_an_apk_with_no_sidecar_is_a_miss(client, member, tmp_path, monkeypatch):
    """A half-published release: the pair is uploaded as two assets, and the
    window between them must not offer a build whose version is unknown."""
    (tmp_path / "roundtable.apk").write_bytes(b"x")
    monkeypatch.setenv("ROUNDTABLE_CLIENT_APK_DIR", str(tmp_path))

    res = await client.get("/api/client/version")

    assert res.status_code == 404
    assert (await res.get_json())["error"] == "no_client_version"


async def test_the_download_is_named_for_the_version_alone(client, member, bundled):
    """The second reader of the same file, and the one that was quietly wrong:
    it interpolated the sidecar's entire contents, so the download arrived as
    `roundtable-2026.08.26-dev.0844 3498502.apk`."""
    bundled({"version": "2026.08.28.1432", "version_code": 3505892, "channel": "dev"})

    res = await client.get("/api/client/apk")

    assert res.status_code == 200
    assert res.headers["Content-Disposition"] == 'attachment; filename="roundtable-2026.08.28.1432.apk"'


async def test_a_stranger_is_not_told_what_is_bundled(client, bundled):
    """The APK is a 25MB anonymous-bandwidth vector, and the check runs
    post-login anyway."""
    bundled({"version": "2026.08.28.1432", "version_code": 3505892})

    res = await client.get("/api/client/version")

    assert res.status_code == 401


async def test_re_checking_a_copy_you_have_costs_no_allowance(client, member, bundled):
    """The download allows three whole copies a minute. Asking whether your copy
    is still current is not a copy, so it answers 304 however often it is asked
    and leaves the allowance for the download that matters."""
    sha = "ab" * 32
    bundled({"version": "2026.12.05.1500", "version_code": 3_600_000, "sha256": sha})
    etag = f'"{sha}"'

    for _ in range(4):
        res = await client.get("/api/client/apk", headers={"If-None-Match": etag})
        assert res.status_code == 304

    res = await client.get("/api/client/apk")
    assert res.status_code == 200
