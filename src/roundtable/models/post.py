import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

# body_search is a STORED generated tsvector. We strip HTML tags before indexing
# so the vector covers visible prose, not markup (searching "div" must not match
# every post). The expression has to be immutable for a generated column: the
# 2-arg to_tsvector('english', ...) form pins the regconfig, and regexp_replace
# is immutable — together they satisfy Postgres' generated-column constraint.
BODY_SEARCH_EXPR = "to_tsvector('english', regexp_replace(coalesce(body_html, ''), '<[^>]+>', ' ', 'g'))"


class Post(Base, TimestampMixin):
    __tablename__ = "posts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # RESTRICT: authorship is load-bearing for the feed; deleting a user who
    # still has posts must fail loudly rather than silently erase content. Posts
    # are removed via soft-delete (deleted_at), not by deleting the author.
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # Audience: NULL = community post (main feed); else the group it was posted
    # into. A normal group post reaches its members' main feeds (unless muted);
    # an announcement (is_announcement) reaches the whole community's feed.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Owner-posted broadcast: surfaces this group post to the entire community's
    # main feed, not just the group's members. Only meaningful when group_id set.
    is_announcement: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # A promotion carries no comment tree of its own — replying to it writes back
    # into the source room — so this also gates the comment endpoints.
    body_json: Mapped[dict] = mapped_column(JSONB, nullable=False)  # canonical TipTap doc
    body_html: Mapped[str] = mapped_column(Text, nullable=False)  # sanitized, regenerable from body_json
    body_search: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed(BODY_SEARCH_EXPR, persisted=True), nullable=True
    )
    # Bump field: comment inserts set this to NOW() so active threads rise to the
    # top of the feed. Reactions deliberately do NOT bump.
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Set only when the body is edited AFTER the no-questions grace window, so it
    # drives the "edited" marker independently of updated_at (which bumps on any
    # row write, including comment-bump).
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Who removed it (author on self-delete, moderator otherwise) — for review.
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


