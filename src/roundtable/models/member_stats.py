import uuid
from datetime import date

from sqlalchemy import BigInteger, Date, Float, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class MemberStats(Base, TimestampMixin):
    """Per-member engagement stats, recomputed by the engagement job.

    Two axes (see the Pulse + Achievements design): `standing_score` is the
    cumulative, never-decreasing tenure/contribution axis that drives `level`
    (the visible game layer); `pulse_score`/`pulse_norm` is the decaying,
    HIDDEN "in tune right now" axis used only to weight content resonance and a
    couple of earned badges — it is never shown as a number. `taste_points` is
    ACCUMULATED (not recomputed), so the job preserves it across runs.
    """

    __tablename__ = "member_stats"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Cumulative, monotonic (never decreases) → the visible level.
    standing_score: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # Consecutive-active-day streaks.
    current_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    longest_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_active_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Decaying "pulse" — hidden. pulse_norm is the 0..1 engager-weight factor.
    pulse_score: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    pulse_norm: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    # Early-signal credit (engaged content before it resonated) — accumulated.
    taste_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Lifetime counters behind the badge tracks (engagement/badges.py). The
    # recompute job derives these from full history each pass — except
    # `active_days`, which presence bumps once per day it sees you (streaks.py)
    # and the job only ever raises to the days you wrote something, so a
    # member who was here before the counter existed is not starting from 0.
    chat_chars: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    active_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    years_here: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    lifted: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    reactions_given: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Gold stars (posts/gold_stars.py), received on your words and given to
    # others'. Counted whether or not the feature is on; the tracks they feed
    # only show while it is.
    stars_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    stars_given: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Up to 3 badges the member pinned to show next to their name (order = display
    # order). Empty → fall back to their 3 most-recently-earned badges.
    pinned_badge_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"
    )
