import contextlib
import uuid

import pytest

from roundtable.app import create_app
from roundtable.auth import oidc
from roundtable.config import Config

ISSUER = "https://idp.example.com/application/o/roundtable/"


class _FakeProvider:
    """Stand-in for an AuthProvider row so the start flow needs no DB."""

    def __init__(self, issuer, client_id, secret, kind="oidc"):
        self.kind = kind
        self.issuer = issuer
        self.client_id = client_id
        self.client_secret = secret
        self.scopes = "openid email profile"
        self.enabled = True

    @property
    def is_usable(self):
        return bool(self.enabled and self.issuer and self.client_id)


@pytest.fixture
def app():
    return create_app()


@pytest.mark.asyncio
async def test_oidc_start_redirects_to_provider(app, monkeypatch):
    # Provider config lives in the auth_providers table; stub the loader so the
    # test needs no DB.
    async def fake_get_provider(slug):
        assert slug == "google"
        return _FakeProvider(ISSUER, "test-client", "test-secret")

    monkeypatch.setattr(oidc, "_get_provider", fake_get_provider)
    # Pre-seed the discovery cache so /start does not make a real network call.
    monkeypatch.setitem(
        oidc.DISCOVERY_CACHE,
        ISSUER,
        {"authorization_endpoint": "https://idp.example.com/application/o/authorize/"},
    )
    client = app.test_client()
    response = await client.get("/api/auth/oidc/google/start", follow_redirects=False)
    assert response.status_code == 302
    location = response.headers["Location"]
    assert location.startswith("https://idp.example.com/")
    assert "client_id=test-client" in location
    assert "response_type=code" in location
    assert "state=" in location
    assert "code_challenge=" in location


@pytest.mark.asyncio
async def test_oidc_start_503_when_provider_unknown(app, monkeypatch):
    async def fake_get_provider(slug):
        return None

    monkeypatch.setattr(oidc, "_get_provider", fake_get_provider)
    client = app.test_client()
    response = await client.get("/api/auth/oidc/nope/start")
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_native_link_start_redirects_to_provider(app, monkeypatch):
    # A native link start (link=1&native=1&nsc=…) still 302s to the provider; the
    # member isn't resolved here — that's deferred to /native/link-exchange.
    async def fake_get_provider(slug):
        return _FakeProvider(ISSUER, "test-client", "test-secret")

    monkeypatch.setattr(oidc, "_get_provider", fake_get_provider)
    monkeypatch.setitem(
        oidc.DISCOVERY_CACHE,
        ISSUER,
        {"authorization_endpoint": "https://idp.example.com/application/o/authorize/"},
    )
    client = app.test_client()
    response = await client.get(
        "/api/auth/oidc/google/start?link=1&native=1&nsc=chal", follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["Location"].startswith("https://idp.example.com/")


@pytest.mark.asyncio
async def test_native_link_start_requires_challenge(app, monkeypatch):
    # native=1 without nsc is rejected (same guard as native login).
    async def fake_get_provider(slug):
        return _FakeProvider(ISSUER, "test-client", "test-secret")

    monkeypatch.setattr(oidc, "_get_provider", fake_get_provider)
    monkeypatch.setitem(
        oidc.DISCOVERY_CACHE,
        ISSUER,
        {"authorization_endpoint": "https://idp.example.com/application/o/authorize/"},
    )
    client = app.test_client()
    response = await client.get("/api/auth/oidc/google/start?link=1&native=1")
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_native_link_exchange_requires_auth(app):
    # No session → the exchange refuses (the member identity comes from the session).
    client = app.test_client()
    response = await client.post(
        "/api/auth/oidc/native/link-exchange", json={"code": "x", "code_verifier": "y"}
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_native_link_exchange_rejects_bad_pkce(app, monkeypatch):
    # A stolen link_code can't be redeemed without the app's PKCE verifier.
    monkeypatch.setattr(Config, "SECRET_KEY", "test-secret")
    monkeypatch.setattr(oidc, "current_user_id", lambda: uuid.uuid4())
    code = oidc.make_token(
        "native_link",
        oidc._UNBOUND_USER,
        ttl_seconds=120,
        extra={"provider": "google", "sub": "sub-1", "nsc": "not-the-challenge"},
    )
    client = app.test_client()
    response = await client.post(
        "/api/auth/oidc/native/link-exchange",
        json={"code": code, "code_verifier": "some-verifier"},
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_native_link_exchange_attaches_identity(app, monkeypatch):
    # The happy path: authenticated request + matching PKCE → attach (provider, sub)
    # to the CURRENT user (from the session), not to anything the token names.
    monkeypatch.setattr(Config, "SECRET_KEY", "test-secret")
    uid = uuid.uuid4()
    monkeypatch.setattr(oidc, "current_user_id", lambda: uid)

    captured = {}

    async def fake_attach(session_db, user_id, provider_slug, sub):
        captured["user_id"] = user_id
        captured["provider"] = provider_slug
        captured["sub"] = sub

    monkeypatch.setattr(oidc, "_attach_identity", fake_attach)

    class _FakeDB:
        async def commit(self):
            return None

    @contextlib.asynccontextmanager
    async def fake_session():
        yield _FakeDB()

    monkeypatch.setattr(oidc, "async_session", fake_session)

    verifier = "test-verifier-abc"
    code = oidc.make_token(
        "native_link",
        oidc._UNBOUND_USER,
        ttl_seconds=120,
        extra={"provider": "google", "sub": "sub-1", "nsc": oidc._pkce_challenge(verifier)},
    )
    client = app.test_client()
    response = await client.post(
        "/api/auth/oidc/native/link-exchange",
        json={"code": code, "code_verifier": verifier},
    )
    assert response.status_code == 200
    body = await response.get_json()
    assert body == {"status": "linked", "provider": "google"}
    assert captured == {"user_id": uid, "provider": "google", "sub": "sub-1"}
