import uuid

from sqlalchemy import Boolean, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class CommunityRule(Base, TimestampMixin):
    """An admin-curated community rule. Members read the ordered list anytime;
    `highlighted` ones also surface in the right rail. Plain-text body (rendered
    whitespace-pre-wrap) for v1 — rich text deferred. Named community_rules to
    avoid clashing with the wider 'rule' vocabulary."""

    __tablename__ = "community_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    # Manual display order (admin-arranged via ▲▼).
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # When true, the rule's title shows in the member-rail "Community rules" block.
    highlighted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "title": self.title,
            "body": self.body,
            "position": self.position,
            "highlighted": self.highlighted,
            "created_at": self.created_at.isoformat(),
        }
