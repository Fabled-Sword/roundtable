import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

REPORT_CATEGORIES = ("spam", "harassment", "inappropriate", "misinformation", "other")
# "withdrawn" is the reporter's own act, not a moderator verdict: it takes the
# report out of the queue without claiming the content was fine.
REPORT_STATUSES = ("open", "resolved", "dismissed", "withdrawn")


class Report(Base, TimestampMixin):
    """A member-filed flag on a content item, reviewed by moderators. Polymorphic
    target (post | comment | message), no FK."""

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Optional community rule the reporter cited. SET NULL: deleting the rule
    # leaves the report intact.
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("community_rules.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "target_type IN ('post', 'message')",
            name="ck_reports_target_type",
        ),
        CheckConstraint(
            "category IN ('spam', 'harassment', 'inappropriate', 'misinformation', 'other')",
            name="ck_reports_category",
        ),
        CheckConstraint(
            "status IN ('open', 'resolved', 'dismissed', 'withdrawn')",
            name="ck_reports_status",
        ),
        Index("ix_reports_status", "status"),
        Index("ix_reports_target", "target_type", "target_id"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "target_type": self.target_type,
            "target_id": str(self.target_id),
            "reporter_id": str(self.reporter_id),
            "category": self.category,
            "note": self.note,
            "status": self.status,
            "resolved_by_id": str(self.resolved_by_id) if self.resolved_by_id else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "rule_id": str(self.rule_id) if self.rule_id else None,
            "created_at": self.created_at.isoformat(),
        }
