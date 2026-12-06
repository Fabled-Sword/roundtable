import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class UserSession(Base, CreatedAtMixin):
    """One signed-in device.

    The session cookie is still Quart's signed cookie, but it now carries a
    random token whose SHA-256 is this row's `token_hash`; a cookie whose row is
    gone is signed out. That is what makes a session listable and revocable,
    which a signed cookie on its own never is.
    """

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # sha256 hex of the token in the cookie. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    # Moved forward at most every few minutes, not on every request
    # (auth/sessions.py). Also the idle clock: a session unseen for the cookie's
    # lifetime is over, whatever the cookie says.
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # What the devices list names it by. Kept as sent, trimmed; no IP address is
    # stored, on purpose (privacy is the default).
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_user_sessions_user", "user_id"),)
