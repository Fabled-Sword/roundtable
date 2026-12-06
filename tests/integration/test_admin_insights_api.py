"""The owner's instrument — `GET /api/admin/insights`.

The screen exists because every figure on it was already in the database and
none of it was reachable without a psql prompt.

Two of these tests guard failure modes that would be invisible in a browser on a
working instance:

* **The empty community.** Zero bursts is the FIRST thing this route ever
  answers, on every fresh install, and it is the shape a ratio divides by.
* **The gate.** The route reports the whole community. A signed-in member who is
  not an admin must get 403 and no figures — not a 200 with a smaller number.
"""
import pytest

from datetime import datetime, timedelta, timezone

from roundtable.admin.routes import _INSIGHT_DEFAULT_DAYS, _insights_cache
from roundtable.engagement.config import DEFAULTS as ENG_DEFAULTS
from roundtable.engagement.upsert import upsert_member_stats
from roundtable.models import async_session

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _no_cached_report():
    """The route caches per window in a module global, so a test would otherwise
    read the previous test's community. Cleared on both sides: this module must
    neither inherit a report nor leave one behind for whatever runs next."""
    _insights_cache.clear()
    yield
    _insights_cache.clear()


async def _insights(client, **params):
    qs = "".join(f"?{k}={v}" for k, v in params.items())
    res = await client.get(f"/api/admin/insights{qs}")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def test_a_brand_new_community_answers_with_zeroes_rather_than_failing(admin_client, client):
    """The empty case is the default case — nothing has run yet on a fresh install."""
    body = await _insights(client)

    assert body["promotions"] == {"bursts": 0, "promoted": 0}
    assert body["messages"]["count"] == 0
    # No rate is served at all. A 0.0 here would read as "you promote nothing"
    # when the truth is "the engine has not found anything to promote yet", and
    # only the raw pair keeps those two apart.
    assert "rate" not in body["promotions"]


async def test_the_admin_themself_counts_as_a_member(admin_client, client):
    body = await _insights(client)
    assert body["members"]["total"] == 1


async def test_a_promotion_lands_in_the_funnel(admin_client, client, new_room, add_member, say, promote):
    # Being an admin is not being in the room — posting is gated on membership,
    # not on the badge, which is the whole point of `not_a_member`.
    room = await new_room("general")
    await add_member(room, admin_client)
    first = await say(client, room, "Kickoff at six")
    await promote(client, room, first["id"])

    body = await _insights(client)
    assert body["promotions"]["promoted"] == 1
    assert body["messages"]["count"] >= 1


async def test_messages_are_counted(admin_client, client, new_room, add_member, say):
    room = await new_room("general")
    await add_member(room, admin_client)
    await say(client, room, "one")
    await say(client, room, "two")

    body = await _insights(client)
    assert body["messages"]["count"] == 2
    # Nothing existed before this window, so the comparison is a real zero
    # rather than an absent key — the client subtracts these.
    assert body["messages"]["count_prior"] == 0


@pytest.mark.parametrize("days", [7, 30, 90])
async def test_each_offered_window_is_honoured(admin_client, client, days):
    body = await _insights(client, days=days)
    assert body["window_days"] == days


@pytest.mark.parametrize("bad", ["999", "0", "-7", "abc", ""])
async def test_a_window_we_do_not_offer_falls_back_instead_of_erroring(admin_client, client, bad):
    """An unknown window is a client bug, not a member-facing failure — and an
    unbounded one would let a caller mint a cache entry per value, each holding
    a full scan. The allowlist is what makes the cache's key space finite."""
    body = await _insights(client, days=bad)
    assert body["window_days"] == _INSIGHT_DEFAULT_DAYS


async def test_a_signed_in_member_who_is_not_an_admin_gets_nothing(new_user, sign_in, other_client):
    """The gate that matters. This route reports on the whole community, so the
    failure to catch would be a 200 carrying a subset — which looks like a
    working page rather than a leak."""
    bob = await new_user("Bob")
    await sign_in(other_client, bob)

    res = await other_client.get("/api/admin/insights")
    assert res.status_code == 403
    assert "members" not in (await res.get_json())


async def test_a_signed_out_caller_gets_nothing(client):
    res = await client.get("/api/admin/insights")
    assert res.status_code == 401


# ------------------------------------------------------ who has gone quiet

QUIET_DAYS = ENG_DEFAULTS["quiet_after_days"]
STREAK_DAYS = ENG_DEFAULTS["streak_worth_noting"]


async def _seen_days_ago(user, days: int, *, streak: int = 1):
    """Put a member's last visit N days in the past, with a streak they were on.

    Written straight to member_stats rather than through `touch_active_day`,
    which only ever writes TODAY — the whole subject here is the past.
    """
    async with async_session() as db:
        await upsert_member_stats(
            db,
            user.id,
            {
                "last_active_on": (datetime.now(timezone.utc) - timedelta(days=days)).date(),
                "current_streak": streak,
                "longest_streak": streak,
            },
        )
        await db.commit()


async def _drift(client) -> dict:
    return (await _insights(client))["drifting"]


