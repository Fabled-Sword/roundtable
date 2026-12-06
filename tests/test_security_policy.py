"""The content policy and HSTS, built without a request.

The integration file pins that the headers reach every kind of response; this
one pins what they say, which is pure and needs no app.
"""
import base64
import hashlib

from roundtable.clientip import forwarded_https
from roundtable.security import reports
from roundtable.security.headers import build_policy, headers_for, inline_script_hashes


def _headers(**overrides):
    args = {"host": "rt.example.test", "enforce": False, "https": False, "hsts": False, "script_hashes": []}
    args.update(overrides)
    return headers_for(**args)


class TestTheContentPolicy:
    def test_reported_until_an_operator_enforces_it(self):
        h = _headers()

        assert h["Content-Security-Policy"] == "frame-ancestors 'none'"
        assert "default-src 'self'" in h["Content-Security-Policy-Report-Only"]

    def test_frame_ancestors_never_rides_in_the_report_only_header(self):
        """Browsers ignore it there, so folding the two would switch framing
        protection off while every other check stayed green."""
        assert "frame-ancestors" not in _headers()["Content-Security-Policy-Report-Only"]

    def test_enforcing_is_one_header_with_framing_kept(self):
        h = _headers(enforce=True)

        assert "Content-Security-Policy-Report-Only" not in h
        assert "default-src 'self'" in h["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in h["Content-Security-Policy"]

    def test_the_inline_theme_script_is_allowed_by_its_hash_and_nothing_else(self):
        policy = build_policy("rt.example.test", ["'sha256-abc='"])

        script = next(d for d in policy.split("; ") if d.startswith("script-src"))
        assert script == "script-src 'self' 'sha256-abc='"
        assert "unsafe-inline" not in script and "unsafe-eval" not in script

    def test_reports_go_to_this_app(self):
        assert "report-uri /api/csp-report" in build_policy("rt.example.test", [])

    def test_the_chat_socket_host_is_named(self):
        assert "wss://rt.example.test" in build_policy("rt.example.test", [])

    def test_a_host_header_cannot_write_its_own_directives(self):
        policy = build_policy("evil.test; script-src *", [])

        assert "evil.test" not in policy
        assert "script-src *" not in policy

    def test_embed_players_are_the_only_frames(self):
        frame = next(d for d in build_policy("h", []).split("; ") if d.startswith("frame-src"))
        assert "https://*.youtube-nocookie.com" in frame
        assert "'self'" not in frame and "*" not in frame.replace("https://*.", "")


def test_the_hash_is_of_the_script_actually_served(tmp_path):
    body = "\n  document.documentElement.dataset.theme = 'dark';\n"
    index = tmp_path / "index.html"
    index.write_text(f"<html><head><script>{body}</script>"
                     '<script type="module" src="/x.js"></script></head></html>')
    expected = "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"

    assert inline_script_hashes(str(index)) == [expected]


def test_no_shell_hashes_nothing(tmp_path):
    assert inline_script_hashes(str(tmp_path / "missing.html")) == []


class TestHsts:
    """HSTS is on only when switched on AND the trusted proxy says HTTPS."""

    def test_switched_on_over_https(self):
        assert _headers(hsts=True, https=True)["Strict-Transport-Security"] == "max-age=31536000"

    def test_never_over_plain_http(self):
        assert "Strict-Transport-Security" not in _headers(hsts=True, https=False)

    def test_never_unless_switched_on(self):
        assert "Strict-Transport-Security" not in _headers(hsts=False, https=True)


class TestWhatCountsAsHttps:
    def test_no_trusted_proxy_believes_no_header(self):
        assert forwarded_https("https", "http", hops=0) is False

    def test_one_trusted_proxy_is_believed(self):
        assert forwarded_https("https", "http", hops=1) is True

    def test_a_plain_request_is_plain(self):
        assert forwarded_https(None, "http", hops=1) is False

    def test_the_nearest_proxy_has_the_last_word(self):
        # A client-supplied "https" ahead of what our proxy saw does not count.
        assert forwarded_https("https, http", "http", hops=1) is False


class TestReports:
    def setup_method(self):
        reports._seen.clear()

    def test_a_repeat_is_logged_once(self):
        report = {"effective-directive": "script-src", "blocked-uri": "inline", "document-uri": "https://h/"}

        assert reports.record(report) is True
        assert reports.record(report) is False

    def test_a_flood_stops_being_written(self, monkeypatch):
        monkeypatch.setattr(reports, "_MAX_DISTINCT", 2)
        for n in range(2):
            assert reports.record({"blocked-uri": f"https://x{n}.test/"}) is True

        assert reports.record({"blocked-uri": "https://x9.test/"}) is False
