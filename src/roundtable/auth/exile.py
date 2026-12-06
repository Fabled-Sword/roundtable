"""What a suspended session is allowed to reach.

A suspended member can now sign in and lands on their own
profile, carrying the suspension and the way to appeal it. That means the
session is real, so something has to hold the line on what it can do — and this
module is that something.

**Default deny.** The API spans 27 blueprint prefixes; an allowlist of what an
exiled session MAY touch is the only version of this that stays correct as the
API grows. A blocklist would silently admit every route added after it was
written, and the route added after it was written is exactly the one nobody
thought about.

Two kinds of thing are allowed, and nothing else:

* the way out — logout, and filing an appeal;
* reads scoped to the caller's OWN id or own record, checked here rather than
  trusted to the handler.

Notably NOT allowed: `/api/roles/badges` and `/api/badges/display`. Both read as
harmless app-wide registries and both are, in fact, a map of every member to
their roles or displayed badges. A suspended account is the last one that should
be able to enumerate the community — including who the moderators are. The cost
is that the exile profile renders without the role title and the badge row
beside the name; the member's own achievements still render, from their own
endpoint. That is the honest trade, and it is here rather than in the client so
it cannot be undone by a client that forgets.

Writes stay refused, including to their own profile: a suspended member editing
their display name or avatar is a suspension doing less than it says. The one
write that gets through is the appeal, because it is the way out.
"""
import uuid

# Logout lives here, and so does login itself — a suspended member has to be
# able to get back to this state after closing the tab.
_OPEN_PREFIXES = ("/api/auth/",)

# The one write an exiled session may make. It is the way out.
_APPEAL = "/api/appeal"

# Their own record, and the site config the client needs to render anything at
# all (site name, theme, which login providers exist). Neither says a word about
# any other member.
_OPEN_GETS = frozenset({
    "/api/config",
    "/api/users/me",
})

# Read-only views of the caller's own content, allowed only when the id in the
# path IS the caller. The suffix set is closed on purpose: `/api/users/<id>/…`
# is a growing family of routes, and this must admit only the two the profile
# page actually renders.
_OWN_SUFFIXES = frozenset({"achievements", "photos"})


def exile_allows(path: str, method: str, user_id) -> bool:
    """Whether a suspended [user_id] may make this request.

    Everything outside `/api/` is allowed: that is the SPA shell, `/media/*`
    (their own avatar among others) and `/health`. The confinement that matters
    is over the API, because the API is where other people's words live.
    """
    if not path.startswith("/api/"):
        return True
    if path.startswith(_OPEN_PREFIXES):
        return True
    if path == _APPEAL:
        return method == "POST"
    if method != "GET":
        # Read-only from here down, their own profile included.
        return False
    return path in _OPEN_GETS or _is_own_subresource(path, user_id)


def _is_own_subresource(path: str, user_id) -> bool:
    """`/api/users/<own id>/achievements` and `.../photos`, and nothing else.

    The id is compared here rather than left to the handler. Those handlers are
    written to serve any member's public profile — correctly, for a member who
    is not suspended — so an exiled session reaching them at all is the bug this
    exists to prevent.
    """
    parts = path.strip("/").split("/")
    if len(parts) != 4 or parts[0] != "api" or parts[1] != "users":
        return False
    if parts[3] not in _OWN_SUFFIXES:
        return False
    try:
        return uuid.UUID(parts[2]) == uuid.UUID(str(user_id))
    except (ValueError, TypeError, AttributeError):
        return False
