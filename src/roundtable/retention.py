"""Nightly retention sweeps — the two growths nothing else bounds.

Runs right after the daily digest (same scheduler wake, its own advisory lock),
because "once a day, off-peak" is exactly the cadence retention wants and a
second scheduler would be one more loop to keep alive for no gain.

- **Read notifications.** The notification row is the durable copy — but only
  until it has been read. After `site_settings.notification_retention_days`
  (admin-tunable, 0 = keep forever) a read row serves nobody, and without a
  sweep the table grows for the life of the instance. Unread rows are never
  swept, whatever their age: unread means undelivered.

- **Dead jobs.** A background job that exhausted its attempts is kept, not
  deleted, so its error can be read in admin instead of vanishing into a log
  nobody tails. Kept is not kept forever: after `DEAD_JOB_DAYS` a failure has
  either been acted on or is not going to be, and a table that only grows is
  the exact fault this module exists to prevent.

- **Staged transcode sources.** An animated upload's ORIGINAL bytes are held
  outside the media root until the transcode has run. A failed one keeps its
  source so the member can retry; a commit that died between staging and the
  insert leaves one nothing points at. Both are bounded here — after a week a
  failed transcode stops being retryable, which the retry endpoint reports
  rather than silently queueing work that cannot be done.

- **Unclaimed files.** Bytes under the media root that no row anywhere points
  at: renditions left by a half-failed delete, an avatar orphaned by an older
  replace path that forgot the old file, a whole gallery cascade-deleted with
  the user who owned it.
  Nothing can find these from the database — that is what makes them different
  from every other sweep here, and why this one reconciles the DISK against the
  rows rather than querying rows alone. It is also why it is the most dangerous
  thing in this module: see `_sweep_unclaimed_files`.

- **Orphaned audio.** An audio upload that never landed on a soundboard — or
  whose last clip was removed (clip removal deliberately keeps the asset) — is
  invisible everywhere: galleries filter kind='image' and no UI lists unboarded
  audio, so the owner cannot even see it to tidy it. Photos are different on
  purpose (the gallery's "uploads" bucket is that surface), which is why this
  sweeps audio only.
"""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, text

from roundtable.config import Config
from roundtable.invites.service import get_settings
from roundtable.media.gallery import unlink_renditions
from roundtable.media.usage import claimed_relpaths, media_claims
from roundtable.models import async_session
from roundtable.models.media_asset import MediaAsset
from roundtable.models.job import DEAD, Job
from roundtable.auth.ratelimit import MAX_WINDOW_SECONDS
from roundtable.models.log_record import LogRecord
from roundtable.models.rate_limit import RateLimitEvent
from roundtable.models.notification import Notification
from roundtable.models.soundboard import SoundboardClip

logger = logging.getLogger("roundtable.retention")

# A week of grace before an unboarded audio upload counts as abandoned — long
# enough to survive "uploaded it, got distracted, boarded it tomorrow".
AUDIO_ORPHAN_DAYS = 7
# How long a dead job stays readable in admin. Long enough that a failure which
# happened while nobody was looking is still there a month later; short enough
# that a permanently broken handler doesn't fill the table.
DEAD_JOB_DAYS = 30
# Images are deliberately NOT swept by ROW, and that exemption still stands.
# Every image is already in its uploader's gallery — `media_assets.owner_id` is
# the whole of the collection mechanism — so an unsent photo is visible to the
# person who uploaded it and can be tidied by them. That is exactly what an
# unboarded audio clip is not, which is the distinction the audio sweep below
# turns on. Deleting a row here would take a picture out of somebody's gallery
# to reclaim bytes the storage card measures in kilobytes.
#
# What IS swept is the other leak: files on disk that no row points at at all.
# Nothing can put those back in a gallery, because nothing knows they exist.

