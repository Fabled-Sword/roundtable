import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

# A handle is a unique public identifier, so a member can't change it freely —
# they file a request that an admin approves/rejects. No cooldown; the approval
# step is the abuse gate.
HANDLE_REQUEST_STATUSES = ("pending", "approved", "rejected", "cancelled")


class HandleChangeRequest(Base, TimestampMixin):
    __tablename__ = "handle_change_requests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # The handle the member wants — already normalized (lower-cased, validated)
    # at request time; re-checked for availability at approval.
    requested_handle: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    # Optional member-supplied reason ("typo in my handle"), shown to the admin.
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Optional admin reason, surfaced to the member on rejection.
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_handle_requests_status",
        ),
        # At most one open request per user — a re-submission edits the open one.
        Index(
            "uq_handle_requests_one_pending",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    def to_dict(self, *, requester: dict | None = None) -> dict:
        out = {
            "id": str(self.id),
            "user_id": str(self.user_id),
            "requested_handle": self.requested_handle,
            "status": self.status,
            "note": self.note,
            "decision_note": self.decision_note,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "created_at": self.created_at.isoformat(),
        }
        if requester is not None:
            out["requester"] = requester
        return out
