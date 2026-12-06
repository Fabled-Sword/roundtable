"""The public bootstrap config, and the marker the app checks before it trusts an address.

/api/config is the one endpoint a client can call before it has anything —
no session, no account, not even certainty that this host is us. The Android
app asks for it while the member is still typing the server address, so a wrong
domain fails at the address box instead of after a password has been sent.

That makes `service` a contract with a shipped client rather than a decoration:
drop it and every app that has learned to expect it starts refusing a server
that is perfectly fine.
"""
import pytest

pytestmark = pytest.mark.integration


async def test_config_names_the_service_without_a_session(client):
    """No sign-in: this is what an unauthenticated client reads first."""
    res = await client.get("/api/config")
    assert res.status_code == 200
    body = await res.get_json()
    assert body["service"] == "roundtable"


async def test_config_still_carries_no_secrets(client):
    """The marker rides along with feature toggles, and the payload is public —
    anything secret here would be readable by anyone who can reach the host."""
    body = await (await client.get("/api/config")).get_json()
    assert set(body) >= {"service", "registration_mode", "providers", "bootstrap"}
    leaked = [k for k in body if "secret" in k or "password" in k or k.endswith("_key")]
    assert leaked == []
