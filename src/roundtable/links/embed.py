"""Click-to-load rich embeds from cached oEmbed markup.

The pebbling cache stores the provider's raw oEmbed `html` (usually an
`<iframe>`). We never inline that untrusted markup into a post; instead, when a
member clicks an embeddable card, the client asks for it here and we hand back a
*rebuilt* iframe: we extract only the `src`, verify its host against a small
allowlist of known media providers, and wrap it in our own sandboxed element.
Anything we don't recognise (script-based embeds, unknown hosts) yields None.
"""
import html as _html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Hosts we'll frame, split by natural aspect so the player sizes sensibly.
# Suffix-matched (host == h or host endswith "." + h).
_VIDEO_HOSTS = (
    "youtube.com",
    "youtube-nocookie.com",
    "youtu.be",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "streamable.com",
)
_AUDIO_HOSTS = (
    "spotify.com",
    "soundcloud.com",
    "bandcamp.com",
    "mixcloud.com",
)

_IFRAME_SRC_RE = re.compile(r"<iframe\b[^>]*?\ssrc=(\"|')(?P<src>.*?)\1", re.IGNORECASE | re.DOTALL)

# Per-host autoplay query params. The player is only ever loaded after a
# deliberate click-to-load gesture, so starting it immediately (rather than
# showing the provider's own play button — a second click) matches intent and
# keeps the no-iframe-until-click privacy model intact. Hosts absent here (e.g.
# Twitch, which also needs a parent= param; Spotify/Bandcamp) just load paused.
_AUTOPLAY_PARAMS = {
    "youtube.com": {"autoplay": "1"},
    "youtube-nocookie.com": {"autoplay": "1"},
    "youtu.be": {"autoplay": "1"},
    "vimeo.com": {"autoplay": "1"},
    "dailymotion.com": {"autoplay": "1"},
    "streamable.com": {"autoplay": "1"},
    "soundcloud.com": {"auto_play": "true"},
    "mixcloud.com": {"autoplay": "1"},
}


def _host_kind(host: str) -> str | None:
    host = host.lower()
    for h in _VIDEO_HOSTS:
        if host == h or host.endswith("." + h):
            return "video"
    for h in _AUDIO_HOSTS:
        if host == h or host.endswith("." + h):
            return "audio"
    return None


def _autoplay_params(host: str) -> dict[str, str] | None:
    host = host.lower()
    for h, params in _AUTOPLAY_PARAMS.items():
        if host == h or host.endswith("." + h):
            return params
    return None


def safe_embed_html(embed_html: str | None) -> str | None:
    """Rebuild a sandboxed player from provider oEmbed markup, or None.

    Pulls the first <iframe src>, requires https + an allowlisted host, and
    emits our own iframe (provider attributes/scripts are discarded).
    """
    if not embed_html:
        return None
    match = _IFRAME_SRC_RE.search(embed_html)
    if not match:
        return None
    src = match.group("src").strip()
    if src.startswith("//"):  # protocol-relative → assume https
        src = "https:" + src
    parts = urlsplit(src)
    if parts.scheme != "https" or not parts.hostname:
        return None
    kind = _host_kind(parts.hostname)
    if kind is None:
        return None
    # Append the provider's autoplay param so the click-to-load gesture is the
    # only click needed (the iframe's allow="autoplay" + the user activation from
    # that click let it start). Existing query params are preserved.
    extra = _autoplay_params(parts.hostname)
    if extra:
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.update(extra)
        src = urlunsplit(parts._replace(query=urlencode(query)))
    safe_src = _html.escape(src, quote=True)
    iframe = (
        f'<iframe src="{safe_src}" loading="lazy" '
        # Overrides the site-wide `Referrer-Policy: no-referrer`, and that is
        # the only reason this attribute is spelled out: an element-level
        # `referrerpolicy` WINS over the header, so leaving the old
        # strict-origin value here would have handed YouTube this instance's
        # hostname on every click-to-play while the header made it look solved.
        'referrerpolicy="no-referrer" '
        'allow="autoplay; encrypted-media; picture-in-picture; clipboard-write; fullscreen" '
        'allowfullscreen '
        'sandbox="allow-scripts allow-same-origin allow-presentation allow-popups"></iframe>'
    )
    return f'<div class="rt-embed rt-embed--{kind}">{iframe}</div>'
