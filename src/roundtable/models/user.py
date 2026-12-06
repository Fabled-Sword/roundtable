import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import CITEXT, UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(CITEXT, unique=True, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    # Public account handle (the @name used for mentions + profile URLs). Unique,
    # immutable-ish; derived from the display name at signup, user-chooseable.
    handle: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    avatar_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Short, user-settable "current thought / activity" shown on the member rail
    # and profile. API-capped length; nullable = no status set.
    status_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Activity marker (touched on GET /me) — feeds digest eligibility ("hasn't
    # logged in"). last_digest_at de-dupes the daily send. Both NULL until used.
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_digest_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email_digest_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    web_push_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Moderation: is_admin gates the admin/moderation surface; suspended_at NULL
    # means active, a timestamp means locked out (blocked from login + all writes).
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # NULL while suspended = indefinite; else the auto-lift time. reason + by give
    # the suspended user an explanation and moderators an audit trail.
    suspended_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suspension_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    suspended_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # The report this suspension answers, when it answers one.
    #
    # Nullable on purpose. The ask was that a suspension
    # be a response to a report — but stated as "those without reason would be
    # obvious", which is an audit property that works by being LEGIBLE rather
    # than by being refused. Some suspensions genuinely have no report behind
    # them (a spambot flood, something a moderator watched happen), and a hard
    # requirement would only make moderators file reports against themselves in
    # order to act. So an uncited suspension stays possible, and every surface
    # that shows one says it is uncited.
    #
    # SET NULL rather than CASCADE: losing the report must not take the
    # suspension with it.
    suspension_report_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="SET NULL"), nullable=True
    )
    # Highest community-rules version this user has acknowledged; the on-change
    # banner shows while this trails the site-level rules_version.
    rules_ack_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Highest version of the welcome disclosure this member has seen. Same shape
    # as the rules ack above and deliberately so — but compared against a
    # CONSTANT IN CODE (`content/welcome.py`) rather than a settings row,
    # because what that page describes is what the software does, not what an
    # operator has decided.
    welcome_ack_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    __table_args__ = (Index("ix_users_email", "email"),)

    def to_public_dict(self) -> dict:
        return {
            "id": str(self.id),
            "display_name": self.display_name,
            "handle": self.handle,
            "avatar_path": self.avatar_path,
            "bio": self.bio,
            "status_text": self.status_text,
            "created_at": self.created_at.isoformat(),
        }

    def to_self_dict(self) -> dict:
        return {
            **self.to_public_dict(),
            "email": self.email,
            "email_verified": self.email_verified,
            "email_digest_enabled": self.email_digest_enabled,
            "web_push_enabled": self.web_push_enabled,
            # Frontend uses this to show the Admin nav + inline moderation actions.
            "is_admin": self.is_admin,
        }

    def to_admin_dict(self) -> dict:
        # The admin user-management console needs email + moderation state that the
        # public view deliberately omits.
        return {
            **self.to_public_dict(),
            "email": self.email,
            "email_verified": self.email_verified,
            "is_admin": self.is_admin,
            "suspended_at": self.suspended_at.isoformat() if self.suspended_at else None,
            "suspended_until": self.suspended_until.isoformat() if self.suspended_until else None,
            "suspension_reason": self.suspension_reason,
            "suspension_report_id": (
                str(self.suspension_report_id) if self.suspension_report_id else None
            ),
        }
