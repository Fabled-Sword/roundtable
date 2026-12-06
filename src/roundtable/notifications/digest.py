"""Daily email digest for users with stale unread notifications.

A per-worker scheduler wakes at DIGEST_HOUR (server-local) and runs the digest
under a Postgres advisory lock, so with multiple workers exactly one sends.
Eligibility: digest enabled + email verified + has unread notifications older
than 18h + hasn't been seen in 18h + not already digested in the last 20h.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, text, update

from roundtable.config import Config
from roundtable.email.client import send_digest_email
from roundtable.email.render import digest_item_html
from roundtable.jobs.sweeps import run_and_record
from roundtable.models import async_session
from roundtable.models.notification import Notification
from roundtable.models.scheduled_run import DIGEST, RETENTION
from roundtable.models.user import User
from roundtable.notifications.routes import _links

logger = logging.getLogger("roundtable.notifications.digest")

UNREAD_AGE = timedelta(hours=18)
DIGEST_DEDUPE = timedelta(hours=20)
MAX_ITEMS = 20
# Arbitrary fixed key for the cross-worker advisory lock.
_LOCK_KEY = 84120319

_task: asyncio.Task | None = None


# Kinds nobody did TO you: the engine noticed something about you. They read
# "You earned a new badge" — a "Someone awarded you a badge" line credited a
# person who does not exist.
_ABOUT_YOU = {"achievement", "level_up", "pledge_granted", "pledge_lapsed"}


def _phrase(kind: str) -> str:
    """One line per live notification kind (the emit call sites are the census).
    Reads as "{actor} {phrase}"; the fallback covers a kind added before its
    phrase is."""
    return {
        "mention": "mentioned you",
        "photo_tag": "tagged you in a photo",
        "group_invite": "invited you to a group",
        "group_submitted": "proposed a new group",
        "group_approved": "approved your group",
        "group_join_request": "asked to join your group",
        "group_join_approved": "approved your request to join",
        "handle_request": "requested a handle change",
        "handle_approved": "approved your handle change",
        "handle_rejected": "declined your handle change",
        "report": "filed a report for review",
        "appeal": "appealed their suspension",
        "gold_star": "gave you a gold star",
        # Actorless — these read with "You" as the subject (see _ABOUT_YOU).
        "achievement": "earned a new badge",
        "level_up": "reached a new level",
        "pledge_granted": "gained access through your Patreon pledge",
        "pledge_lapsed": "lost access when your Patreon pledge ended",
    }.get(kind, "sent you a notification")


async def run_digest_once() -> None:
    now = datetime.now(timezone.utc)
    async with async_session() as db:
        got = (await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY})).scalar()
        if not got:
            return  # another worker is handling this run
        try:
            users = (
                await db.execute(
                    select(User).where(
                        User.email_digest_enabled.is_(True),
                        User.email_verified.is_(True),
                        or_(User.last_seen_at.is_(None), User.last_seen_at < now - UNREAD_AGE),
                        or_(User.last_digest_at.is_(None), User.last_digest_at < now - DIGEST_DEDUPE),
                    )
                )
            ).scalars().all()

            base = Config.PUBLIC_BASE_URL.rstrip("/")
            for user in users:
                unread = (
                    await db.execute(
                        select(Notification)
                        .where(
                            Notification.user_id == user.id,
                            Notification.read_at.is_(None),
                            Notification.created_at < now - UNREAD_AGE,
                        )
                        .order_by(Notification.created_at.desc())
                        .limit(MAX_ITEMS)
                    )
                ).scalars().all()
                if not unread:
                    continue

                actor_ids = {n.actor_id for n in unread if n.actor_id is not None}
                actors = {}
                if actor_ids:
                    actors = {
                        u.id: u
                        for u in (await db.execute(select(User).where(User.id.in_(actor_ids)))).scalars().all()
                    }
                links = await _links(db, unread)

                lines_text, lines_html = [], []
                for n in unread:
                    actor = actors.get(n.actor_id)
                    if n.kind in _ABOUT_YOU:
                        who = "You"
                    else:
                        who = actor.display_name if actor else "Someone"
                    url = base + (links.get(n.id) or "/notifications")
                    lines_text.append(f"- {who} {_phrase(n.kind)}: {url}")
                    lines_html.append(digest_item_html(who, _phrase(n.kind), url))

                try:
                    await send_digest_email(
                        user.email, user.display_name, "\n".join(lines_text), "".join(lines_html), base
                    )
                except Exception:
                    logger.exception("digest email failed for %s", user.id)
                    continue
                await db.execute(update(User).where(User.id == user.id).values(last_digest_at=now))
                await db.commit()
        finally:
            await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
            await db.commit()


def _seconds_until_hour(hour: int) -> float:
    now = datetime.now()  # server-local wall clock
    target = now.replace(hour=hour % 24, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def _scheduler() -> None:
    while True:
        await asyncio.sleep(_seconds_until_hour(Config.DIGEST_HOUR))
        # Both sweeps go through run_and_record, which still swallows the
        # exception to keep this loop alive — one bad night must not take every
        # following night with it — and writes the outcome where the admin page
        # reads it, so a retention pass that stops happening is seen.
        #
        # Recorded on SUCCESS too, and that is not bookkeeping for its own sake:
        # this loop cannot report its own death, so a timestamp that stops
        # advancing is the only evidence of it.
        await run_and_record(DIGEST, run_digest_once)

        # Retention rides the same daily wake (its own advisory lock): a second
        # scheduler would be one more loop to keep alive for the same cadence.
        from roundtable.retention import run_retention_once

        await run_and_record(RETENTION, run_retention_once)


async def start_scheduler() -> None:
    global _task
    _task = asyncio.create_task(_scheduler())


async def stop_scheduler() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
