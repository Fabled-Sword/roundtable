"""scheduled / expiring pins on chat messages + forum threads

Revision ID: 0023
Revises: 0022
Create Date: 2026-06-21

Pins gain an optional active window so they don't sit forever and people stop
seeing them. `pin_starts_at` (NULL = active immediately) and `pin_expires_at`
(NULL = never) bound when an existing pin (pinned_at IS NOT NULL) counts as
active. Applies to both pinnable surfaces: chat messages and forum threads.
"""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("messages", "forum_threads"):
        op.add_column(table, sa.Column("pin_starts_at", sa.DateTime(timezone=True), nullable=True))
        op.add_column(table, sa.Column("pin_expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in ("messages", "forum_threads"):
        op.drop_column(table, "pin_expires_at")
        op.drop_column(table, "pin_starts_at")
