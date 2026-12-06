# Privacy and security posture

What this software actually does on a member's behalf, what it deliberately does
not attempt, and where the gaps currently are. Written to be *checkable*: every
claim names the file that makes it true, so this document can be argued with
rather than believed.

**The thesis.** Self-hosting moves who holds your things. It does not encrypt
them, and it does not make the rest of the internet forget you. Everything below
is a specific improvement in a place where this software has a say — plus an
honest account of where its say runs out. Overstating any of it would be worse
than claiming nothing, because a member who believes they are protected behaves
differently from one who knows they are not.

The member-facing version of this is `frontend/src/components/WelcomeDisclosure.vue`,
shown once on first run and permanently at `/welcome`. **The two must agree.**
If you change behaviour described here, change that page and bump
`WELCOME_VERSION` in `src/roundtable/content/welcome.py`.

---

## What is load-bearing

These earn their complexity.

### Link previews are resolved by the server

`links/backfill.py`, `links/unwrap.py`, `links/ssrf.py`

The strongest single property here, and the least obvious. When a member posts a
link, **this server** fetches the page, extracts the card, downloads the preview
image, re-encodes it (`media/images.py::process_thumbnail`) and stores it under
`MEDIA_ROOT`. Readers load the thumbnail from us.

Without it, every member who *scrolls past* a link announces themselves to that
host — IP, User-Agent, and a Referer naming the instance — without clicking
anything. A busy channel would quietly broadcast its readership to every site
anyone had ever linked.

The fetch is guarded (`ssrf.py`): HTTP(S) only, every redirect hop re-resolved
and checked against private/loopback/link-local/reserved ranges, ≤10 hops, 5s per
hop, body capped at 2MB. A DNS-rebinding TOCTOU window remains between validation
and connection; per-hop revalidation and the short timeout keep it narrow, and
the file says so rather than pretending otherwise.

### Embeds do not load until asked

`links/embed.py`, `frontend/src/components/EmojiHtml.vue`

A YouTube or Spotify card is a local thumbnail and a button. Nothing from the
provider enters the page until a deliberate click. On click we never inline the
provider's oEmbed markup — we extract the `src`, check its host against a small
allowlist, and rebuild our own sandboxed iframe.

### Pictures are rebuilt, not stored

`media/images.py`

Every image is decoded and re-encoded to WebP. Two things follow at once:
metadata (camera model, settings, timestamps, GPS) does not survive
`_decode_normalized`, and neither does a file crafted to exploit a decoder
downstream. Nothing a member uploads is served back byte-for-byte.

**Scope limit, stated because it is easy to round up:** this applies to
*pictures*. Audio clips (`media/audio.py`) and file attachments
(`media/files.py`) are validated, size-limited, and stored **verbatim**.

### Animations are converted under supervision

`media/transcode.py`, `media/sandbox.py`

Re-encoded in a spawned child process with a wall-clock budget
(`animated_timeout_seconds`). The process boundary is the point: it can be
killed, and a decompression bomb exhausts a process whose only job was that file.
A conversion that fails is reported to the poster as a failed upload rather than
landing as a still that implies success.

### The app draws itself entirely from its own origin

`frontend/index.html`, `frontend/src/assets/fonts.css`, `frontend/src/assets/fonts/`

There is no remote asset in the document — no font host, no CDN, no preconnect
to anybody. All three families (Space Grotesk, Inter, JetBrains Mono, SIL OFL)
are vendored and served from this instance, every subset kept so no script
silently degrades to the fallback stack.

A font CDN would cost two things at once: every page load — the sign-in page
included, before authentication — would hand the CDN the member's IP, User-Agent
and this instance's hostname; and the app's appearance would depend on a host
nobody here runs, where an outage does not error but simply renders everything
in the fallback stack.

`frontend/src/assets/__tests__/noRemoteAssets.test.ts` is what keeps it true.

### No analytics, no telemetry, no third-party SDKs

Verified by absence: no analytics, gtag, Sentry, PostHog, Matomo or Plausible
anywhere in `frontend/src` or `src/roundtable`. Worth stating explicitly because
it is unusual, and because "we didn't add any" is only checkable if somebody
writes it down.

### Everything served is behind a session

`media/routes.py::serve`, `media/routes.py::download`

`/media/` — every rendition, avatar, card thumbnail, custom emoji and audio clip
— requires a signed-in member, and is cached `private` so no shared cache holds a
copy nobody checked a session against. Attached files have always been behind
auth and additionally carry a forced download disposition and a content type we
choose.

A uuid path is unguessable, but unguessable is not private: the address is
durable, it sits in a `body_html` every member of the room can read, and once it
leaves the app by any route at all an open path would work for anybody, with no
account, until the file was reaped.

**The boundary is the community, not the room**, and the limit is worth knowing
rather than discovering. A rendition cannot be scoped to the audience of the
message it appeared in, because one asset may be referenced from any number of
messages in any number of rooms — so a signed-in member holding a path can still
fetch it. What closed is the much wider door.

Enforcing this needed the Android client first: its Coil image loader composes
URLs against the live host (it caches by URL string, so a placeholder would let
one entry serve two servers), and the cookie interceptor only recognised the
Retrofit placeholder. Widened in `AuthCookieInterceptor` and shipped ahead of the
server change — an older APK loses its images against a server that requires
this.

### The browser is told what to refuse

`security/headers.py`, installed in `app.py`

Three headers on every response. They are set in the app rather than in a
reverse-proxy config because the app serves its own SPA — so every deployment
gets them out of the image, and there is nothing for an operator to paste into
nginx and nothing to forget.

