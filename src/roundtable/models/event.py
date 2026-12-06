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
from roundtable.models.base import TimestampMixin

RSVP_RESPONSES = ("going", "maybe", "declined")


class Event(Base, TimestampMixin):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(Text, nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # RFC 5545 RRULE, the subset events/recurrence.py reads; NULL = one-off.
    recurrence: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Audience: NULL = community event; else the group it belongs to.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        Index("ix_events_group", "group_id"),
        Index("ix_events_starts", "starts_at"),
    )

    def to_dict(self, *, rsvp_counts: dict | None = None, my_response: str | None = None) -> dict:
        from roundtable.events.recurrence import summarize

        return {
            "id": str(self.id),
            "title": self.title,
            "description": self.description,
            "location": self.location,
            "starts_at": self.starts_at.isoformat(),
            "ends_at": self.ends_at.isoformat() if self.ends_at else None,
            "all_day": self.all_day,
            "recurrence": self.recurrence,
            "recurrence_summary": summarize(self.recurrence),
            # Set by the list endpoint when this dict represents one expanded
            # occurrence of a recurring series; None for one-off events.
            "occurrence_start": None,
            "group_id": str(self.group_id) if self.group_id else None,
            "created_at": self.created_at.isoformat(),
            "rsvp_counts": rsvp_counts or {"going": 0, "maybe": 0, "declined": 0},
            "my_response": my_response,
        }


class EventRsvp(Base, TimestampMixin):
    __tablename__ = "event_rsvps"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    response: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint("response IN ('going', 'maybe', 'declined')", name="ck_event_rsvps_response"),
        UniqueConstraint("event_id", "user_id", name="uq_event_rsvps_event_user"),
        Index("ix_event_rsvps_event", "event_id"),
    )
