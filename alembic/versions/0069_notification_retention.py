"""notification_retention_days site setting (default 90)

Revision ID: 0069
Revises: 0068
Create Date: 2026-08-10

How long READ notifications are kept before the nightly retention sweep
(roundtable/retention.py) deletes them. Unread rows are never swept — the row
is the durable copy of the notification. 0 = keep forever.
"""
from alembic import op
import sqlalchemy as sa

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column(
            "notification_retention_days",
            sa.Integer(),
            nullable=False,
            server_default="90",
        ),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "notification_retention_days")
