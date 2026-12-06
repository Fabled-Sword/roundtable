import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, PrimaryKeyConstraint, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin, TimestampMixin

# Loudest first. Order matters — the ribbon stacks by it, and the admin form
# offers them in this order, so "how bad is this" reads the same in both places.
IMPORTANCE = ("critical", "warning", "info")


class Announcement(Base, TimestampMixin):
    """The operator speaking as the service, for a stretch of time.

    Deliberately NOT a promoted post. Promotion is a MEMBER lifting a member's
    words to a wider audience: it lands in the stream as content, and content is
    true at a moment. A maintenance notice is true for a WINDOW and stops being
    true afterwards, so putting it through the stream would make the operator's
    voice one more thing to scroll past — and leave it there once it was wrong.

    The window is also what makes this reach people who were not here when it was
    written: a new member sees one that started before they joined. A notification fans out to recipients at publish time and
    could only manage that by back-filling every future account. Nothing is
    fanned out here: the query is `now() BETWEEN starts_at AND ends_at`, asked
    fresh by whoever is looking, so somebody registering on Tuesday still gets
    Monday's notice about Thursday.
    """

    __tablename__ = "announcements"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    heading: Mapped[str] = mapped_column(Text, nullable=False)
    # The full text, revealed in place. Plain text rendered whitespace-pre-wrap,
    # the same choice `community_rules.body` made and for the same reason: this
    # is an operator typing a paragraph, not composing a document.
    body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    importance: Mapped[str] = mapped_column(Text, nullable=False, default="info", server_default="info")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Required, and that is a decision. An announcement with no end is a banner
    # somebody will forget to take down, and a permanently lit ribbon teaches a
    # community to stop seeing ribbons — which costs the next one its whole
    # value.
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint("importance IN ('info', 'warning', 'critical')", name="ck_announcements_importance"),
        CheckConstraint("ends_at > starts_at", name="ck_announcements_window"),
        # The member-facing read, on every page load: which are live right now.
        Index("ix_announcements_window", "starts_at", "ends_at"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "heading": self.heading,
            "body": self.body,
            "importance": self.importance,
            "starts_at": self.starts_at.isoformat(),
            "ends_at": self.ends_at.isoformat(),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class AnnouncementDismissal(Base, CreatedAtMixin):
    """One person has put one announcement away.

    A row per pair rather than the watermark `community_rules` uses
    (`users.rules_ack_version < site_settings.rules_version`). That works there
    because there is exactly one rules document; several announcements can be
    live at once, and a single integer cannot say which of them you have read.

    Editing an announcement clears its dismissals — see the admin route. Fixing
    a wrong date would otherwise reach only the people who had not read it yet,
    which is precisely the wrong half of the community.
    """

    __tablename__ = "announcement_dismissals"

    announcement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("announcements.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("announcement_id", "user_id", name="pk_announcement_dismissals"),
        Index("ix_announcement_dismissals_user", "user_id"),
    )
