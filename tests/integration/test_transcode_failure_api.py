"""A failed transcode is a failed upload, and says so to the person who posted it.

Three things had to be true at once and only the first was:

1. the operator can see that background work died;
2. the MEMBER is told their upload failed, and why;
3. nothing on screen suggests it worked.

The third is the one that reshaped this. The still image exists from the moment
of upload and rendering it was free, so a failed animation used to land as a
perfectly good photograph with a small badge on it — "I'd rather we don't land a
still from a failed transcode because that implies that something went right
which is confusing to a user". So there is no picture at
all until the animation lands, in bodies or in galleries.

And the hole underneath all of it: an exception `_transcode_one` did not
anticipate retried six times, dead-lettered, and left the asset `pending`
forever. The member watched a spinner that would never resolve while the only
record sat on an admin page they cannot open. That is what `on_dead` closes, and
it is the last test here.
"""
import os

import pytest
from sqlalchemy import select

from roundtable.config import Config
from roundtable.invites.service import get_settings
from roundtable.jobs.queue import MAX_ATTEMPTS, _defer, enqueue
from roundtable.media.gallery import list_photos
from roundtable.media.transcode import FAILED, READY
from roundtable.models import async_session
from roundtable.models.job import Job
from roundtable.models.media_asset import MediaAsset

pytestmark = pytest.mark.integration


async def _job_id(db, target_id):
    return (await db.execute(select(Job.id).where(Job.target_id == target_id))).scalar_one()


# A source that cannot be thinned into the budget without falling below the
# 5fps floor, which is what makes the refusal a POLICY one rather than a
# decimation. At the shipped 480px ceiling each frame costs 230,400 pixels, so a
# one-megapixel budget buys four of them — four frames over twenty seconds is a
# slideshow, and the pipeline refuses rather than pretending it is an animation.
BUDGET_MP = 1
OVER_BUDGET = dict(width=500, height=500, frames=20, ms=1000)


async def _tighten_the_budget(db) -> None:
    settings = await get_settings(db)
    settings.animated_budget_mp = BUDGET_MP
    await db.commit()


async def test_a_size_refusal_is_a_failure_now_and_a_retryable_one(
    new_user, gif_bytes, pending_animated, run_transcode
):
    """`oversize` was its own state so the UI could withhold a retry it believed
    would fail identically. The belief was wrong: the wall is an admin setting.

    "we refuse files over a certain size the user can't tell the difference this
    just happens to be an admin levered fail state".
    """
    owner = await new_user("Ada")
    async with async_session() as db:
        await _tighten_the_budget(db)

    asset = await run_transcode(await pending_animated(owner.id, gif_bytes(**OVER_BUDGET)))

    assert asset.transcode_state == FAILED
    assert "admin" in asset.transcode_error, "the reason has to name the way out"
    # Kept, which is the whole point: raise the ceiling and the same file goes
    # through. A refusal that discarded the source would make the advice a lie.
    assert os.path.exists(os.path.join(Config.TRANSCODE_ROOT, asset.id.hex))


async def test_a_broken_file_fails_with_the_decoders_own_words(
    new_user, png_bytes, pending_animated, run_transcode
):
    owner = await new_user("Ada")
    asset = await run_transcode(await pending_animated(owner.id, png_bytes(64, 64)))

    assert asset.transcode_state == FAILED
    assert "could not be read" in asset.transcode_error


async def test_a_failed_upload_leaves_the_gallery(
    new_user, gif_bytes, png_bytes, pending_animated, run_transcode
):
    """The picture disappears, not just its animation. "yes the failure
    disappears from their gallery".

    A second, healthy asset is present so a bug that emptied the gallery
    outright would not pass as the behaviour under test.
    """
    owner = await new_user("Ada")
    good = await pending_animated(owner.id, gif_bytes(64, 64, 4))
    bad = await pending_animated(owner.id, png_bytes(64, 64))
    assert (await run_transcode(good)).transcode_state == READY
    assert (await run_transcode(bad)).transcode_state == FAILED

    async with async_session() as db:
        assets, _ = await list_photos(db, owner.id, owner.id)

    assert [a.id for a in assets] == [good]


async def test_a_pending_upload_is_not_in_the_gallery_either(
    new_user, gif_bytes, pending_animated
):
    """Withheld for the same reason and with less to argue about: it is not a
    finished picture yet, and it appears when it becomes one."""
    owner = await new_user("Ada")
    await pending_animated(owner.id, gif_bytes(64, 64, 4))

    async with async_session() as db:
        assets, _ = await list_photos(db, owner.id, owner.id)

    assert assets == []


