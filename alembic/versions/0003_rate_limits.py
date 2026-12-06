"""rate_limit_events

Revision ID: 0003
Revises: 0002
Create Date: 2026-04-30

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("bucket", sa.Text(), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rate_limit_events_bucket", "rate_limit_events", ["bucket"])
    op.create_index("ix_rate_limit_events_event_at", "rate_limit_events", ["event_at"])


def downgrade() -> None:
    op.drop_index("ix_rate_limit_events_event_at", table_name="rate_limit_events")
    op.drop_index("ix_rate_limit_events_bucket", table_name="rate_limit_events")
    op.drop_table("rate_limit_events")