async def test_a_member_gone_longer_than_the_window_is_named(admin_client, client, new_user):
    mara = await new_user("Mara")
    await _seen_days_ago(mara, QUIET_DAYS + 5)

    members = (await _drift(client))["members"]

    assert [m["display_name"] for m in members] == ["Mara"]
    assert members[0]["days_away"] == QUIET_DAYS + 5


async def test_somebody_here_yesterday_is_not_on_the_list(admin_client, client, new_user):
    mara = await new_user("Mara")
    await _seen_days_ago(mara, 1)

    assert (await _drift(client))["members"] == []


async def test_the_boundary_is_inclusive_and_one_day_inside_it_is_not(admin_client, client, new_user, other_client):
    """The threshold the task asked to pin. Exactly `quiet_after_days` away
    COUNTS as quiet; one day less does not. Stated as a test because a boundary
    nobody wrote down is one the next edit moves by one without noticing."""
    on_the_line = await new_user("Mara")
    inside = await new_user("Tobin")
    await _seen_days_ago(on_the_line, QUIET_DAYS)
    await _seen_days_ago(inside, QUIET_DAYS - 1)

    names = {m["display_name"] for m in (await _drift(client))["members"]}

    assert names == {"Mara"}


async def test_a_real_streak_ending_shows_up_before_the_quiet_window(admin_client, client, new_user):
    """The second way onto the list, and the reason it exists: somebody who came
    every day for a fortnight and stopped three days ago has not been gone long,
    but something changed — and that is worth knowing before it becomes a month."""
    mara = await new_user("Mara")
    await _seen_days_ago(mara, 3, streak=STREAK_DAYS + 7)

    members = (await _drift(client))["members"]

    assert [m["display_name"] for m in members] == ["Mara"]
    assert members[0]["streak_lost"] == STREAK_DAYS + 7
    # Not yet past the window — the UI distinguishes "gone" from "just stopped".
    assert members[0]["quiet"] is False


async def test_a_short_streak_ending_is_noise_and_is_left_out(admin_client, client, new_user):
    mara = await new_user("Mara")
    await _seen_days_ago(mara, 3, streak=STREAK_DAYS - 1)

    assert (await _drift(client))["members"] == []


async def test_a_streak_that_only_broke_yesterday_is_not_called_broken(admin_client, client, new_user):
    """Yesterday is still an unbroken run — they may simply not have opened it
    today. Reporting it would put half the community on the list every morning."""
    mara = await new_user("Mara")
    await _seen_days_ago(mara, 1, streak=STREAK_DAYS + 30)

    assert (await _drift(client))["members"] == []


async def test_the_wire_carries_no_measure_of_what_anybody_contributed(admin_client, client, new_user):
    """The boundary this panel is built around. `pulse_score` is documented as
    never shown as a number, and an owner screen that ranks people by output is
    a scoreboard nobody asked to be on — so the ranking fields must not be on
    the wire at all, where a later UI could quietly start rendering them."""
    mara = await new_user("Mara")
    await _seen_days_ago(mara, QUIET_DAYS + 1)

    member = (await _drift(client))["members"][0]

    for banned in ("pulse_score", "pulse_norm", "standing_score", "level", "taste_points", "messages", "posts"):
        assert banned not in member, banned


async def test_the_window_travels_with_the_answer(admin_client, client):
    """So the UI can say what "quiet" currently MEANS rather than hardcoding a
    number the operator is free to change in the Engagement tab."""
    drift = await _drift(client)

    assert drift["quiet_after_days"] == QUIET_DAYS
    assert drift["streak_worth_noting"] == STREAK_DAYS


async def test_an_account_that_was_never_used_is_counted_not_named(admin_client, client, new_user):
    """Almost always an invite that did not land — a different thing from
    somebody who left, and not a list worth putting names on."""
    await new_user("Ghost")  # no member_stats row at all

    drift = await _drift(client)

    assert drift["members"] == []
    # Registered just now, so still inside the grace the window gives them.
    assert drift["never_seen"] == 0


async def test_a_silent_channel_is_reported(admin_client, client, new_room, add_member):
    room = await new_room("general")
    await add_member(room, admin_client)

    rooms = (await _drift(client))["rooms"]

    assert [r["name"] for r in rooms] == ["general"]
    # Never had a message: silent_days is null rather than a made-up zero.
    assert rooms[0]["silent_days"] is None
    assert rooms[0]["members"] == 1


async def test_a_member_who_has_never_opened_a_room_counts_as_behind(
    admin_client, client, new_room, add_member, say, new_user, sign_in, other_client
):
    """Never-read has to count. A NULL last_read_at silently dropping out of the
    comparison would report the least-read rooms as the best kept up with."""
    room = await new_room("general")
    await add_member(room, admin_client)
    tobin = await new_user("Tobin")
    await add_member(room, tobin)
    await say(client, room, "anyone about?")

    rooms = {r["name"]: r for r in (await _drift(client))["rooms"]}

    assert rooms["general"]["members"] == 2
    assert rooms["general"]["behind"] >= 1
