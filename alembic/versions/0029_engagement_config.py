"""site_settings.engagement_config — admin-tunable engagement knobs

Revision ID: 0029
Revises: 0028
Create Date: 2026-06-22

A JSONB blob of the engagement engine's tunable constants (half-lives, weights,
level curve, …). NULL = use the code defaults; admins override via the Engagement
settings tab.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("engagement_config", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "engagement_config")
