"""Calendar events + RSVPs (Phase 4a)

Revision ID: 0036
Revises: 0035
Create Date: 2026-06-24

Group-scopable events with Going/Maybe/Can't RSVPs. The `recurrence` column
(RRULE) is reserved for slice 4c; event.id doubles as the iCalendar UID for 4d.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("all_day", sa.Boolean(), nullable=False, server_default=sa.false()),
        # Reserved for recurrence (slice 4c) — an RFC 5545 RRULE string.
        sa.Column("recurrence", sa.Text(), nullable=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_events_group", "events", ["group_id"])
    op.create_index("ix_events_starts", "events", ["starts_at"])

    op.create_table(
        "event_rsvps",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("response IN ('going', 'maybe', 'declined')", name="ck_event_rsvps_response"),
        sa.UniqueConstraint("event_id", "user_id", name="uq_event_rsvps_event_user"),
    )
    op.create_index("ix_event_rsvps_event", "event_rsvps", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_event_rsvps_event", table_name="event_rsvps")
    op.drop_table("event_rsvps")
    op.drop_index("ix_events_starts", table_name="events")
    op.drop_index("ix_events_group", table_name="events")
    op.drop_table("events")
