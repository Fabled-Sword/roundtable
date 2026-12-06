import uuid

from sqlalchemy import Boolean, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class Badge(Base, TimestampMixin):
    """A badge definition. Built-in badges (is_auto=True) are seeded in the
    migration and awarded automatically by the engagement job; admins can also
    create custom badges (is_auto=False) and award them by hand. `key` is a
    stable slug the auto-award rules reference; custom badges get a generated key.
    """

    __tablename__ = "badges"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # An emoji or short glyph rendered as the badge face (v1 — no artwork yet).
    icon: Mapped[str] = mapped_column(Text, nullable=False, server_default="🏅")
    color: Mapped[str] = mapped_column(Text, nullable=False, server_default="#4A5D7E")
    # Grouping for display (e.g. streak | level | resonance | custom).
    category: Mapped[str] = mapped_column(Text, nullable=False, server_default="custom")
    # True = awarded automatically by the job's rules; False = manual admin award.
    is_auto: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # A built-in badge can be one rung of a TRACK — one thing measured over a
    # member's whole time here, with a ladder of tiers (engagement/badges.py).
    # Each tier is its own row so holding, pinning and admin views work on it
    # unchanged; clients collapse a track to the highest tier held. Both null
    # for a one-off badge, which is every custom one.
    track: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    tier: Mapped[int | None] = mapped_column(Integer, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "color": self.color,
            "category": self.category,
            "is_auto": self.is_auto,
            "track": self.track,
            "tier": self.tier,
        }
