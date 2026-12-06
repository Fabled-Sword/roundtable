import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class Block(Base, CreatedAtMixin):
    """One member has decided not to hear from another.

    **Directional, and only one direction.** `blocker` stops seeing `blocked`;
    `blocked` sees no change at all. That asymmetry is the whole design and it
    follows from a constraint rather than a preference: a block is meant to be
    invisible to its subject, and a two-way block announces itself the moment
    their own messages stop appearing for someone.

    It is not a moderation tool. It does not remove anyone from a room, it is
    never shown to the blocked member, and moderators see the community exactly
    as they did before — a personal filter and a community sanction are
    different sizes of response, and conflating them is how the smaller one
    stops being usable.
    """

    __tablename__ = "blocks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    blocker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        # Blocking yourself is the one input that would quietly hide your own
        # messages from you, so it is refused by the database as well as the
        # route — this is cheap, and a bug that only manifests as "my messages
        # vanished" is expensive to trace.
        CheckConstraint("blocker_id <> blocked_id", name="ck_blocks_not_self"),
        UniqueConstraint("blocker_id", "blocked_id", name="uq_blocks_pair"),
        # The hot read by a long way: "who has this viewer blocked", asked once
        # per request that renders anyone else's content.
        Index("ix_blocks_blocker", "blocker_id"),
    )
