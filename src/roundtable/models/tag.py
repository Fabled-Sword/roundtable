import uuid

from sqlalchemy import ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class Tag(Base, CreatedAtMixin):
    """A hashtag-style label. Freeform — any member mints one just by using it;
    the stored `label` is normalized (trimmed, whitespace-collapsed, lowercased)
    so 'Music' / '#music' map to one row. Autocomplete + trending read here."""

    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    label: Mapped[str] = mapped_column(Text, nullable=False, unique=True)


class PostTag(Base, CreatedAtMixin):
    """Post ↔ tag link. `created_at` = when the tag was applied, which is what
    drives trending-by-recency (re-tagging an old post counts as fresh use)."""

    __tablename__ = "post_tags"

    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )

    __table_args__ = (
        Index("ix_post_tags_tag", "tag_id"),
        # Trending window scan: recent applications, newest first.
        Index("ix_post_tags_created", "created_at"),
    )
