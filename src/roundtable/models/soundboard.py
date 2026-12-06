import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin

# Your own clips, on your own board — nobody else sees them.
PERSONAL = "personal"
# The community's board, curated rather than accumulated.
SHARED = "shared"


class SoundboardClip(Base, CreatedAtMixin):
    """One clip on a board.

    A thin row over a `MediaAsset`: the audio itself, its 30-second cap and its
    validation all belong to the asset (`media/audio.py`), and this only records
    that somebody put it on a board and what to call it.

    **Two boards, one table.** A personal clip and a shared one differ in who may
    see and fire them, not in what they are — and the alternative, two tables,
    would mean every listing, delete and permission check written twice.
    """

    __tablename__ = "soundboard_clips"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Who put it on a board. For a personal clip this is also who may fire it;
    # for a shared one it is a record of who curated it, nothing more.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # CASCADE: deleting the audio deletes the clip. A board entry pointing at
    # nothing would be a button that plays silence.
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(Text, nullable=False)
    board: Mapped[str] = mapped_column(Text, nullable=False, default=PERSONAL)
    # Drag-order within a board. A soundboard is muscle memory — a grid that
    # reshuffles itself is a grid you have to read every time.
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        CheckConstraint("board IN ('personal', 'shared')", name="ck_soundboard_board"),
        # The two listings: one member's own board, and the community's.
        Index("ix_soundboard_owner", "owner_id", "board", "ordinal"),
        Index("ix_soundboard_board", "board", "ordinal"),
    )

    def to_dict(self, url: str | None = None, duration_ms: int | None = None) -> dict:
        return {
            "id": str(self.id),
            "label": self.label,
            "board": self.board,
            "ordinal": self.ordinal,
            # The audio itself, resolved by the caller from the asset. Carried on
            # the clip so a board is one request rather than one per button.
            "url": url,
            "duration_ms": duration_ms,
        }
