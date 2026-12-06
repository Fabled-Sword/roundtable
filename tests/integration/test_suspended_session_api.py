"""A suspended member signs in, and reaches nothing but their own profile.

The old shape refused the login outright. That kept them out, but it also kept
them from reading why — and, because `/api/appeal` wanted a password, it kept
SSO-only members from appealing at all. Instead
they get in and get confined: their own profile, the suspension, and the appeal.

Which makes the allowlist in `auth.exile` the entire security boundary for a
suspended session, so these tests lean on the two halves that matter — what it
lets through, and what it must not. The negative cases are the point: a gate
that admits too much fails silently and looks exactly like one that works.
"""
import pytest


pytestmark = pytest.mark.integration


async def _suspend(mod, user_id, **body):
    res = await mod.post(
        f"/api/admin/users/{user_id}/suspend", json={"reason": "Rude", **body}
    )
    assert res.status_code == 200, await res.get_json()
    return res


async def test_a_suspended_member_can_still_sign_in(mod_client, app, new_user, sign_in, password):
    """The refusal is what used to hide the reason and the appeal behind it."""
    boris = await new_user("Boris")
    mod = await mod_client()
    await _suspend(mod, boris.id)

    fresh = app.test_client()
    res = await fresh.post(
        "/api/auth/login", json={"email": boris.email, "password": password}
    )

    assert res.status_code == 200, await res.get_json()


async def test_me_carries_the_suspension_so_the_client_can_draw_the_exile(mod_client, 
    app, new_user, sign_in
):
    """The login refusal used to carry these words. Nothing else does now."""
    boris = await new_user("Boris")
    exiled = app.test_client()
    await sign_in(exiled, boris)
    mod = await mod_client()
    await _suspend(mod, boris.id)

    body = await (await exiled.get("/api/users/me")).get_json()

    assert body["suspension"]["reason"] == "Rude"
    # Indefinite: a start and no end. Null here means indefinite, not unknown.
    assert body["suspension"]["until"] is None
    assert body["suspension"]["cited"] is None


async def test_an_unsuspended_member_is_told_nothing_about_suspension(client, pair):
    """The field is on every /me, so its null case is the one almost everybody
    sees and the one a client must render as 'the app', not 'the exile'."""
    body = await (await client.get("/api/users/me")).get_json()

    assert body["suspension"] is None


async def test_the_community_is_closed_to_an_exiled_session(mod_client, 
    app, new_user, sign_in, pair, say, other_client
):
    """The whole point. A session that can still read the feed is not a
    suspension, it is a label."""
    _ana, boris, room = pair
    await say(other_client, room, "Before the fall")
    mod = await mod_client()
    await _suspend(mod, boris.id)

    refused = await other_client.get(f"/api/chat/rooms/{room.id}/messages")

    assert refused.status_code == 403
    assert (await refused.get_json())["error"] == "account_suspended"


async def test_their_own_profile_still_answers(mod_client, app, new_user, sign_in, pair, other_client):
    """"Nothing but their own profile" has to include the profile."""
    _ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    assert (await other_client.get("/api/users/me")).status_code == 200
    assert (await other_client.get(f"/api/users/{boris.id}/achievements")).status_code == 200
    assert (await other_client.get(f"/api/users/{boris.id}/photos")).status_code == 200


async def test_somebody_elses_profile_does_not(mod_client, app, new_user, sign_in, pair, other_client):
    """The same handlers serve any member's profile, correctly, for anybody who
    is not suspended. Confinement is this gate's job, not theirs — so the id in
    the path is checked against the caller rather than trusted."""
    ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    assert (await other_client.get(f"/api/users/{ana.id}/achievements")).status_code == 403
    assert (await other_client.get(f"/api/users/{ana.id}/photos")).status_code == 403


async def test_the_profile_is_read_only(mod_client, app, new_user, sign_in, pair, other_client):
    """A suspended member renaming themselves is a suspension doing less than
    it says. Writes stay refused, their own profile included."""
    _ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    res = await other_client.patch("/api/users/me", json={"display_name": "Not Boris"})

    assert res.status_code == 403


async def test_the_appeal_is_the_one_write_that_gets_through(mod_client, 
    app, new_user, sign_in, pair, other_client
):
    _ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    res = await other_client.post("/api/appeal", json={"message": "I disagree"})

    assert res.status_code == 201, await res.get_json()


async def test_a_member_in_good_standing_cannot_file_an_appeal(pair, client):
    """The exile gate lets this route through unread, so it has to hold its own
    line — otherwise it becomes a way for anybody to reach the moderators.

    Signed in via `pair`: an anonymous caller is refused by `require_auth` one
    layer earlier, which would pass this test without ever reaching the check
    it is here to pin down."""
    res = await client.post("/api/appeal", json={"message": "Let me in"})

    assert res.status_code == 400
    assert (await res.get_json())["error"] == "not_suspended"


async def test_signing_out_still_works(mod_client, app, new_user, sign_in, pair, other_client):
    """Being confined must not mean being stuck. Auth routes stay open."""
    _ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    assert (await other_client.post("/api/auth/logout")).status_code in (200, 204)


async def test_the_site_config_stays_readable(mod_client, app, new_user, sign_in, pair, other_client):
    """Without it the client cannot render the site's own name. It says nothing
    about any member."""
    _ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    assert (await other_client.get("/api/config")).status_code == 200


async def test_the_community_rosters_are_not_a_registry_loophole(mod_client, 
    app, new_user, sign_in, pair, other_client
):
    """`/api/roles/badges` and `/api/badges/display` read like app-wide
    definition lists and are actually a map of every member to their roles or
    badges. A suspended account is the last one that should be able to
    enumerate the community, moderators included."""
    _ana, boris, _room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)

    assert (await other_client.get("/api/roles/badges")).status_code == 403
    assert (await other_client.get("/api/badges/display")).status_code == 403


async def test_reinstatement_gives_the_community_back(mod_client, 
    app, new_user, sign_in, pair, other_client
):
    """The confinement has to lift as cleanly as it landed — the per-worker
    cache is what makes that non-obvious."""
    _ana, boris, room = pair
    mod = await mod_client()
    await _suspend(mod, boris.id)
    assert (await other_client.get(f"/api/chat/rooms/{room.id}/messages")).status_code == 403

    await mod.post(f"/api/admin/users/{boris.id}/unsuspend")

    assert (await other_client.get(f"/api/chat/rooms/{room.id}/messages")).status_code == 200
    assert (await (await other_client.get("/api/users/me")).get_json())["suspension"] is None
