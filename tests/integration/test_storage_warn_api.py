"""The disk warn threshold, as a number the operator owns.

The card's bar used to turn red past a hard-coded `> 0.9` in AdminView.vue — a
threshold nobody chose, nobody could see, and nobody could move. It is a setting
now (80% by default), because that card
measures the whole FILESYSTEM: 80% of 15 TB is three terabytes of headroom and
80% of a 32 GB VPS is six gigabytes, so the right answer belongs to the box.

What the threshold MEANS is pinned on the client, in
frontend/src/utils/__tests__/diskWarning.test.ts. What is pinned here is the
storage side of it — that the number survives a round trip and that the clamp
cannot leave a value the card would read as nonsense.
"""
import pytest

pytestmark = pytest.mark.integration


async def _patch(client, value):
    res = await client.patch("/api/admin/settings", json={"storage_warn_percent": value})
    assert res.status_code == 200, await res.get_json()
    return (await res.get_json())["storage_warn_percent"]


async def test_a_fresh_instance_already_has_the_operators_default(client, admin_client):
    res = await client.get("/api/admin/settings")
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["storage_warn_percent"] == 80


async def test_it_round_trips(client, admin_client):
    assert await _patch(client, 65) == 65
    res = await client.get("/api/admin/settings")
    assert (await res.get_json())["storage_warn_percent"] == 65


async def test_zero_is_off_rather_than_warn_about_everything(client, admin_client):
    """The page's established idiom, and the only way to silence the bar. A
    threshold of 0 read literally would warn on every disk in existence."""
    assert await _patch(client, 0) == 0


async def test_a_threshold_below_half_is_floored(client, admin_client):
    """Not a warning — a colour the card would wear permanently. An alert that
    is always on is one nobody reads, so 0 is the way to mean "never", not 1."""
    assert await _patch(client, 5) == 50


async def test_a_hundred_is_capped_below_full(client, admin_client):
    """100 would only ever fire on a disk that has already stopped accepting
    writes, which is a report rather than a warning."""
    assert await _patch(client, 100) == 99


async def test_something_that_is_not_a_number_is_refused(client, admin_client):
    res = await client.patch("/api/admin/settings", json={"storage_warn_percent": "most of it"})
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_storage_warn_percent"


async def test_an_ordinary_member_cannot_move_it(client, new_user, sign_in, other_client):
    """It is an instance-wide operational setting, not a per-member preference."""
    member = await new_user("Boris")
    await sign_in(other_client, member)
    res = await other_client.patch("/api/admin/settings", json={"storage_warn_percent": 99})
    assert res.status_code in (401, 403)