# A staged original outlives its upload by a week — the same grace as an
# unboarded clip, and for the same reason: long enough to survive "it failed,
# I'll look at it tomorrow".
STAGED_SOURCE_DAYS = 7
# Distinct from the digest (84120319) and engagement (84120320) locks.
_LOCK_KEY = 84120321


async def run_retention_once() -> None:
    now = datetime.now(timezone.utc)
    async with async_session() as db:
        got = (await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY})).scalar()
        if not got:
            return  # another worker is handling this run
        try:
            settings = await get_settings(db)
            days = settings.notification_retention_days
            if days > 0:
                result = await db.execute(
                    delete(Notification).where(
                        Notification.read_at.isnot(None),
                        Notification.created_at < now - timedelta(days=days),
                    )
                )
                await db.commit()
                if result.rowcount:
                    logger.info("retention: swept %s read notifications", result.rowcount)

            # The internal log, bounded by BOTH the operator's window and a
            # hard row cap. The window is the policy — how far back
            # troubleshooting reaches, and how long an address is kept. The cap
            # is what a window cannot do: a crash loop writes more in an hour
            # than a quiet month, and this table is the one most able to fill a
            # disk. Trimming by row rather than by age, because the excess is
            # defined by count.
            log_days = settings.log_retention_days
            if log_days > 0:
                aged = await db.execute(
                    delete(LogRecord).where(LogRecord.at < now - timedelta(days=log_days))
                )
                await db.commit()
                if aged.rowcount:
                    logger.info("retention: swept %s log records past the window", aged.rowcount)

            cap = settings.log_max_rows
            if cap > 0:
                # Keep the newest `cap`; delete the rest. The subquery is
                # ordered and offset rather than counted first — one statement,
                # and it cannot race a concurrent insert into deleting too much.
                over = await db.execute(
                    delete(LogRecord).where(
                        LogRecord.id.in_(
                            select(LogRecord.id)
                            .order_by(LogRecord.at.desc())
                            .offset(cap)
                        )
                    )
                )
                await db.commit()
                if over.rowcount:
                    logger.info("retention: trimmed %s log records over the cap", over.rowcount)

            # The rate limiter's own evidence. `check()` prunes only the bucket
            # it is asked about, so a bucket nobody touches again keeps its rows
            # for good — which is how a counter table became the place this
            # deployment remembered every address that ever reached it, with no
            # policy and no way to see them.
            #
            # Nothing here needs to outlive its window, and the longest window
            # allowed is MAX_WINDOW_SECONDS, which check() enforces so this
            # sweep cannot cut a live limiter's legs off.
            spent = await db.execute(
                delete(RateLimitEvent).where(
                    RateLimitEvent.event_at < now - timedelta(seconds=MAX_WINDOW_SECONDS)
                )
            )
            await db.commit()
            if spent.rowcount:
                logger.info("retention: swept %s spent rate-limit events", spent.rowcount)

            dead = await db.execute(
                delete(Job).where(
                    Job.state == DEAD,
                    Job.died_at < now - timedelta(days=DEAD_JOB_DAYS),
                )
            )
            await db.commit()
            if dead.rowcount:
                logger.info("retention: swept %s dead jobs", dead.rowcount)

            swept = await asyncio.get_event_loop().run_in_executor(
                None, _sweep_staged_sources, now
            )
            if swept:
                logger.info("retention: swept %s staged transcode sources", swept)

            orphans = (
                await db.execute(
                    select(MediaAsset).where(
                        MediaAsset.kind == "audio",
                        MediaAsset.created_at < now - timedelta(days=AUDIO_ORPHAN_DAYS),
                        ~MediaAsset.id.in_(select(SoundboardClip.media_asset_id)),
                    )
                )
            ).scalars().all()
            for asset in orphans:
                unlink_renditions(asset, Config.MEDIA_ROOT)
                await db.delete(asset)
            if orphans:
                await db.commit()
                logger.info("retention: swept %s orphaned audio assets", len(orphans))

            # LAST, and that ordering is load-bearing. Every sweep above can
            # delete rows, and a row deleted here-but-not-yet leaves its files
            # looking claimed. Running the reconciliation afterwards means it
            # sees the state the other sweeps just produced, so a freshly
            # orphaned file is collected on this run rather than the next.
            # `settings` is still readable four commits later because the
            # sessionmaker sets expire_on_commit=False; with the default it
            # would try to refresh outside a greenlet and raise here, nightly,
            # where nobody is watching.
            files, freed = await _sweep_unclaimed_files(db, now, settings.media_orphan_days)
            if files:
                logger.info("retention: swept %s unclaimed files (%s bytes)", files, freed)
        finally:
            await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
            await db.commit()


