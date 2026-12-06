"""The animated ceiling belongs to the operator, not to a constant.

Two halves, and the second is the one worth having. That the DECODER honours a
width and a budget is already pinned in tests/test_media_images.py, which calls
`process_animated` directly with keyword arguments. What nothing covered was the
WIRING: whether the worker reads `site_settings` at all, or quietly keeps using
the module defaults while the admin page cheerfully saves a number that changes
nothing. That failure has no symptom — every animation still transcodes, just
not at the size the operator asked for — so this drives the real worker against
a real row and measures the file it wrote.
"""
import os

import pytest
from PIL import Image

from roundtable.config import Config
from roundtable.invites.service import get_settings
from roundtable.media.transcode import ANIMATED, READY
from roundtable.models import async_session

pytestmark = pytest.mark.integration


def _rendition(relpath: str) -> tuple[tuple[int, int], int]:
    """The written animation's size and frame count, read off disk.

    Off disk rather than off the return value on purpose: the column is what the
    clients read, so what matters is that the FILE the column names came out at
    the operator's ceiling."""
    with Image.open(os.path.join(Config.MEDIA_ROOT, relpath)) as img:
        return img.size, getattr(img, "n_frames", 1)


async def test_the_worker_serves_animation_at_the_operators_width(
    new_user, gif_bytes, pending_animated, run_transcode
):
    """The wiring, stated as a number nobody would pick by accident.

    96 is not the shipped default (480) and not the source width (400), so the
    output can only be 96 wide if the worker actually read the row.
    """
    owner = await new_user("Ada")
    async with async_session() as db:
        settings = await get_settings(db)
        settings.animated_max_width = 96
        await db.commit()

    asset_id = await pending_animated(owner.id, gif_bytes(400, 400, 6))
    asset = await run_transcode(asset_id)

    assert asset.transcode_state == READY, asset.transcode_error
    assert _rendition(asset.renditions[ANIMATED])[0] == (96, 96)


async def test_a_tightened_budget_costs_frames_and_not_length(
    new_user, gif_bytes, pending_animated, run_transcode
):
    """The other knob, and the property that makes it safe to tighten.

    Frames are dropped evenly and each survivor absorbs the time of the ones
    after it, so an operator who halves the budget shortens nothing — they make
    it choppier. Losing the second half of a GIF would lose the punchline, which
    for this content type is the entire payload.
    """
    owner = await new_user("Boris")
    async with async_session() as db:
        settings = await get_settings(db)
        settings.animated_max_width = 200
        # 200x200 is 40k pixels a frame, so one megapixel buys 25 frames — fewer
        # than the 40 the source carries, which is what forces the thinning. The
        # arithmetic is spelled out because a budget that silently fits would
        # leave this test passing while proving nothing.
        settings.animated_budget_mp = 1
        await db.commit()

    # 40 frames at 50ms = 2000ms. Thinned to 25 that is 12.5fps, comfortably
    # above the 5fps floor below which the whole thing would be refused instead.
    asset_id = await pending_animated(owner.id, gif_bytes(200, 200, 40, ms=50))
    asset = await run_transcode(asset_id)

    assert asset.transcode_state == READY, asset.transcode_error
    size, frames = _rendition(asset.renditions[ANIMATED])
    assert size == (200, 200)
    assert frames < 40, "the budget should have forced frames to be dropped"
    assert asset.duration_ms == 2000, "the animation must still run its full length"


async def test_the_settings_round_trip_through_the_admin_api(client, admin_client):
    res = await client.patch(
        "/api/admin/settings",
        json={
            "animated_max_width": 640,
            "animated_budget_mp": 80,
            "animated_timeout_seconds": 90,
        },
    )
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["animated_max_width"] == 640
    assert body["animated_budget_mp"] == 80
    assert body["animated_timeout_seconds"] == 90


async def test_zero_becomes_the_floor_rather_than_switching_animation_off(client, admin_client):
    """The failure this validation exists for.

    An operator reaching for "no animation, please" would type 0, and a stored 0
    means every upload divides by a zero-pixel frame — animation off for the
    whole instance, by way of a crash rather than a decision. A floor cannot be
    got round the way a rejected value can be retried with 1.
    """
    res = await client.patch(
        "/api/admin/settings",
        json={
            "animated_max_width": 0,
            "animated_budget_mp": 0,
            # And the same reasoning for the time budget, where 0 would mean
            # every transcode is killed the instant it starts — which reads as
            # the feature being broken rather than a setting being wrong.
            "animated_timeout_seconds": 0,
        },
    )
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["animated_max_width"] == 64
    assert body["animated_budget_mp"] == 1
    assert body["animated_timeout_seconds"] == 5


async def test_something_that_is_not_a_number_is_refused_rather_than_clamped(client, admin_client):
    """Clamping is for numbers out of range. "wide" is not a number out of
    range, and silently turning it into 64 would hide a broken caller."""
    res = await client.patch("/api/admin/settings", json={"animated_max_width": "wide"})
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_animated_max_width"
