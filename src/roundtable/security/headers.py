"""What the browser is told to refuse, on every response this app makes.

None of these are checks this app performs. Each one asks the BROWSER to refuse
something on our behalf, which is the whole reason they are worth having: the
refusal happens on the member's machine, at the moment it matters, in code we
do not ship and an attacker does not control.

They are set here, in the app, rather than in a reverse-proxy config, because
this app serves its own SPA (`frontend.py`). Every deployment gets them out of
the image, with nothing to paste into an nginx block and nothing for an operator
to forget.

Two of them can lock a deployment out when set wrong, and those two are admin
switches, both off until an operator turns them on:

* **The content policy.** Always sent, report-only by default, so a browser
  reports what it WOULD have blocked to `/api/csp-report` and that lands in the
  admin Logs. Enforcing it is the `csp_enforce` switch, meant to be flipped
  once the logs have run quiet. The policy itself was derived by reading what
  the SPA loads (the source audit is in `_policy`), not guessed.
* **HSTS.** The one header a browser remembers after the operator changes their
  mind. Sent only when `hsts_enabled` is on AND the trusted proxy says the
  request came in over HTTPS; a plain-HTTP deployment never sees it.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re

from quart import request

from roundtable.clientip import forwarded_https
from roundtable.links.embed import _AUDIO_HOSTS, _VIDEO_HOSTS
from roundtable.logs import settings_cache

# `frame-ancestors` must stay in an ENFORCING header. Browsers ignore it in
# `Content-Security-Policy-Report-Only`, so while the rest of the policy is only
# reported, this one directive is sent on its own in the enforcing header.
# Folding everything into one report-only header would look like a tidy-up and
# would quietly switch framing protection off.
#
# `'none'` outright, with no exemption for `/oidc/`: this app stopped being an
# identity provider in migration 0099, so nothing frames an authorize endpoint.
# No `X-Frame-Options` beside it; `frame-ancestors` supersedes it everywhere.
_FRAME_ANCESTORS = "frame-ancestors 'none'"

REPORT_PATH = "/api/csp-report"

# A year, the value preload lists and every guide converge on. No
# `includeSubDomains`: the operator's other services share the parent domain,
# and this app has no business deciding that all of them are HTTPS-only.
_HSTS = "max-age=31536000"

_STATIC = {
    # Never let a browser second-guess a type we declared. The file route does
    # the hard half (`Content-Disposition: attachment`, a MIME type we choose,
    # media/routes.py); this closes a browser sniffing an upload as HTML.
    "X-Content-Type-Options": "nosniff",
    # The other half of stripping `utm_*` out of a link: `no-referrer` sends
    # nothing at all. Nothing in this codebase reads `Referer`.
    "Referrer-Policy": "no-referrer",
}

_INDEX = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "index.html")
_INLINE_SCRIPT_RE = re.compile(r"<script>(.*?)</script>", re.DOTALL)
_script_hashes: list[str] | None = None


def inline_script_hashes(index_path: str = _INDEX) -> list[str]:
    """`'sha256-…'` sources for the classic inline scripts in the built SPA shell.

    There is one: the theme script in index.html that sets `data-theme` before
    first paint. It is hashed from the file actually being served, so editing
    that script cannot leave a stale hash behind. A missing shell (tests, dev)
    hashes nothing.
    """
    try:
        with open(index_path, encoding="utf-8") as fh:
            html = fh.read()
    except OSError:
        return []
    return [
        "'sha256-" + base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii") + "'"
        for body in _INLINE_SCRIPT_RE.findall(html)
    ]


def _hashes() -> list[str]:
    global _script_hashes
    if _script_hashes is None:
        _script_hashes = inline_script_hashes()
    return _script_hashes


def _frame_sources() -> str:
    # The click-to-load players links/embed.py will build an iframe for, and no
    # others. Suffix-matched there, so both the host and its subdomains here.
    hosts = (*_VIDEO_HOSTS, *_AUDIO_HOSTS)
    return " ".join(f"https://{h} https://*.{h}" for h in hosts)


# What a Host header may contain to be named in the policy. The value is the
# client's own, so anything else (a `;` above all, which would start a new
# directive) is dropped rather than echoed into a security header.
_HOST_RE = re.compile(r"^[A-Za-z0-9.\-]+(:\d{1,5})?$|^\[[0-9A-Fa-f:.]+\](:\d{1,5})?$")


def build_policy(host: str, script_hashes: list[str]) -> str:
    """The full content policy, as measured against what the SPA loads.

    What each source is for, from reading the code rather than guessing:

    * script: the bundle is same-origin; the one inline script is hashed.
    * style: `'unsafe-inline'` because rendered bodies carry `style=` attributes
      (posts/render.py: image aspect boxes, role colours on mentions) and the
      editor sets style attributes too. Style injection is the low-value half
      of a CSP; the script half is what this policy is for.
    * img: `/media/` and avatars are same-origin; `blob:` is the local preview
      of a file before upload (GroupsView, AdminView); `data:` for library icons.
    * media: same-origin `/media/`, plus `blob:` previews.
    * connect: same-origin fetches, and the chat websocket on this host. `'self'`
      covers `ws:`/`wss:` in current browsers, but not in every one still in use,
      so the socket's origin is named.
    * frame: the allowlisted embed players only.
    * worker: the service worker for web push, `/sw.js`.
    * font: the three faces are served by this instance (src/assets/fonts.css).
    """
    sources = {
        "default-src": "'self'",
        "script-src": " ".join(["'self'", *script_hashes]),
        "style-src": "'self' 'unsafe-inline'",
        "img-src": "'self' blob: data:",
        "media-src": "'self' blob:",
        "connect-src": f"'self' wss://{host} ws://{host}" if _HOST_RE.match(host or "") else "'self'",
        "frame-src": _frame_sources(),
        "worker-src": "'self'",
        "font-src": "'self'",
        "object-src": "'none'",
        "base-uri": "'self'",
        "form-action": "'self'",
        "report-uri": REPORT_PATH,
    }
    return "; ".join(f"{k} {v}" for k, v in sources.items())


def headers_for(*, host: str, enforce: bool, https: bool, hsts: bool, script_hashes: list[str]) -> dict[str, str]:
    """Every header this module sets, for one response. Pure, so it is testable."""
    policy = build_policy(host, script_hashes)
    out = dict(_STATIC)
    if enforce:
        out["Content-Security-Policy"] = f"{policy}; {_FRAME_ANCESTORS}"
    else:
        out["Content-Security-Policy"] = _FRAME_ANCESTORS
        out["Content-Security-Policy-Report-Only"] = policy
    if hsts and https:
        out["Strict-Transport-Security"] = _HSTS
    return out


def install(app) -> None:
    """Wire the response hook. Called once from `create_app`."""

    @app.after_request
    async def _apply(response):
        values = headers_for(
            host=request.host,
            enforce=settings_cache.csp_enforce(),
            https=forwarded_https(
                request.headers.get("X-Forwarded-Proto"), request.scheme, settings_cache.proxy_hops()
            ),
            hsts=settings_cache.hsts_enabled(),
            script_hashes=_hashes(),
        )
        for name, value in values.items():
            # Not assignment: a route that has deliberately chosen something
            # stricter for itself keeps it.
            if name not in response.headers:
                response.headers[name] = value
        return response
