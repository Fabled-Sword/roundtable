import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class PushSubscription(Base, CreatedAtMixin):
    __tablename__ = "push_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # webpush = browser VAPID subscription; fcm = mobile device token.
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    # webpush: the subscription endpoint URL; fcm: the device token.
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    # VAPID Web Push key material (NULL for fcm).
    p256dh: Mapped[str | None] = mapped_column(Text, nullable=True)
    auth_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("channel IN ('webpush', 'fcm')", name="ck_push_channel"),
        # Re-registering the same endpoint upserts rather than duplicating.
        UniqueConstraint("user_id", "endpoint", name="uq_push_user_endpoint"),
        Index("ix_push_user", "user_id"),
    )
