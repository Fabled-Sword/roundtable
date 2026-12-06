"""voice_enabled site setting (default off)

Revision ID: 0042
Revises: 0041
Create Date: 2026-06-29

Adds the voice_enabled toggle to site_settings — the default-off gate for the
optional voice / huddle subsystem. Off (default) = no voice UI,
no LiveKit process; the app behaves exactly as before.
"""
from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("voice_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "voice_enabled")
