"""Who a post is allowed to reach.

Two questions, two predicates, one file — because they are one rule seen from
two sides and keeping them apart is how they drift:

  • `pushable_to` — may this be put in front of someone UNASKED (the main feed,
    highlights, recaps). Membership minus mute.
  • `readable_by` — may they read it AT ALL, having gone looking (a permalink, a
    search result, a group's own stream). Membership, mute irrelevant.

Promoted material reaches you only through membership, and that is only as
good as the predicates that enforce it, so there are exactly these two: if one is
ever wrong, it is wrong everywhere at once rather than right in the feed and
forgotten in the surface someone added last.
"""
from sqlalchemy import and_, or_, select

from roundtable.conversations.service import can_read_room
from roundtable.models.group import Group, GroupMember
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion


def pushable_to(user_id):
    """SQL predicate for posts that may be put in front of `user_id` unbidden.

    Three arms:
      • community posts (no group) — the commons, everyone's by default;
      • posts from groups they joined, minus the ones whose feed they muted;
      • announcements from an ACTIVE group — the one thing allowed past BOTH
        membership and mute. That arm is safe only because setting
        `is_announcement` requires the `moderate_content` capability
        (promotions/routes.py::create_promotion). If that gate ever loosens, this
        becomes an open broadcast channel.

    This is deliberately NOT the access check — `readable_by` is. It answers the
    narrower question: what may be pushed AT someone.
    """
    active_groups = select(Group.id).where(Group.status == "active")
    my_feed_groups = select(GroupMember.group_id).where(
        GroupMember.user_id == user_id, GroupMember.feed_muted.is_(False)
    )
    return or_(
        Post.group_id.is_(None),
        Post.group_id.in_(my_feed_groups),
        # Both group arms require an ACTIVE group. A proposal awaiting review
        # must reach nobody, and the announcement arm is the one that would
        # otherwise let it reach everyone: it carries no membership qualifier
        # by design, so without this a `moderate_content` holder whose own
        # group is still pending could broadcast out of it.
        and_(Post.is_announcement.is_(True), Post.group_id.in_(active_groups)),
    )


def readable_by(user_id):
    """SQL predicate for posts `user_id` may read at all — the visibility
    boundary, for surfaces someone reaches by going looking.

    A post IS a promotion of a channel's conversation, so its
    audience is that channel's space: a community channel reaches the community,
    and a group's channel reaches THAT GROUP'S MEMBERS.

    `visibility` decides who can find a group exists; it has never decided who
    may read what was said inside it, and treating public as world-readable made
    a public group's transcripts legible to anyone who could type a URL. Joining
    by consent means the conversation is behind the joining.

    Differs from `pushable_to` in exactly one way: it does NOT subtract muted
    groups. Muting a group's feed says "stop pushing this at me", not "hide it
    from search and from links I follow".
    """
    active_groups = select(Group.id).where(Group.status == "active")
    my_groups = select(GroupMember.group_id).where(GroupMember.user_id == user_id)
    return or_(
        Post.group_id.is_(None),
        Post.group_id.in_(my_groups),
        # Same moderator-gated exception, and same reason for requiring an
        # active group: an announcement is the deliberate way OUT of a group's
        # audience, and it stays reachable to the community it was announced to.
        and_(Post.is_announcement.is_(True), Post.group_id.in_(active_groups)),
    )


async def can_read_post(db, post: Post, user_id) -> bool:
    """Row-level `readable_by`, for reading one post by id.

    Same three arms, asked of a row already in hand rather than compiled into a
    query. A caller that gets False should answer 404, not 403: a permalink that
    distinguishes "not yours" from "not there" tells a stranger which private
    groups have something worth reading.
    """
    if post.group_id is None:
        return True
    if user_id is None:
        return False
    member = await db.scalar(
        select(GroupMember.id).where(
            GroupMember.group_id == post.group_id, GroupMember.user_id == user_id
        )
    )
    if member is not None:
        return True
    if not post.is_announcement:
        return False
    group = await db.get(Group, post.group_id)
    return group is not None and group.status == "active"


async def can_read_target(db, target_type: str, target, user_id) -> bool:
    """The read rule for a polymorphic (post | message) target.

    Several features address content by (target_type, target_id) rather than by
    route — reactions, edit history — and each of them needs the same answer:
    the audience of the thing itself, not the fact that you can name its id. A
    group's post reaches that group's members, a room's message reaches the
    people in the room.

    Lives here rather than beside either caller because the second copy is where
    the two drift apart, and this is the module that already answers "who can
    see this". A caller that gets False should answer 404 — see can_read_post
    on why not 403.
    """
    if target_type == "post":
        return await can_read_post(db, target, user_id)
    return await can_read_room(db, target.room_id, user_id)


async def can_react_to(db, target_type: str, target, user_id) -> bool:
    """Wider than can_read_target by exactly one case: a promoted anchor.

    A promotion is the deliberate way a channel's conversation reaches people
    who are not in that channel, and the card it becomes shows the anchor's
    reactions and offers the buttons to everyone the POST reaches — the stream
    even ranks a card partly on those reactions (anchor_weight_reaction). So
    reacting there has to be allowed, or the card carries a row of buttons that
    silently do nothing for exactly the audience promotion exists to serve.

    Reading a message's edit HISTORY stays on the narrower rule: being shown a
    message in a card is not standing to read every draft of it.
    """
    if target_type == "post":
        return await can_read_post(db, target, user_id)
    if await can_read_room(db, target.room_id, user_id):
        return True
    anchored = await db.scalar(
        select(Post.id)
        .join(PostPromotion, PostPromotion.post_id == Post.id)
        .where(
            PostPromotion.anchor_message_id == target.id,
            Post.deleted_at.is_(None),
            readable_by(user_id),
        )
        .limit(1)
    )
    return anchored is not None
