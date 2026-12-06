import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin, TimestampMixin

GROUP_VISIBILITY = ("public", "private")
# How someone gets in — deliberately independent of whether they can find it.
# `visibility` answers "can I see this group exists"; this answers "and can I
# join it". Two fields, so "listed, but ask first" can be said.
GROUP_JOIN_POLICY = ("open", "request", "invite")
# Review lifecycle. `pending` groups exist but reach nobody — see _can_see.
GROUP_STATUS = ("pending", "active", "rejected")


class Group(Base, TimestampMixin):
    """A circle: a subset of the community with its own feed + linked chat room.

    `visibility` controls who can FIND it (public = in the directory, private =
    hidden); `join_policy` controls who can GET IN (open / request / invite).
    They were one field until 0053, which made "listed, but ask first"
    inexpressible. A group's posts reach its members' main feeds
    by default (each member can mute that per-group via group_members.feed_muted)
    — that membership-and-mute boundary is the group's entire reach. Announcing
    to the whole community (posts.is_announcement) crosses it, so it is gated on
    the moderate_content capability rather than on group ownership, which anyone
    can grant themselves by creating a group.
    """

    __tablename__ = "groups"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The space's own picture, as a media relpath — same shape and same pipeline
    # as a member's avatar (users.avatar_path). NULL = no image chosen, and the
    # rail draws a monogram instead; a space is usable without one, so this is
    # never required to create one.
    avatar_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    visibility: Mapped[str] = mapped_column(Text, nullable=False, default="private")
    # open = anyone who can see it may join; request = the owner answers each
    # ask; invite = only the owner may start. Backfilled in 0053 from visibility
    # so no existing group's behaviour changed.
    join_policy: Mapped[str] = mapped_column(
        Text, nullable=False, default="open", server_default="open"
    )
    # A `pending` group is real but reaches nobody: not in the directory, no
    # feed contribution, its room unlisted. Only its creator and reviewers see
    # it. Everything that existed before 0054 is `active` by definition.
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="active", server_default="active"
    )
    # Why it was turned down, shown to the creator.
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Channels live on the other side now: rooms.group_id (0055). A group holds
    # several, and membership is kept in sync across all of them.

    __table_args__ = (
        CheckConstraint("visibility IN ('public', 'private')", name="ck_groups_visibility"),
        CheckConstraint(
            "join_policy IN ('open', 'request', 'invite')", name="ck_groups_join_policy"
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected')", name="ck_groups_status"
        ),
    )

    def to_dict(
        self,
        *,
        role: str | None = None,
        member_count: int | None = None,
        feed_muted: bool = False,
    ) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "avatar_path": self.avatar_path,
            "visibility": self.visibility,
            "join_policy": self.join_policy,
            "status": self.status,
            # Only ever populated on a rejection, and only its creator is shown
            # the group at all once it's rejected.
            "rejection_reason": self.rejection_reason,
            "created_at": self.created_at.isoformat(),
            # Viewer-relative: their role in the group ("owner"/"member") or None,
            # and whether they've muted this group's posts from their main feed.
            "role": role,
            "is_member": role is not None,
            "feed_muted": feed_muted,
            "member_count": member_count,
        }


class GroupMember(Base, CreatedAtMixin):
    __tablename__ = "group_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, default="member")
    # Per-member opt-out: hide this group's posts from my own main feed. Default
    # off — a member's groups surface in their feed unless they mute one.
    feed_muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("role IN ('owner', 'member')", name="ck_group_members_role"),
        UniqueConstraint("group_id", "user_id", name="uq_group_members_group_user"),
        Index("ix_group_members_group", "group_id"),
        Index("ix_group_members_user", "user_id"),
    )
