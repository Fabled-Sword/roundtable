"""Member-facing service announcements — what the ribbon reads.

Two routes and no more: what is live for me, and put this one away. Everything
about authoring them is the admin surface's business.
"""
from datetime import datetime, timezone

from quart import Blueprint, jsonify
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.models import async_session
from roundtable.models.announcement import IMPORTANCE, Announcement, AnnouncementDismissal

announcements_bp = Blueprint("announcements", __name__, url_prefix="/api/announcements")

# Loudest first, then whichever started most recently. Not by end date: an
# announcement about tonight and one about next month are equally live, and the
# one that arrived last is the news.
_RANK = {name: index for index, name in enumerate(IMPORTANCE)}


@announcements_bp.route("", methods=["GET"])
@require_auth
async def live():
    """The announcements this viewer should see right now.

    Live is decided by the CLOCK, not by a list of recipients — which is the
    whole reason this is not a notification. Nothing was fanned out when the
    announcement was written, so somebody who registered an hour ago gets it on
    the same terms as somebody who has been here a year.
    """
    user_id = current_user_id()
    now = datetime.now(timezone.utc)
    async with async_session() as db:
        dismissed = select(AnnouncementDismissal.announcement_id).where(
            AnnouncementDismissal.user_id == user_id
        )
        rows = (
            await db.execute(
                select(Announcement).where(
                    Announcement.starts_at <= now,
                    Announcement.ends_at > now,
                    Announcement.id.not_in(dismissed),
                )
            )
        ).scalars().all()
    # Sorted here rather than in SQL: the order is by IMPORTANCE's meaning, and
    # a CASE expression would be a second copy of that ordering to keep in step
    # with the tuple.
    rows.sort(key=lambda a: (_RANK.get(a.importance, len(IMPORTANCE)), -a.starts_at.timestamp()))
    return jsonify({"items": [a.to_dict() for a in rows]}), 200


@announcements_bp.route("/<uuid:aid>/dismiss", methods=["POST"])
@require_auth
async def dismiss(aid):
    """Put one away, for this person only.

    Idempotent twice over, because both races are ordinary and neither is worth
    a 500. Dismissing the same ribbon from two tabs is the ON CONFLICT; the
    FOREIGN KEY is the other one — an announcement the operator deleted while it
    was on somebody's screen, whose Dismiss then names a row that is gone.

    Both answer 200. The caller's intent is "stop showing me this", and an
    announcement that no longer exists is already not being shown; a client has
    nothing to do with an error about it succeeding differently than expected.
    """
    user_id = current_user_id()
    async with async_session() as db:
        try:
            await db.execute(
                pg_insert(AnnouncementDismissal)
                .values(announcement_id=aid, user_id=user_id)
                .on_conflict_do_nothing()
            )
            await db.commit()
        except IntegrityError:
            await db.rollback()
    return jsonify({"status": "dismissed"}), 200
