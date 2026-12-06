"""notification prefs + activity timestamps

Revision ID: 0009
Revises: 0008
Create Date: 2026-06-19

Adds the columns the email digest + push prefs need: last_seen_at (activity
marker), last_digest_at (de-dupe digests), and the two on/off prefs.
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_digest_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users",
        sa.Column("email_digest_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "users",
        sa.Column("web_push_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("users", "web_push_enabled")
    op.drop_column("users", "email_digest_enabled")
    op.drop_column("users", "last_digest_at")
    op.drop_column("users", "last_seen_at")