async def _sweep_unclaimed_files(db, now: datetime, days: int) -> tuple[int, int]:
    """Delete files under MEDIA_ROOT that nothing in the database points at.

    **The most dangerous function in this module.** Everything else here deletes
    a row and the files that row owns; this deletes files on the strength of an
    absence, and a body_html is persisted HTML — a rendition removed while some
    body still names it renders a broken image forever, with nothing to rebuild
    it from. So the safety is structural rather than careful:

    * The claim set comes from `media_claims`, the SAME function the admin
      storage card reads. The card cannot call a file healthy while this calls
      it garbage, because there is one definition and both read it. A new table
      with a relpath column is taught to that function once.
    * Age is checked on every candidate. Renditions are written before the row
      that claims them commits, so an unclaimed file that is seconds old is
      overwhelmingly likely to be one mid-upload, not one abandoned. The grace
      is what makes the walk-then-query race harmless in either order.
    * `days <= 0` means never. An operator who does not trust this can turn it
      off without editing code, which is the honest thing to offer for an
      irreversible nightly delete.
    * Nothing recursive is removed — only regular files it walked, one at a
      time, tolerating one that vanishes underneath it.

    Returns `(files removed, bytes freed)`.
    """
    if days <= 0:
        return 0, 0
    assets, extras = await media_claims(db)
    claimed = claimed_relpaths(assets, extras)
    cutoff = (now - timedelta(days=days)).timestamp()
    return await asyncio.get_event_loop().run_in_executor(
        None, _remove_unclaimed, claimed, cutoff
    )


def _remove_unclaimed(claimed: set[str], cutoff: float) -> tuple[int, int]:
    """The filesystem half of [_sweep_unclaimed_files]. Blocking — via executor.

    Directories are left alone even when they empty out. An empty `2026/06/`
    costs an inode and nothing else, and removing directories during a walk is
    a race with the next upload choosing that exact dated subdirectory.
    """
    root = Config.MEDIA_ROOT
    removed = 0
    freed = 0
    for dirpath, _dirs, filenames in os.walk(root):
        for name in filenames:
            abspath = os.path.join(dirpath, name)
            relpath = os.path.relpath(abspath, root)
            if relpath in claimed:
                continue
            try:
                stat = os.stat(abspath)
                if stat.st_mtime >= cutoff:
                    continue
                os.remove(abspath)
            except OSError:
                # Gone underneath us, or not ours to remove. Either way the next
                # run will see the truth; refusing to proceed would let one bad
                # file stop the sweep for every other.
                continue
            removed += 1
            freed += stat.st_size
    return removed, freed


def _sweep_staged_sources(now: datetime) -> int:
    """Remove staged originals older than the grace period.

    Filesystem-only, deliberately: a staged file whose asset row never committed
    has nothing in the database to find it by, which is the same class of leak
    the storage card exposed in avatars. Age is the only thing that can identify
    it, so age is what this uses.
    """
    root = Config.TRANSCODE_ROOT
    cutoff = (now - timedelta(days=STAGED_SOURCE_DAYS)).timestamp()
    removed = 0
    try:
        names = os.listdir(root)
    except OSError:
        return 0
    for name in names:
        path = os.path.join(root, name)
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
                removed += 1
        except OSError:
            continue
    return removed
