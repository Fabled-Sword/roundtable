import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

# What a job is waiting to have done to it. Adding one means a handler in
# jobs/queue.py's registry and a widened CHECK in the same migration.
KINDS = ("unfurl", "transcode")
# Which body or asset the job points at. Polymorphic (no FK), like `reactions`
# and `content_scores` — a job whose target has since been deleted is dropped
# by the worker rather than cascading.
TARGET_TYPES = ("post", "message", "media_asset")
PENDING = "pending"
# A job that has failed MAX_ATTEMPTS times. It is NOT deleted, which is the
# whole point of the state existing — see the class docstring.
DEAD = "dead"


class Job(Base, TimestampMixin):
    """One piece of deferred work, and the record of it having failed.

    Written in the same transaction as the content it points at, which is the
    whole point: if the message exists, so does the intent to unfurl it, and a
    worker restart in between can't lose that.

    **A job that gives up leaves its row behind.** Its `last_error` is the one
    record of a failure that has stopped being transient and needs a person to
    look at it, and a log line on a self-hosted box is read by nobody.

    So `state` goes to `dead`. A dead row is inert (the claim query filters on
    `pending`) but readable, and the admin surface reads it. Dead rows are
    swept by `retention.py` on the nightly wake, so the table does not only
    grow.
    """

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    state: Mapped[str] = mapped_column(
        Text, nullable=False, default=PENDING, server_default=PENDING
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # When this job becomes eligible to run. Failure pushes it forward.
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Set while a worker holds the job. A worker that dies leaves it set, so the
    # claim query treats a long-held lock as abandoned and takes it back.
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # When the job gave up. Set with `state = 'dead'` and never cleared: it is
    # what the admin card sorts and ages on. Explicit rather than leaning on
    # `updated_at`, whose `onupdate` is Python-side and would not fire for the
    # raw UPDATE the worker issues.
    died_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('unfurl', 'transcode')", name="ck_jobs_kind"
        ),
        CheckConstraint(
            "target_type IN ('post', 'message', 'media_asset')", name="ck_jobs_target_type"
        ),
        CheckConstraint("state IN ('pending', 'dead')", name="ck_jobs_state"),
        # One job per kind per target. An edit resets the existing unfurl pass
        # rather than queueing a second one over the same content — and does not
        # collide with a transcode of an image in that same message.
        UniqueConstraint("kind", "target_type", "target_id", name="uq_jobs_target"),
        # The claim query: due pending work of one kind, oldest first.
        Index("ix_jobs_due", "state", "kind", "run_after"),
        # The admin card: what died, most recent first.
        Index("ix_jobs_dead", "died_at"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "kind": self.kind,
            "target_type": self.target_type,
            "target_id": str(self.target_id),
            "attempts": self.attempts,
            "died_at": self.died_at.isoformat() if self.died_at else None,
            "last_error": self.last_error,
        }
