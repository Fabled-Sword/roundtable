import uuid

from sqlalchemy import ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class PostPromotion(Base, CreatedAtMixin):
    """The room a post was promoted from — every post is a promoted conversation.

    The messages it holds are listed in `post_promotion_messages`, chosen by the
    person promoting and fixed from then on: what was said later in the room is
    not part of the post. The messages themselves are read live from `messages`
    at render time, so an edit or a deletion in the room shows on the post.
    """

    __tablename__ = "post_promotions"

    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The message that best represents the conversation: the card's headline
    # quote, the seed for the title, and the target for reactions made from the
    # stream. Always one of the promoted messages.
    anchor_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )


class PromotedMessage(Base):
    """One message a promotion holds. A set, not a range: the promoter may leave
    out the aside in the middle of an exchange, or add the message from an hour
    earlier that it answers."""

    __tablename__ = "post_promotion_messages"

    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )

    __table_args__ = (
        # The channel asks "which posts hold this message?" for every page of
        # messages it shows, so the reverse lookup needs its own index.
        Index("ix_post_promotion_messages_message", "message_id"),
    )
