"""Pending agreements to join a group, in both directions.

An invitation and a join request are the same fact — *(group, person) have not
yet agreed* — differing only in who spoke first. They are separate tables rather
than one with a direction flag because the answer differs: an invitation is
answered by the invitee, a request by the owner, and collapsing them would make
every read ask "which kind is this" before it could ask anything useful.

Neither is a membership. That is the whole point: a `group_members` row means
reach — the group's posts land in that person's main feed and they are in its
chat room — so the pre-consent state must live somewhere a membership query
cannot see it. See 0053 for why this beats a `status` column.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base

MESSAGE_MAX = 500


class GroupInvitation(Base):
    """An owner asking someone to join. Answered by the invitee."""

    __tablename__ = "group_invitations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Kept rather than derived from the group's owner: ownership can change
    # between the invitation and the answer, and "who asked me" shouldn't.
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="uq_group_invitations_group_user"),
        Index("ix_group_invitations_user", "user_id"),
        Index("ix_group_invitations_group", "group_id"),
    )


class GroupJoinRequest(Base):
    """Someone asking to be let in. Answered by the owner.

    Only reachable when the group's `join_policy` is `request` — under `open`
    they would simply join, and under `invite` the owner starts the conversation.
    """

    __tablename__ = "group_join_requests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Same person as user_id in practice; kept for symmetry with invitations and
    # so a future "X vouched for Y" path has somewhere to land.
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="uq_group_join_requests_group_user"),
        Index("ix_group_join_requests_user", "user_id"),
        Index("ix_group_join_requests_group", "group_id"),
    )
