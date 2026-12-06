"""voice_turn_domain site setting

Revision ID: 0043
Revises: 0042
Create Date: 2026-06-29

Admin-editable TURN relay FQDN for voice (set beside the voice toggle), so the
operator configures it in the UI rather than an env var. NULL/empty = no TURN.
"""
from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("site_settings", sa.Column("voice_turn_domain", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("site_settings", "voice_turn_domain")
