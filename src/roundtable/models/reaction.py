import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class Reaction(Base, CreatedAtMixin):
    __tablename__ = "reactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Polymorphic target (post | comment | message); no FK because target_id
    # spans several tables. Integrity is enforced at the app layer.
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    emoji: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "target_type IN ('post', 'message')",
            name="ck_reactions_target_type",
        ),
        # One row per (target, user, emoji) — clicking the same emoji toggles it.
        UniqueConstraint(
            "target_type", "target_id", "user_id", "emoji", name="uq_reactions_unique"
        ),
        # Summary load ("reactions on this post, + did you react").
        Index("ix_reactions_target", "target_type", "target_id"),
    )
