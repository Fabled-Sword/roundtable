import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class ChatBurst(Base, TimestampMixin):
    """A lively stretch of a room's conversation, found by the engagement job.

    The machine half of a promotion: a stretch the engine thinks is worth
    naming. Acting on one opens the promote dialog with the same stretch
    suggested, found by the same tested math in `conversations/session.py`; the
    promotion then holds the messages the person chose.

    Rows exist so a conversation slice has a UUID: `content_scores.target_id`
    needs one, and the ranked "what you missed" read needs to sort thousands of
    slices without re-walking every room's history. Counts and `liveliness` are
    caches of that walk, refreshed on each job pass.
    """

    __tablename__ = "chat_bursts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # NULL while the conversation is still going. A gap that has happened never
    # un-happens, so this is permanent once written.
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The message that best represents the stretch: the card's headline quote,
    # and the pivot handed to the promote dialog when someone acts on it.
    anchor_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    participants: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # session_score() — breadth of participation over raw volume.
    liveliness: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")

    __table_args__ = (
        # A session's START is what stays fixed as it grows, so it is the stable
        # key for re-recognising a burst across job passes.
        UniqueConstraint("room_id", "started_at", name="uq_chat_bursts_slice"),
        Index("ix_chat_bursts_room_started", "room_id", "started_at"),
    )
