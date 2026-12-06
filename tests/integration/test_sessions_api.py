"""Signed-in devices: listed, ended one at a time or all but this one, and all
ended by a password reset.

Sessions were signed cookies until this, so none of it was possible: a cookie
stayed valid wherever it had been copied, until it expired on its own. What is
pinned here is that ending a session actually signs that device out on its very
next request, not just that the row is gone.
"""
import pytest

from roundtable.auth.tokens import make_token

pytestmark = pytest.mark.integration

ME = "/api/users/me"


async def _sessions(client) -> list[dict]:
    res = await client.get("/api/auth/sessions")
    assert res.status_code == 200
    return (await res.get_json())["sessions"]


async def test_each_sign_in_is_its_own_device(client, other_client, new_user, sign_in):
    ana = await new_user("Ana")
    await sign_in(client, ana)
    await sign_in(other_client, ana)

    sessions = await _sessions(client)

    assert len(sessions) == 2
    assert [s["current"] for s in sessions].count(True) == 1


async def test_signing_in_again_on_one_device_replaces_its_session(client, new_user, sign_in):
    """Not a phantom second device every time somebody re-enters a password."""
    ana = await new_user("Ana")
    await sign_in(client, ana)
    await sign_in(client, ana)

    assert len(await _sessions(client)) == 1


async def test_ending_another_device_signs_it_out(client, other_client, new_user, sign_in):
    ana = await new_user("Ana")
    await sign_in(client, ana)
    await sign_in(other_client, ana)
    other = next(s for s in await _sessions(client) if not s["current"])

    res = await client.delete(f"/api/auth/sessions/{other['id']}")

    assert res.status_code == 200
    assert (await res.get_json())["signed_out"] is False
    assert (await other_client.get(ME)).status_code == 401
    assert (await client.get(ME)).status_code == 200


async def test_ending_this_device_is_signing_out(client, new_user, sign_in):
    ana = await new_user("Ana")
    await sign_in(client, ana)
    mine = (await _sessions(client))[0]

    res = await client.delete(f"/api/auth/sessions/{mine['id']}")

    assert (await res.get_json())["signed_out"] is True
    assert (await client.get(ME)).status_code == 401


async def test_somebody_elses_session_is_not_yours_to_end(client, other_client, new_user, sign_in):
    """Answers exactly like an id that never existed, and leaves it alone."""
    ana = await new_user("Ana")
    boris = await new_user("Boris")
    await sign_in(client, ana)
    await sign_in(other_client, boris)
    boris_session = (await _sessions(other_client))[0]

    res = await client.delete(f"/api/auth/sessions/{boris_session['id']}")

    assert res.status_code == 404
    assert (await other_client.get(ME)).status_code == 200


async def test_end_others_keeps_only_this_one(client, other_client, new_user, sign_in):
    ana = await new_user("Ana")
    await sign_in(client, ana)
    await sign_in(other_client, ana)

    res = await client.post("/api/auth/sessions/end-others")

    assert (await res.get_json())["ended"] == 1
    assert (await other_client.get(ME)).status_code == 401
    assert len(await _sessions(client)) == 1


async def test_a_password_reset_ends_every_session(client, other_client, new_user, sign_in):
    """A reset is how somebody takes an account back; whoever they are taking it
    back from must not stay signed in."""
    ana = await new_user("Ana")
    await sign_in(client, ana)
    token = make_token("password_reset", ana.id, ttl_seconds=3600)

    res = await other_client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "a brand new passphrase"},
    )

    assert res.status_code == 200
    assert (await client.get(ME)).status_code == 401


async def test_signing_out_ends_the_session_not_just_the_cookie(client, new_user, password, app):
    """A copy of the cookie taken before sign-out must not still work after it."""
    ana = await new_user("Ana")
    res = await client.post("/api/auth/login", json={"email": ana.email, "password": password})
    copied = res.headers["Set-Cookie"].split(";", 1)[0]
    thief = app.test_client(use_cookies=False)
    assert (await thief.get(ME, headers={"Cookie": copied})).status_code == 200

    await client.post("/api/auth/logout")

    assert (await thief.get(ME, headers={"Cookie": copied})).status_code == 401


async def test_a_stranger_has_no_devices(client):
    assert (await client.get("/api/auth/sessions")).status_code == 401
