"""Patreon sign-in through the plain-OAuth2 adapter.

Patreon has no discovery document and no id_token, so the start and callback
take the adapter's fixed endpoints and read who signed in from /identity. These
drive both ends against a fake Patreon, with no database.
"""
import contextlib
import uuid
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from roundtable.app import create_app
from roundtable.auth import oidc
from roundtable.auth.oauth2 import PATREON, _patreon_claims
from roundtable.config import Config


class _Patreon:
    kind = "patreon"
    issuer = PATREON.issuer
    client_id = "patreon-client"
    client_secret = "patreon-secret"
    scopes = PATREON.scopes
    enabled = True
    is_usable = True


@pytest.fixture
def app(monkeypatch):
    async def fake_get_provider(slug):
        return _Patreon() if slug == "patreon" else None

    monkeypatch.setattr(oidc, "_get_provider", fake_get_provider)
    return create_app()


class TestWhatPatreonSaysAboutSomebody:
    def test_the_patron_id_email_and_verification(self):
        claims = _patreon_claims(
            {"data": {"id": "12345", "attributes": {
                "email": "ana@example.test", "is_email_verified": True, "full_name": "Ana",
            }}}
        )

        assert claims == {"sub": "12345", "email": "ana@example.test", "email_verified": True, "name": "Ana"}

    def test_unverified_is_never_assumed(self):
        """Auto-linking an existing account by email rides on this flag."""
        claims = _patreon_claims({"data": {"id": "1", "attributes": {"email": "a@example.test"}}})

        assert claims["email_verified"] is False

    def test_a_shapeless_answer_has_no_subject(self):
        assert _patreon_claims({})["sub"] == ""
        assert _patreon_claims({"data": "nope"})["sub"] == ""


@pytest.mark.asyncio
async def test_start_goes_to_patreon_without_oidc_parameters(app):
    res = await app.test_client().get("/api/auth/oidc/patreon/start")

    assert res.status_code == 302
    location = urlsplit(res.headers["Location"])
    query = parse_qs(location.query)
    assert f"{location.scheme}://{location.netloc}{location.path}" == PATREON.authorize_url
    assert query["scope"] == ["identity identity[email]"]
    assert query["client_id"] == ["patreon-client"]
    # No id_token is coming back, so a nonce would never be checked, and Patreon
    # is not known to accept PKCE.
    assert "nonce" not in query and "code_challenge" not in query


@pytest.mark.asyncio
async def test_the_callback_signs_in_whoever_patreon_says_it_is(app, monkeypatch):
    monkeypatch.setattr(Config, "SECRET_KEY", "test-secret")
    seen = {}

    def patreon(request: httpx.Request) -> httpx.Response:
        if str(request.url) == PATREON.token_url:
            seen["token_body"] = request.content.decode()
            return httpx.Response(200, json={"access_token": "patreon-token"})
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"data": {"id": "777", "attributes": {
            "email": "ana@example.test", "is_email_verified": True, "full_name": "Ana",
        }}})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        oidc.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(patreon), **kw)
    )

    uid = uuid.uuid4()

    async def fake_link_or_create(session_db, claims, slug, invite_token=None):
        seen["claims"] = claims
        seen["slug"] = slug
        return type("U", (), {"id": uid})()

    class _FakeDB:
        async def commit(self):
            return None

    @contextlib.asynccontextmanager
    async def fake_session():
        yield _FakeDB()

    async def fake_login(user_id):
        seen["signed_in"] = user_id

    monkeypatch.setattr(oidc, "_link_or_create", fake_link_or_create)
    monkeypatch.setattr(oidc, "async_session", fake_session)
    monkeypatch.setattr(oidc, "login_user", fake_login)
    # A patron who signs in gets their tier's spaces now, not within the hour.
    monkeypatch.setattr(oidc.patreon_sync, "kick", lambda: seen.setdefault("synced", True))

    client = app.test_client()
    start = await client.get("/api/auth/oidc/patreon/start")
    state = parse_qs(urlsplit(start.headers["Location"]).query)["state"][0]

    res = await client.get(f"/api/auth/oidc/patreon/callback?code=abc&state={state}")

    assert res.status_code == 302 and res.headers["Location"] == "/"
    assert seen["auth"] == "Bearer patreon-token"
    assert "code_verifier" not in seen["token_body"]
    assert seen["claims"]["sub"] == "777" and seen["slug"] == "patreon"
    assert seen["signed_in"] == uid
    assert seen.get("synced") is True
