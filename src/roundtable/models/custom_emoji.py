import uuid

from sqlalchemy import Boolean, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class CustomEmoji(Base, CreatedAtMixin):
    """An admin-added reaction emoji. Used in reactions as the token
    ``:shortcode:`` (the reactions table keeps storing a plain string), resolved
    to its image by the client-side registry."""

    __tablename__ = "custom_emoji"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    shortcode: Mapped[str] = mapped_column(Text, unique=True, nullable=False)  # bare, e.g. "partyblob"
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_path: Mapped[str] = mapped_column(Text, nullable=False)  # relpath under media (animated WebP)
    animated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "shortcode": self.shortcode,
            "name": self.name or self.shortcode,
            "url": f"/media/{self.image_path}",
            "animated": self.animated,
        }
