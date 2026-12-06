"""Light pure-function tests for the pebbling pipeline (no DB, no network).

Light tests for the pure-Python parts; the
network/DB paths defer to a later integration sweep.
"""
import pytest

from roundtable.links.clearurls import clean_url
from roundtable.links.embed import safe_embed_html
from roundtable.links.parser import MetaParser
from roundtable.links.ssrf import UnsafeURLError, validate_url
from roundtable.links.unwrap import _is_interstitial


def test_clean_url_strips_global_trackers():
    dirty = "https://example.com/article?id=42&utm_source=newsletter&fbclid=abc"
    cleaned = clean_url(dirty)
    assert "utm_source" not in cleaned
    assert "fbclid" not in cleaned
    assert "id=42" in cleaned  # legitimate params survive


def test_clean_url_noop_without_query():
    url = "https://example.com/page"
    assert clean_url(url) == url


def test_clean_url_provider_rule():
    # youtube `si` share-tracking param is provider-specific.
    cleaned = clean_url("https://youtu.be/dQw4w9WgXcQ?si=trackme")
    assert "si=" not in cleaned


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data",  # cloud metadata endpoint
        "http://[::1]/",
        "ftp://example.com/file",  # disallowed scheme
        "file:///etc/passwd",
    ],
)
def test_validate_url_rejects_unsafe(url):
    with pytest.raises(UnsafeURLError):
        validate_url(url)


def test_is_interstitial_flags_bot_walls_only():
    assert _is_interstitial("Reddit - Please wait for verification", None)
    assert _is_interstitial(None, "Verifying you are human. This may take a few seconds.")
    assert not _is_interstitial("A real article title", "A normal description")


def test_safe_embed_html_allowlists_and_rebuilds():
    yt = '<iframe width="560" height="315" src="https://www.youtube.com/embed/abc" allowfullscreen></iframe>'
    out = safe_embed_html(yt)
    assert out is not None
    # autoplay=1 is injected so the click-to-load gesture is the only click.
    assert 'src="https://www.youtube.com/embed/abc?autoplay=1"' in out
    assert "sandbox=" in out and "rt-embed--video" in out


def test_safe_embed_html_sends_no_referrer():
    # An element-level `referrerpolicy` OVERRIDES the site-wide
    # `Referrer-Policy: no-referrer` header, so this attribute is the last word
    # on what a provider learns. It carried `strict-origin-when-cross-origin`
    # until 2026-09-01, which handed YouTube this instance's hostname on every
    # click-to-play while the header made the leak look closed.
    out = safe_embed_html('<iframe src="https://www.youtube.com/embed/abc"></iframe>')
    assert out is not None
    assert 'referrerpolicy="no-referrer"' in out
    assert "strict-origin" not in out


def test_safe_embed_html_autoplay_preserves_existing_query():
    # The provider's own query params (e.g. feature=oembed) survive alongside autoplay.
    yt = '<iframe src="https://www.youtube.com/embed/abc?feature=oembed"></iframe>'
    out = safe_embed_html(yt)
    assert out is not None and "feature=oembed" in out and "autoplay=1" in out


def test_safe_embed_html_rejects_unknown_host_and_scripts():
    # Unknown iframe host → no embed.
    assert safe_embed_html('<iframe src="https://evil.example/player"></iframe>') is None
    # Script-based embed (Twitter/IG style) has no allowlisted iframe → no embed.
    assert safe_embed_html('<blockquote>x</blockquote><script src="https://evil/x.js"></script>') is None
    assert safe_embed_html(None) is None


def test_safe_embed_html_rejects_pinterest_assets_host():
    # Pinterest's oEmbed html is an iframe to assets.pinterest.com — not on the
    # player allowlist. It must yield no embed, so a pin renders as a clickable
    # card (image + link out), not a dead play button that 404s on click.
    pin = '<iframe src="https://assets.pinterest.com/ext/embed.html?id=123&src=oembed" height="428" width="450"></iframe>'
    assert safe_embed_html(pin) is None


def test_meta_parser_extracts_og_and_oembed():
    html = (
        "<html><head><title>Fallback</title>"
        '<meta property="og:title" content="Real Title">'
        '<meta name="description" content="A description">'
        '<link rel="alternate" type="application/json+oembed" href="https://x/oembed.json">'
        "</head><body>hi</body></html>"
    )
    parser = MetaParser()
    parser.feed(html)
    assert parser.meta["og:title"] == "Real Title"
    assert parser.meta["description"] == "A description"
    assert parser.title == "Fallback"
    assert parser.oembed_href == "https://x/oembed.json"
