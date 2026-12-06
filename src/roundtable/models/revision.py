import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class ContentRevision(Base, CreatedAtMixin):
    """A past version of a content item's body, snapshotted just before an edit
    overwrote it. Polymorphic target (post | comment | message),
    no FK — integrity enforced at the application layer like reactions/mentions.
    created_at = when this version was superseded."""

    __tablename__ = "content_revisions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    body_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    body_html: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "target_type IN ('post', 'message')",
            name="ck_content_revisions_target_type",
        ),
        Index("ix_content_revisions_target", "target_type", "target_id"),
    )
