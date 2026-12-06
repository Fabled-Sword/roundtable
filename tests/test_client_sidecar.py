"""Reading the version contract the Android repo writes.

The sidecar is the one file in this codebase produced by a DIFFERENT repo and
fetched over the network at image-build time, so every way it can be wrong is a
way this server can be wrong. It went from `"<name> <code>"` to JSON on
2026-08-28 to make room for a third value (the channel) — a positional format
had nowhere to put one without the first-space split silently swallowing it.

These are the parsing edges. What the ENDPOINT answers with them lives in
tests/integration/test_client_version_api.py, which needs a session.
"""
import json

import pytest

from roundtable.client.routes import _download_name, _read_sidecar


@pytest.fixture
def sidecar(tmp_path, monkeypatch):
    """Write a sidecar and point the reader at it. Takes text, not a dict, so a
    test can hand it something that is not JSON at all."""

    def _write(contents):
        body = contents if isinstance(contents, str) else json.dumps(contents)
        (tmp_path / "roundtable.apk.version").write_text(body, encoding="utf-8")
        monkeypatch.setenv("ROUNDTABLE_CLIENT_APK_DIR", str(tmp_path))
        return tmp_path

    return _write


def test_it_reads_the_three_values(sidecar):
    sidecar({"version": "2026.08.28.1432", "version_code": 3505892, "channel": "dev"})

    assert _read_sidecar() == {
        "version": "2026.08.28.1432",
        "version_code": 3505892,
        "channel": "dev",
    }


def test_a_missing_file_is_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUNDTABLE_CLIENT_APK_DIR", str(tmp_path))

    assert _read_sidecar() is None


def test_the_old_space_separated_sidecar_reads_as_absent(sidecar):
    """Deliberate, and the reason it is safe: the sidecar is baked into the
    image beside the APK it describes, so a server only meets an older one
    during the changeover, and only until the next build. "No update channel"
    for one build is recoverable. The alternative — keeping a parser for both
    shapes — is a compatibility path this project does not keep."""
    sidecar("2026.08.24.1 3505892")

    assert _read_sidecar() is None


def test_malformed_json_reads_as_absent_rather_than_raising(sidecar):
    """A truncated download must not 500 every update check on the instance."""
    sidecar('{"version": "2026.08.28.1432"')

    assert _read_sidecar() is None


def test_json_that_is_not_an_object_reads_as_absent(sidecar):
    sidecar('"2026.08.28.1432"')

    assert _read_sidecar() is None


@pytest.mark.parametrize("version", [None, "", "   ", 20260828, {"nested": "thing"}])
def test_without_a_readable_version_it_is_not_a_sidecar(sidecar, version):
    """Everything else in the file is optional; this is the field both callers
    need, so a file lacking it is worth nothing to either."""
    sidecar({"version": version, "version_code": 3505892})

    assert _read_sidecar() is None


class TestDownloadName:
    """What the APK is called once it is in somebody's downloads folder."""

    def test_it_carries_the_version_alone(self, sidecar):
        """It used to interpolate the file's ENTIRE contents, so the download
        arrived as `roundtable-2026.08.26-dev.0844 3498502.apk` — the ordering
        key, and a space, in a filename. Two readers of one file, only one of
        them parsing it."""
        sidecar({"version": "2026.08.28.1432", "version_code": 3505892, "channel": "dev"})

        assert _download_name() == "roundtable-2026.08.28.1432.apk"

    def test_an_unreadable_sidecar_leaves_the_plain_name(self, sidecar):
        sidecar("not json")

        assert _download_name() == "roundtable.apk"

    def test_it_cannot_be_used_to_break_out_of_the_header(self, sidecar):
        """The value crosses a repo boundary and lands inside a quoted
        Content-Disposition header. A quote would truncate the filename; a CRLF
        would end the header early and start writing new ones."""
        sidecar({"version": '2026.08.28"\r\nX-Injected: yes'})

        name = _download_name()

        # The tail survives the filter — the point is not that the value stays
        # readable, it is that nothing structural does.
        assert name == "roundtable-2026.08.28X-Injectedyes.apk"
        assert '"' not in name
        assert "\r" not in name and "\n" not in name
