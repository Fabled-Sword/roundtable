"""Turning an animated upload into something safe to hand a phone.

Detection is synchronous and the frames are not. `is_animated` is a header read
— cheap enough to run inside the upload request — and it must run there, because
`media_assets.animated` has to be true before the member can send the message.
A body's HTML is built at send time and then PERSISTED: a message sent while its
transcode was still queued would be permanently wrong, with nothing to notice
and no later pass to fix it. Only the expensive half is deferred.

**The original bytes are staged outside MEDIA_ROOT.** They are the one thing in
the system that has not been decoded and re-encoded, and `/media/<path>` serves
anything under that directory — so staging them there would hand out exactly
what the pipeline exists to prevent. They live under `Config.TRANSCODE_ROOT`,
keyed by asset id, and are removed once they can no longer be needed.

**A transcode that does not finish is a failed upload.** Not a picture with a
missing extra — a failure, presented as one. The still is withheld until the
animation lands: "I'd rather we don't land a still from a failed transcode
because that implies that something went right which is confusing to a user".
So a body shows a spinner while this runs and a failure
notice if it dies, and never a photograph the member did not choose to post on
its own. The gallery skips it entirely until it is `ready`.

There is exactly ONE failure state, and every way this can go wrong lands in it
with a sentence saying which:

  * the file will not decode
  * it is larger than the operator's ceiling allows
  * it ran past the operator's time budget and was killed (media/sandbox.py)
  * the decode process died without answering — an OOM kill, a native crash
  * the staged original is gone
  * the job exhausted its attempts on something none of the above named

The last one is the reason `on_dead` exists. Before it, an unforeseen exception
retried six times, dead-lettered in the `jobs` table, and left the asset
`pending` forever — the member watching a spinner that would never resolve while
the only record of it sat on an admin page they cannot see.

When a transcode finishes it RE-RENDERS the bodies that already reference the
asset, the same way `links/backfill.py` re-renders a body when its cards
resolve. That is what makes the send-during-transcode race survivable rather
than merely unlikely: the body gains its picture when the file appears, and
gains a failure notice when the transcode dies.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import os
from datetime import timedelta

from sqlalchemy import select

from roundtable.config import Config
from roundtable.invites.service import get_settings
from roundtable.jobs.queue import register
from roundtable.media.images import InvalidImageError, OversizeAnimationError
from roundtable.media.sandbox import TranscodeCrashed, TranscodeTimeout, run_bounded
from roundtable.models.chat import Message
from roundtable.models.media_asset import MediaAsset

logger = logging.getLogger("roundtable.media.transcode")

PENDING = "pending"
READY = "ready"
FAILED = "failed"
# The label an animated file takes in `renditions`. Deliberately not a number:
# both clients map numeric labels to widths and pick the nearest, so a numeric
# key would let a request for a still resolve to the animation. Being in that
# dict at all is what makes the file visible to `rendition_paths`, and therefore
# unlinked on delete, counted by the storage card, and reapable — with no change
# to any of them.
ANIMATED = "animated"

# The most time an admin may give one transcode, in seconds. Past this a member
# watching the spinner has waited too long for any answer to be worth it.
ANIMATED_TIMEOUT_MAX = 600

# One at a time. The work is CPU-bound in a child process, so claiming several
# only queues them behind each other while holding more rows locked.
BATCH = 1

# How far back to look for bodies that already reference a freshly transcoded
# asset. The upload precedes the send, so anything referencing it was written in
# the window between the two — minutes at the outside. Bounded because the scan
# reads bodies rather than joining on an index, and unbounded it would walk the
# whole table to find at most a handful of rows.
RERENDER_WINDOW = timedelta(hours=6)

# What `transcode_error` holds, and who reads it: the OWNER, through
# GET /api/media/<id>/transcode. Never the body, which is rendered once and read
# by everybody — a decoder's complaint about somebody's upload is theirs.
#
# Written as finished sentences rather than codes for the UI to translate. There
# is one surface, it shows this string verbatim, and a second vocabulary mapping
# reasons to wording is a place for the two to drift apart.
SOURCE_GONE = "The original upload is no longer available, so there is nothing left to convert."
GAVE_UP = "Processing failed repeatedly and was given up on."


def staging_path(asset_id) -> str:
    """Where an asset's original bytes wait. Derived from the id rather than
    stored in a column — there is exactly one per asset and the id is the key."""
    return os.path.join(Config.TRANSCODE_ROOT, f"{asset_id.hex if hasattr(asset_id, 'hex') else asset_id}")


def stage(asset_id, data: bytes) -> None:
    os.makedirs(Config.TRANSCODE_ROOT, exist_ok=True)
    with open(staging_path(asset_id), "wb") as fh:
        fh.write(data)


def unstage(asset_id) -> None:
    """Drop the original. Tolerates a missing file — a retried or already-swept
    job must not fail over bytes that are correctly gone."""
    try:
        os.remove(staging_path(asset_id))
    except OSError:
        pass


async def _fail(db, asset, reason: str) -> None:
    """Land a failure and repaint what was showing the spinner.

    The source is deliberately KEPT. Every reason that reaches here except a
    missing original can change without the file changing: an operator raises
    the ceiling, a loaded box stops timing out, a decoder gets patched. Retry is
    offered on all of them, and retry needs the bytes. `retention.py` sweeps
    them after a week, which is when the offer expires.
    """
    asset.transcode_state = FAILED
    asset.transcode_error = reason
    await db.commit()
    await _rerender(db, asset.id, asset.created_at)


async def _transcode_one(db, target_type: str, target_id) -> None:
    asset = await db.get(MediaAsset, target_id)
    if asset is None or asset.transcode_state != PENDING:
        # Deleted, retried past, or already done between claim and run. Not a
        # failure — the job has nothing left to do and retires.
        return

    path = staging_path(target_id)
    if not os.path.exists(path):
        # The source is gone and cannot come back, so retrying would fail
        # identically six more times. Fail it now with a reason a person can
        # act on rather than letting the queue discover it slowly.
        await _fail(db, asset, SOURCE_GONE)
        return

    with open(path, "rb") as fh:
        data = fh.read()

    # Read per job, not cached: an operator who lowers the ceiling because the
    # disk is filling wants the NEXT transcode to obey it, not the next restart.
    # One extra row read against work that is about to decode a whole animation.
    #
    # The budget is stored in megapixels because that is the number a person can
    # hold; this is the one place it becomes pixels.
    settings = await get_settings(db)
    encode = functools.partial(
        run_bounded,
        max_width=settings.animated_max_width,
        pixel_budget=settings.animated_budget_mp * 1_000_000,
        timeout=float(settings.animated_timeout_seconds),
    )
    try:
        out = await asyncio.get_event_loop().run_in_executor(
            None, encode, data, Config.MEDIA_ROOT
        )
    # Four refusals, one state. They differ in what the member should be told and
    # in nothing else: each is terminal for this attempt, each keeps the source,
    # and each offers the same retry. Returning rather than raising is what keeps
    # them out of the queue's retry ladder — decoding a bomb five more times to
    # confirm it is still a bomb is the attack, not the defence.
    except OversizeAnimationError as exc:
        # NOT a permanent refusal, so not a state of its own: the ceiling it hit
        # is `animated_max_width` / `animated_budget_mp`, both of which an admin
        # can raise.
        await _fail(
            db,
            asset,
            "This animation is larger than the limit this community allows. "
            f"An admin can raise it. ({exc})",
        )
    except InvalidImageError as exc:
        await _fail(db, asset, f"The file could not be read as an animation. ({exc})")
    except TranscodeTimeout as exc:
        await _fail(
            db,
            asset,
            f"Converting this animation took too long and was stopped. ({exc})",
        )
    except TranscodeCrashed as exc:
        await _fail(
            db,
            asset,
            "Converting this animation stopped unexpectedly — it may be too "
            f"large to process on this server. ({exc})",
        )
    else:
        # Whole-object assignment so SQLAlchemy marks the JSONB column dirty.
        asset.renditions = {**asset.renditions, ANIMATED: out["path"]}
        asset.transcode_state = READY
        asset.transcode_error = None
        asset.duration_ms = out["duration_ms"]
        await db.commit()
        unstage(target_id)
        await _rerender(db, asset.id, asset.created_at)


async def _on_dead(db, target_type: str, target_id, error: str) -> None:
    """The job gave up. Tell the asset, which is the only place a member looks.

    Without this the two halves of a permanent failure never met: the `jobs` row
    kept the error where an operator could find it, and the asset kept
    `pending` — a spinner with nothing behind it, forever, on the one screen the
    person who uploaded the file is actually looking at.

    Anything that reaches here is by definition something `_transcode_one` did
    not anticipate, so the queue's own message is the most honest thing to show.
    """
    asset = await db.get(MediaAsset, target_id)
    if asset is None or asset.transcode_state != PENDING:
        return
    await _fail(db, asset, f"{GAVE_UP} ({error})")


async def _rerender(db, asset_id, created_at=None) -> None:
    """Rebuild the bodies that already mention this asset, and tell open clients.

    Without this, what a member sees would depend on whether they typed quickly —
    a body rendered before the transcode landed would keep its spinner forever,
    and one rendered before it failed would keep promising an animation that does
    not exist. Bodies are persisted, so nothing else would ever correct either.

    Takes an id and a timestamp rather than the row, because one caller has no
    row left: removing a failed upload deletes the asset and then repaints the
    bodies that were showing it, and by then there is nothing to read a
    `created_at` off.
    """
    from roundtable.content.compose import build_body
    from roundtable.links.backfill import _announce
    from roundtable.posts.render import collect_media_and_cards

    since = created_at - RERENDER_WINDOW if created_at else None
    stmt = select(Message).where(Message.deleted_at.is_(None))
    if since is not None:
        stmt = stmt.where(Message.created_at >= since)
    rows = (await db.execute(stmt)).scalars().all()

    target = str(asset_id)
    for row in rows:
        refs = {
            str(x["media_id"])
            for x in collect_media_and_cards(row.body_json or {})
            if x["kind"] == "image" and x["media_id"]
        }
        if target not in refs:
            continue
        built = await build_body(db, row.body_json)
        if built.body_html == row.body_html:
            continue
        row.body_html = built.body_html
        await db.commit()
        try:
            await _announce(db, row)
        except Exception:  # pragma: no cover - a repaint is not worth the job
            logger.exception("transcode re-render announce failed for %s", row.id)


register("transcode", _transcode_one, batch=BATCH, on_dead=_on_dead)
