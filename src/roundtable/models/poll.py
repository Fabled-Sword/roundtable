import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base

# A poll is attached one-to-one to a chat MESSAGE and inherits that room's
# audience. A post is a promoted message, so a poll is always asked in a channel.
# Votes are counted only; who-voted-for-what is not exposed.


class Poll(Base):
    __tablename__ = "polls"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    multiple_choice: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Optional auto-close time; closed_at = a manual close by the author. A poll is
    # "closed" if either is in effect.
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The calendar event this poll produced, once someone promoted the winning
    # option. Its presence is what makes promotion idempotent (one event per
    # poll) and lets the card link to the outcome. SET NULL on event delete:
    # removing the event doesn't remove the poll that decided it, it just makes
    # the poll promotable again.
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("message_id", name="uq_polls_message"),)


class PollOption(Base):
    __tablename__ = "poll_options"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    poll_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("polls.id", ondelete="CASCADE"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Set only on a SCHEDULING poll — one whose options are candidate dates
    # rather than freeform choices. A poll IS a scheduling poll exactly when its
    # options carry this, which is why there's no separate kind column to keep
    # in sync; the create path enforces all-or-nothing.
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Mirrors events.all_day: an all-day option is a timezone-free calendar date
    # (stored at UTC midnight), a timed one is an instant.
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (Index("ix_poll_options_poll", "poll_id"),)


class PollVote(Base):
    __tablename__ = "poll_votes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    poll_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("polls.id", ondelete="CASCADE"), nullable=False
    )
    option_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("poll_options.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("option_id", "user_id", name="uq_poll_votes_option_user"),
        Index("ix_poll_votes_poll", "poll_id"),
        Index("ix_poll_votes_poll_user", "poll_id", "user_id"),
    )
