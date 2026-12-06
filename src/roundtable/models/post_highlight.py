import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base


class PostHighlight(Base):
    """A person vouching for a post, putting it in the review surface.

    The counterpart to `ChatBurst`. A burst is the engine saying "this looked
    lively"; a highlight is a human with responsibility for a corner of the
    community saying "this is worth your time." Between them they are the only
    two ways into the review surface — there is no path a member can take to
    elevate their own material, which is what keeps the surface worth reading.

    Abuse is bounded by reach rather than by the permission check. A highlight
    is visible exactly where its post already is (`posts/audience.py`), so
    highlighting into a group nobody joined reaches nobody. Promoted material reaches people only through spaces they are in.
    """

    __tablename__ = "post_highlights"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
    )
    # Nullable: attribution degrades to "a moderator" if the account is deleted,
    # rather than the highlight disappearing along with them.
    highlighted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # NOT NULL by design — see 0052. Expiry is what stops a highlight from
    # becoming a chore someone has to remember to undo.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("post_id", name="uq_post_highlights_post"),
        Index("ix_post_highlights_expires", "expires_at"),
    )