async def test_the_reason_is_the_owners_alone(
    client, other_client, new_user, sign_in, png_bytes, pending_animated, run_transcode
):
    """The one thing that could not ride in `body_html`.

    A body is rendered once and read by everyone in the room. A decoder's
    complaint about somebody's file — or a number naming the operator's
    ceiling — is not the room's business, which is why this is a request the
    owner makes rather than an attribute everybody receives.
    """
    owner = await new_user("Ada")
    stranger = await new_user("Boris")
    await sign_in(client, owner)
    await sign_in(other_client, stranger)
    asset_id = await pending_animated(owner.id, png_bytes(64, 64))
    await run_transcode(asset_id)

    mine = await client.get(f"/api/media/{asset_id}/transcode")
    theirs = await other_client.get(f"/api/media/{asset_id}/transcode")

    assert mine.status_code == 200
    body = await mine.get_json()
    assert body["state"] == FAILED
    assert "could not be read" in body["error"]
    assert body["retryable"] is True
    # 404, not 403: the id is in a body they can read, so confirming it exists
    # tells them nothing — and the flat answer is the simpler contract.
    assert theirs.status_code == 404


async def test_a_swept_original_stops_the_offer_rather_than_breaking_it(
    client, new_user, sign_in, png_bytes, pending_animated, run_transcode
):
    """`retryable` is the server's answer, not the client's to derive. It turns
    on whether the source survived retention, which only this side knows."""
    owner = await new_user("Ada")
    await sign_in(client, owner)
    asset_id = await pending_animated(owner.id, png_bytes(64, 64))
    await run_transcode(asset_id)
    os.remove(os.path.join(Config.TRANSCODE_ROOT, asset_id.hex))

    body = await (await client.get(f"/api/media/{asset_id}/transcode")).get_json()

    assert body["state"] == FAILED
    assert body["retryable"] is False


async def test_removing_a_failed_upload_removes_the_upload(
    client, new_user, sign_in, png_bytes, pending_animated, run_transcode
):
    """This used to clear the state and leave the still standing, which made
    sense while a failed animation still showed its picture. Nothing is shown
    now, so "dismiss" would have left a blank the member could not act on."""
    owner = await new_user("Ada")
    await sign_in(client, owner)
    asset_id = await pending_animated(owner.id, png_bytes(64, 64))
    await run_transcode(asset_id)

    res = await client.delete(f"/api/media/{asset_id}/transcode")

    assert res.status_code == 204
    async with async_session() as db:
        assert await db.get(MediaAsset, asset_id) is None
    assert not os.path.exists(os.path.join(Config.TRANSCODE_ROOT, asset_id.hex))


async def test_a_working_picture_cannot_be_removed_through_this_door(
    client, new_user, sign_in, gif_bytes, pending_animated, run_transcode
):
    """A `ready` asset is a picture, and deleting a picture has its own route
    with its own warning. This one only ever disposes of a failure."""
    owner = await new_user("Ada")
    await sign_in(client, owner)
    asset_id = await pending_animated(owner.id, gif_bytes(64, 64, 4))
    assert (await run_transcode(asset_id)).transcode_state == READY

    res = await client.delete(f"/api/media/{asset_id}/transcode")

    assert res.status_code == 409
    async with async_session() as db:
        assert await db.get(MediaAsset, asset_id) is not None


async def test_a_dead_job_stops_leaving_the_member_watching_a_spinner(
    new_user, png_bytes, pending_animated
):
    """The silent-permanent hole, closed.

    Nothing reconciled a dead-lettered job with the thing it was about. An
    unforeseen exception — an OOM kill, a full disk on the write, anything
    `_transcode_one` does not name — retried six times, died, and left the asset
    `pending` FOREVER. The error was preserved where an operator could find it
    and nowhere the person waiting on it would ever look.
    """
    owner = await new_user("Ada")
    asset_id = await pending_animated(owner.id, png_bytes(64, 64))
    async with async_session() as db:
        await enqueue(db, "transcode", "media_asset", asset_id)
        await db.commit()
        job = await db.get(Job, (await _job_id(db, asset_id)))
        job.attempts = MAX_ATTEMPTS
        await _defer(db, job, "MemoryError()")

    async with async_session() as db:
        asset = await db.get(MediaAsset, asset_id)

    assert asset.transcode_state == FAILED, "a dead job must reach its asset"
    assert "MemoryError" in asset.transcode_error

