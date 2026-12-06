"""Highlights — a trusted human putting a post into the review surface.

The engagement job finds bursts on its own; that is the surface's organic half.
This is the deliberate half. There is no third way in, and that is the feature:
a member cannot elevate their own material, so moderators never end up tearing
down things people promoted at themselves.

Two properties do the real work, and neither is the permission check:

* **Reach.** A highlight is visible exactly where its post already is — the
  shared `pushable_to` predicate, membership minus mute. Group ownership is
  self-appointable (anyone may create a group), so it confers no reach beyond
  the group; highlighting into a group nobody joined reaches nobody.
* **Expiry.** Highlights lapse on a clock rather than waiting to be revoked, so
  the surface cleans itself and a bad call costs a week at worst.

Promoted material reaches people only through spaces they are in.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from roundtable.auth.capabilities import has_capability
from roundtable.models.group import GroupMember
from roundtable.models.post import Post
from roundtable.models.post_highlight import PostHighlight
from roundtable.models.user import User
from roundtable.posts.audience import pushable_to

REASON_MAX = 200


async def can_highlight(db, user_id, post: Post) -> bool:
    """May `user_id` vouch for this post?

    The answer follows the post's audience rather than a role list, which is why
    it needs no capability of its own:

    * a GROUP post — that group's owner, because the reach stops at people who
      chose to join them, or a `moderate_content` holder;
    * a COMMUNITY post — `moderate_content` only. A community post reaches
      everyone, and no one "owns" the commons, so there is no owner-shaped
      answer here; it takes someone trusted with the whole instance.
    """
    if user_id is None:
        return False
    if await has_capability(db, user_id, "moderate_content"):
        return True
    if post.group_id is None:
        return False
    role = await db.scalar(
        select(GroupMember.role).where(
            GroupMember.group_id == post.group_id, GroupMember.user_id == user_id
        )
    )
    return role == "owner"


async def active_for_post(db, post_id: uuid.UUID, now: datetime) -> PostHighlight | None:
    """The post's live highlight, if it has one that hasn't lapsed."""
    return await db.scalar(
        select(PostHighlight).where(
            PostHighlight.post_id == post_id, PostHighlight.expires_at > now
        )
    )


async def active_count(db, now: datetime) -> int:
    """How many highlights are currently up, instance-wide.

    Counted across the whole instance rather than per-group on purpose: the cap
    exists to protect the review surface, and a viewer's surface is fed by every
    area they belong to. A per-group cap would let N groups stack N × the limit
    in front of someone who belongs to all of them.
    """
    return int(
        await db.scalar(
            select(func.count(PostHighlight.id)).where(PostHighlight.expires_at > now)
        )
        or 0
    )


def highlight(
    db, post: Post, user_id: uuid.UUID, reason: str | None, cfg, now: datetime
) -> PostHighlight:
    """Create the highlight. Caller has already checked the gate and the cap."""
    row = PostHighlight(
        post_id=post.id,
        highlighted_by=user_id,
        reason=(reason or "").strip()[:REASON_MAX] or None,
        expires_at=now + timedelta(days=cfg.highlight_lifetime_days),
    )
    db.add(row)
    return row


async def visible_highlights(db, viewer_id: uuid.UUID, now: datetime, limit: int) -> list:
    """Live highlights this viewer may be shown, newest first.

    Scoped by the SAME predicate the main feed uses, so a highlight can never
    reach further than an ordinary post from the same place would. Soft-deleted
    posts drop out here rather than needing the highlight to be revoked too.
    """
    return (
        await db.execute(
            select(PostHighlight, Post, User)
            .join(Post, Post.id == PostHighlight.post_id)
            .outerjoin(User, User.id == PostHighlight.highlighted_by)
            .where(
                PostHighlight.expires_at > now,
                Post.deleted_at.is_(None),
                pushable_to(viewer_id),
            )
            .order_by(PostHighlight.created_at.desc())
            .limit(limit)
        )
    ).all()


def serialize(row: PostHighlight, by: User | None, post: dict) -> dict:
    """Card payload. `post` is the already-serialized post it points at.

    Attribution rides along verbatim — a surface that can't say who put
    something in front of you, and why, is the thing people distrust about
    feeds, and it is also what makes a bad call cheap to trace.
    """
    return {
        "id": str(row.id),
        "post": post,
        "reason": row.reason,
        "created_at": row.created_at.isoformat(),
        "expires_at": row.expires_at.isoformat(),
        # Null when the account is gone — the card falls back to "a moderator"
        # rather than dropping the highlight along with the person.
        "highlighted_by": by.to_public_dict() if by is not None else None,
    }


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
