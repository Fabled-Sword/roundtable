import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, Index, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class ContentScore(Base, TimestampMixin):
    """Per-content resonance aggregate, recomputed by the engagement job.

    `hot_score` is a decaying, reactor-weighted sum of the engagement a piece of
    content received — used ONLY to surface what's resonating. It is an internal
    signal, never shown as a number and never a ranking of people. Polymorphic
    target like `reactions` (no FK).

    Two target types, deliberately sharing one table and one currency: a `post`
    and a `chat_burst` are the same object at different temperatures,
    so both earn resonance through the same pulse-weighted math. What differs is
    only how fast it fades — a pebble stays interesting for weeks, a chat burst
    for about a day — which is a per-type HALF-LIFE, not a per-type formula.
    """

    __tablename__ = "content_scores"

    target_type: Mapped[str] = mapped_column(Text, primary_key=True)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    hot_score: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    # One-time guard: once a post has resonated and credited its early engagers,
    # don't re-credit on later runs (taste_points is accumulated, not recomputed).
    tasted_done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    last_engaged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "target_type IN ('post', 'chat_burst')", name="ck_content_scores_target_type"
        ),
        # "What's resonating right now" — for either target type.
        Index("ix_content_scores_hot", "hot_score"),
    )
