import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class LinkUnwrapCache(Base, CreatedAtMixin):
    """Cached result of unwrapping a pasted URL — the load-bearing pebbling step.

    Success rows live 30 days; failure rows (failed=True) live 1h. The TTL split
    is enforced in the resolve handler against fetched_at, not in the schema.
    """

    __tablename__ = "link_unwrap_cache"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Lookup key — the exact URL the user pasted, before ClearURLs cleaning.
    original_url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    cleaned_url: Mapped[str | None] = mapped_column(Text, nullable=True)  # tracking params stripped
    oembed_provider: Mapped[str | None] = mapped_column(Text, nullable=True)
    embed_html: Mapped[str | None] = mapped_column(Text, nullable=True)  # click-to-load iframe markup
    og_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    og_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    og_image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    og_site_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)  # EXIF-stripped local copy
    # Source og:image pixel size (pre-resize), used to pick the hero (big image on
    # top) vs compact (side thumbnail) card layout. Null for links cached before
    # this was captured → they fall back to compact.
    og_image_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    og_image_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # True when the unwrap failed; the row exists only to suppress retries for 1h.
    failed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Refresh sweep finds rows past their TTL by fetched_at.
    __table_args__ = (Index("ix_link_cache_fetched", "fetched_at"),)
