"""The identity provider is gone, and the relying party is not.

Roundtable used to be an OIDC identity provider — other apps could log in *with*
it. That was Phase-0 architecture for a family of apps sharing one login, the
plan went away, and the endpoints stayed. They were not just unused but
unreachable: `/oidc/authorize` needs a row in `oidc_clients`, and nothing in the
product could create one. Removed in migration 0099.

Two halves, and the second is the reason this file exists rather than a line in
a commit message. The names are one letter apart:

* `auth/provider.py` — Roundtable IS an identity provider. Deleted.
* `auth/oidc.py` + `auth_providers` — Roundtable USES identity providers, the
  "Sign in with Google" buttons. Kept.

A test that only checked the first half would pass just as happily if the wrong
one had been deleted, and the symptom of that mistake is every member who signs
in with Google being locked out.
"""
import pytest

pytestmark = pytest.mark.integration

# Every route the provider blueprint used to own.
GONE = [
    "/.well-known/openid-configuration",
    "/oidc/jwks",
    "/oidc/authorize",
    "/oidc/userinfo",
]


@pytest.mark.parametrize("path", GONE)
async def test_the_provider_endpoints_are_gone(client, path):
    res = await client.get(path)

    # 404 specifically, not "not 200". The SPA fallback would happily serve
    # index.html here with a 200 — which is why `.well-known` is in
    # frontend.py's reserved list. A caller asking for JSON should be told the
    # route does not exist, not handed a web page.
    assert res.status_code == 404, f"{path} answered {res.status_code}"


async def test_the_token_endpoint_is_gone(client):
    """Listed apart from the GETs above because the answer is 405, not 404.

    Not a quirk of this route — a fact about the whole app, and worth pinning
    somewhere. The SPA catch-all (`frontend.py`) is registered for GET only, so
    a POST to any path with no route matches the URL rule but not the method,
    and Quart answers 405 before the handler that would have 404'd is reached.

    405 still says what this test needs said: nothing accepts a token request
    here any more. It is asserted exactly rather than loosened to `!= 200`,
    because a loose assertion here would also pass if the endpoint came back
    and started rejecting bad grants with a 400.
    """
    res = await client.post("/oidc/token")

    assert res.status_code == 405


async def test_signing_in_with_an_external_provider_still_works(client):
    """The half that matters more.

    `/api/auth/oidc/links` belongs to the RELYING party — the feature that was
    kept. It requires a session, so 401 is the healthy answer here. What would
    mean the wrong module was deleted is a 404: the blueprint gone entirely.
    """
    res = await client.get("/api/auth/oidc/links")

    assert res.status_code != 404, "the relying-party blueprint is not registered"
    assert res.status_code == 401
