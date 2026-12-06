"""Service announcements — the operator's own voice, for a window.

The window is the whole design, so most of this module is the clock. An
announcement is live between two instants and reaches whoever is looking during
them — which is what lets it reach somebody who was not here when it was
written, and what makes it stop on its own afterwards.

The failure this guards against is quiet in both directions: a notice nobody can
see looks exactly like a notice nobody has dismissed, and a notice that outlives
its window looks exactly like one somebody meant to leave up.
"""
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.integration


def _iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat()


HOUR = timedelta(hours=1)


async def _create(client, heading="Maintenance Thursday", *, importance="info",
                  starts=-HOUR, ends=HOUR, body="We'll be down 20 minutes."):
    return await client.post(
        "/api/admin/announcements",
        json={
            "heading": heading,
            "body": body,
            "importance": importance,
            "starts_at": _iso(starts),
            "ends_at": _iso(ends),
        },
    )


async def _live(client) -> list[str]:
    res = await client.get("/api/announcements")
    assert res.status_code == 200, await res.get_json()
    return [a["heading"] for a in (await res.get_json())["items"]]


async def test_a_live_announcement_reaches_a_member(admin_client, new_user, sign_in,
                                                    other_client, client):
    assert (await _create(client)).status_code == 201
    await sign_in(other_client, await new_user("Ana"))
    assert await _live(other_client) == ["Maintenance Thursday"]


async def test_it_reaches_somebody_who_joined_after_it_was_written(
    admin_client, new_user, sign_in, other_client, client
):
    """The operator's actual ask: *"a new user gets to see it if it starts before
    they join."* Nothing was fanned out when this was written, so there is no
    recipient list for a later account to be missing from."""
    assert (await _create(client, "Read this first")).status_code == 201
    latecomer = await new_user("Newcomer")
    await sign_in(other_client, latecomer)
    assert await _live(other_client) == ["Read this first"]


async def test_a_future_announcement_is_not_live_yet(admin_client, client):
    assert (await _create(client, "Next week", starts=HOUR, ends=2 * HOUR)).status_code == 201
    assert await _live(client) == []


async def test_an_expired_announcement_stops_on_its_own(admin_client, client):
    """No job takes it down and nobody has to remember to. Its window closed."""
    assert (await _create(client, "Yesterday", starts=-2 * HOUR, ends=-HOUR)).status_code == 201
    assert await _live(client) == []


async def test_dismissing_is_per_person(admin_client, new_user, sign_in, other_client, client):
    created = await _create(client, "Upgrade tonight")
    aid = (await created.get_json())["id"]
    await sign_in(other_client, await new_user("Ana"))
    assert await _live(other_client) == ["Upgrade tonight"]

    assert (await other_client.post(f"/api/announcements/{aid}/dismiss")).status_code == 200
    assert await _live(other_client) == []
    # Ada put nothing away, so Ada still has it.
    assert await _live(client) == ["Upgrade tonight"]


async def test_dismissing_twice_is_harmless(admin_client, client):
    aid = (await (await _create(client)).get_json())["id"]
    assert (await client.post(f"/api/announcements/{aid}/dismiss")).status_code == 200
    # Two tabs, or a double click. Neither is an error.
    assert (await client.post(f"/api/announcements/{aid}/dismiss")).status_code == 200


async def test_editing_brings_it_back_for_everyone_who_dismissed_it(admin_client, client):
    """Correcting a wrong date must reach the people who already read the wrong
    one — otherwise the fix lands on exactly the half that did not need it."""
    aid = (await (await _create(client, "Down at 8pm")).get_json())["id"]
    await client.post(f"/api/announcements/{aid}/dismiss")
    assert await _live(client) == []

    res = await client.patch(f"/api/admin/announcements/{aid}", json={"heading": "Down at 9pm"})
    assert res.status_code == 200, await res.get_json()
    assert await _live(client) == ["Down at 9pm"]


async def test_the_loudest_comes_first(admin_client, client):
    await _create(client, "A note", importance="info")
    await _create(client, "Heads up", importance="warning")
    await _create(client, "We are down", importance="critical")
    assert await _live(client) == ["We are down", "Heads up", "A note"]


async def test_an_inverted_window_is_refused(admin_client, client):
    res = await _create(client, "Backwards", starts=HOUR, ends=-HOUR)
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "window_inverted"


async def test_a_heading_is_required(admin_client, client):
    res = await _create(client, "   ")
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "heading_required"


async def test_an_unknown_importance_is_refused(admin_client, client):
    assert (await _create(client, importance="apocalyptic")).status_code == 400


async def test_the_admin_list_shows_finished_and_scheduled_too(admin_client, client):
    """The member endpoint answers "what should I see"; this one answers "why
    can nobody see mine", which needs the ones that are not live."""
    await _create(client, "Over", starts=-2 * HOUR, ends=-HOUR)
    await _create(client, "Now", starts=-HOUR, ends=HOUR)
    await _create(client, "Later", starts=HOUR, ends=2 * HOUR)
    res = await client.get("/api/admin/announcements")
    assert res.status_code == 200
    assert {a["heading"] for a in (await res.get_json())["items"]} == {"Over", "Now", "Later"}
    assert await _live(client) == ["Now"]


async def test_deleting_removes_it_from_the_ribbon(admin_client, client):
    aid = (await (await _create(client)).get_json())["id"]
    assert (await client.delete(f"/api/admin/announcements/{aid}")).status_code == 200
    assert await _live(client) == []


async def test_dismissing_something_already_deleted_is_harmless(admin_client, client):
    """The race that actually happens: the operator takes a notice down while it
    is on somebody's screen, and their Dismiss names a row that is gone."""
    aid = (await (await _create(client)).get_json())["id"]
    await client.delete(f"/api/admin/announcements/{aid}")
    assert (await client.post(f"/api/announcements/{aid}/dismiss")).status_code == 200


async def test_writing_one_needs_the_capability(new_user, sign_in, other_client):
    await sign_in(other_client, await new_user("Ana"))
    assert (await _create(other_client)).status_code == 403
    assert (await other_client.get("/api/admin/announcements")).status_code == 403


async def test_reading_them_does_not(admin_client, new_user, sign_in, other_client, client):
    """Every member reads the ribbon; only some can write to it."""
    await _create(client)
    await sign_in(other_client, await new_user("Ana"))
    assert (await other_client.get("/api/announcements")).status_code == 200
