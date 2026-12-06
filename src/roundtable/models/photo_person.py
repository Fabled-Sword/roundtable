"""Who is in a photo — a claim other people can make about you.

Members can name the people in a photo.

**Deliberately not called a tag.** `tags` / `post_tags` already mean the purpose
labels on threads, complete with a chip row and a tag-filtered stream. A second
`tags` concept would collide in the code and, worse, on the same screens.

This is the second way a photo reaches a profile, and unlike the gallery
 it is *someone else* who puts it there. Everything below follows
from that: the row records who made the claim, and the person it is about can
end it permanently.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class PhotoPerson(Base, CreatedAtMixin):
    """One person in one photo, with a tombstone instead of a delete.

    **`removed_at` is not a soft-delete for tidiness — it is the consent
    mechanism.** "In photos" is public on a profile, so the whole consent story
    rests on the remove being real: if the row were hard-deleted, whoever added
    it could add it straight back and "remove" would be a suggestion. The unique
    constraint spans removed rows precisely so a re-add collides with the
    tombstone.

    `added_by` is SET NULL rather than CASCADE: a deleted account must not take
    other people's photo entries with it. Who put you in a photo is worth
    knowing, but the entry stands on its own.
    """

    __tablename__ = "photo_people"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False
    )
    # The person in the photo. CASCADE: when the account goes, so does the claim
    # about them — there is nobody left for it to be about.
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Set when the entry ends. NULL = they are in the photo; non-NULL = they were
    # taken out and cannot be put back.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Who ended it — the person themselves, the photo's owner, or a moderator.
    # Kept because "you removed yourself" and "the owner removed you" are
    # different facts, and the refusal to re-add has to be explicable.
    removed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        # Spans tombstones on purpose: this is what a re-add hits. Enforced in the
        # database rather than by a SELECT-then-INSERT in the route, because two
        # concurrent adds would both pass the check.
        UniqueConstraint("media_asset_id", "user_id", name="uq_photo_person"),
        # The "In photos" bucket: one person's live entries, newest first. Partial
        # because a removed entry is never listed, and the point of the tombstone
        # is that it accumulates.
        Index(
            "ix_photo_people_user",
            "user_id",
            "created_at",
            postgresql_where=text("removed_at IS NULL"),
        ),
        # "Who's in this photo" — one photo's live entries.
        Index(
            "ix_photo_people_asset",
            "media_asset_id",
            postgresql_where=text("removed_at IS NULL"),
        ),
    )