- `Referrer-Policy: no-referrer` — the other half of stripping `utm_*`. Removing
  the tracker from a URL and then letting the browser announce which instance
  the click came from hands the destination the same fact by another route. The
  browser default (`strict-origin-when-cross-origin`) still sends the origin;
  this sends nothing. Safe because nothing in this codebase reads `Referer`, and
  the sign-in redirect out to an external provider carries its state in the
  query string.
- `X-Content-Type-Options: nosniff` — the second half of the attachment rule
  below. The file route picks the content type; this stops the browser
  second-guessing it and running somebody's upload on our origin.
- `Content-Security-Policy: frame-ancestors 'none'` — nobody may frame this app.
  No exemption for `/oidc/`: the flow that would want one is a relying party
  renewing a session in a hidden iframe against our authorize endpoint, and
  there is no authorize endpoint — this app stopped being an identity provider
  in migration `0099`. It still consumes one, which is a redirect.

One subtlety that is easy to undo by accident: an element-level `referrerpolicy`
attribute **overrides** the header. `links/embed.py` sets `no-referrer` on the
click-to-load player for exactly that reason: `strict-origin` there would hand
the video host this instance's hostname on every play while the header made the
leak look closed.

### The rate limiter counts without remembering

`auth/ratelimit.py`, `retention.py`, migration `0098`

`rate_limit_events.bucket` holds an HMAC of the address or email, not the value
— keyed with the instance secret, with the scope inside the digest so one
person's logins cannot be lined up against their signups. `retention.py` sweeps
the table nightly, and `check()` refuses a window longer than that sweep, since
a limiter whose evidence is deleted underneath it stops limiting with no error.

Stored as plain strings like `login:ip:203.0.113.7` and never deleted, a counter
table would quietly become the record of every address that ever reached the
deployment.

### Table stakes, correctly done

Session cookies `HttpOnly` + `SameSite=Lax` + `Secure` (`app.py`); bcrypt
password hashing; `rel="noopener noreferrer nofollow"` on every rendered link, so
following one does not hand the destination our hostname; attachments served only
as downloads with a content type we choose, never sniffed, with anything runnable
refused; web push payloads encrypted to the subscription's own keys (VAPID +
pywebpush), so the relaying push service carries ciphertext it cannot read.

---

## What does less than it looks like

### Tracking-parameter stripping

`links/clearurls.py`, applied in `posts/render.py::_safe_href`

Removes ~50 global parameters (`utm_*`, `fbclid`, `gclid`, …) plus per-provider
sets, from both link cards and bare links in message text.

**Honest accounting.** The complexity is negligible — one pure function, no
network, no state — so this is not a case of paying much for little. But the
*benefit* is smaller than the phrase "tracking removed" suggests, and the
distinction matters:

- it removes **attribution**, not tracking. Following the cleaned link still
  hands the destination your IP, your User-Agent, and whatever session cookie you
  already have with them;
- it only removes parameters **we have catalogued**. The list is a vendored
  subset of the ClearURLs ruleset. The source comment says "refresh quarterly";
  **nothing enforces or records that**, so treat the list's freshness as unknown
  unless somebody has just checked it;
- the card's "✓ Tracking parameters removed" pill states a true but narrow fact.

Verdict: keep — it is nearly free and does remove real identifiers — but never
let the UI imply it makes a link private.

---

## Gaps worth closing

Ordered by how much they undercut the properties above.

### 1. The content policy constrains framing and nothing else

`security/headers.py` sends `frame-ancestors 'none'` and stops there. The
directives that would matter most — `script-src`, `img-src`, `connect-src`,
`frame-src` — are not set, so the no-third-party property above is still held up
by nobody ever adding one rather than enforced by the browser.

This is deliberate sequencing, not an oversight. A policy guessed at instead of
measured is a policy that breaks a page nobody tested, and four things in this
codebase collide with an obvious one: the inline theme script in `index.html`,
the `blob:` URLs behind avatar and emoji upload previews, the chat WebSocket,
and the eleven embed hosts in `links/embed.py` — which the policy must be
*generated from*, or adding a provider there breaks silently in the browser and
passes every test.

The next step is the full policy in `Content-Security-Policy-Report-Only`, with
violations routed into `log_records` and read from the admin Logs tab, so what
gets enforced is what was observed. `frame-ancestors` must stay in the enforcing
header when that lands: browsers ignore it in a report-only policy, and folding
the two headers into one would read as a tidy-up and switch framing protection
off.

### 2. No `Strict-Transport-Security`

Nothing tells a browser to refuse plain HTTP for this host, so a member who
types the bare hostname on a hostile network can be kept on HTTP.

Not set unconditionally, because it is the one header here that can lock people
out: set with `includeSubDomains` on a domain where something else answers over
HTTP, that thing is broken for `max-age` seconds in every browser that saw the
header once, and there is no way to reach back and undo it. It belongs in the
admin Settings UI — off by default, with the max-age and the consequence stated
next to the switch — alongside the existing secure-cookies and trusted-proxy-hops
controls it has to agree with.

---

## How to keep this document honest

- It describes **code**, so it changes when the code does. A change to any
  behaviour above should touch this file in the same commit.
- `WelcomeDisclosure.vue` is the member-facing half. When the two disagree, the
  member-facing one is the one that has misled somebody — fix it first.
- Bump `WELCOME_VERSION` when a change is one a member who already read the page
  would want to know about. Not for wording: resurfacing it for a typo teaches
  people to dismiss it unread, which costs the one time it matters.
