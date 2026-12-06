"""scheduling polls: dated options + the event a poll produced

Revision ID: 0051
Revises: 0050
Create Date: 2026-08-01

The job Shared Lists was reaching for and doing badly is *coordination with an
outcome*. A list answers "who does what"; a poll answers "which one". This adds
the missing last step: the winning option becomes a real calendar event, so
deciding a date and having a date stop being two separate chores.

A poll is a SCHEDULING poll when its options carry `starts_at` — derived from
the data rather than stored as a kind/type column, so the two can never
disagree and there is no enum to widen later. The create path enforces
all-or-nothing so a half-dated poll can't exist.

`polls.event_id` records the event a poll produced: it makes promotion
idempotent (one event per poll), and lets the card link to the outcome instead
of leaving people to go find it.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL on every existing option, which is exactly right: every poll written
    # before now is a plain "which one" poll, not a scheduling one.
    op.add_column(
        "poll_options", sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Mirrors events.all_day: an all-day option is a timezone-free calendar date
    # (stored at UTC midnight), a timed one is an instant.
    op.add_column(
        "poll_options",
        sa.Column("all_day", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # SET NULL, not CASCADE: deleting the event should not delete the poll that
    # decided it. The poll simply becomes promotable again.
    op.add_column(
        "polls",
        sa.Column(
            "event_id",
            UUID(as_uuid=True),
            sa.ForeignKey("events.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("polls", "event_id")
    op.drop_column("poll_options", "all_day")
    op.drop_column("poll_options", "starts_at")
