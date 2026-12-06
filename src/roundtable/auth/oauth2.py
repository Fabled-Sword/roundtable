"""Plain-OAuth2 sign-in providers: what OIDC discovery would have told us.

The provider registry (`auth_providers`, auth/oidc.py) was built OIDC-only: the
issuer's discovery document resolves every endpoint and a signed id_token
carries who signed in, so any compliant provider is just a row. Patreon is
OAuth2 without OIDC: no discovery document and no id_token. Discord and GitHub
are the same. Each one needs three facts a row cannot hold:

* its fixed authorize and token endpoints,
* the endpoint that says who the token belongs to, and
* how to read a subject, an email and whether that email is verified out of
  that endpoint's provider-specific JSON.

An adapter is those facts, in code, keyed by the provider row's `kind`. The
rest of the flow stays shared with OIDC: state, the native-app handoff, linking
to an existing account, link-or-create and the registration gate in
`_link_or_create`. Adding Discord later is one more adapter here, not another
flow.

The `email_verified` mapping matters. `_link_or_create` auto-links an
existing account by email ONLY when the provider vouches the email is verified,
so an adapter must report the provider's own verification flag and never assume
it.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class OAuth2Adapter:
    kind: str
    label: str
    # Stored in the row's `issuer` column. It names the provider; nothing is
    # discovered from it.
    issuer: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    scopes: str
    # Whether the provider accepts PKCE. Sending it to one that does not is
    # harmless at authorize but can fail the token exchange, so it is per
    # provider rather than assumed.
    pkce: bool
    claims: Callable[[dict], dict]


def _patreon_claims(body: dict) -> dict:
    """Patreon's /identity answers in JSON:API: `data.id` and `data.attributes`."""
    data = body.get("data") if isinstance(body, dict) else None
    data = data if isinstance(data, dict) else {}
    attrs = data.get("attributes") if isinstance(data.get("attributes"), dict) else {}
    return {
        # The Patreon user id: stable for the account, and what a later tier
        # bridge would key on.
        "sub": str(data.get("id") or ""),
        "email": attrs.get("email") or "",
        "email_verified": attrs.get("is_email_verified") is True,
        "name": attrs.get("full_name") or "",
    }


PATREON = OAuth2Adapter(
    kind="patreon",
    label="Patreon",
    issuer="https://www.patreon.com",
    authorize_url="https://www.patreon.com/oauth2/authorize",
    token_url="https://www.patreon.com/api/oauth2/token",
    # Fields are opt-in on Patreon's v2 API: without `fields[user]` the answer
    # carries an id and nothing else.
    userinfo_url="https://www.patreon.com/api/oauth2/v2/identity?fields%5Buser%5D=email,full_name,is_email_verified",
    # `identity[email]` is what makes the email field come back at all.
    scopes="identity identity[email]",
    pkce=False,
    claims=_patreon_claims,
)

ADAPTERS: dict[str, OAuth2Adapter] = {a.kind: a for a in (PATREON,)}

# Every value a provider row's `kind` may hold.
KINDS = ("oidc", *ADAPTERS)
