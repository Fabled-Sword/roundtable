"""member_stats.pinned_badge_ids — badges shown next to a member's name

Revision ID: 0028
Revises: 0027
Create Date: 2026-06-22

Members can pin up to 3 earned badges to display beside their name (empty falls
back to their 3 most-recently-earned).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "member_stats",
        sa.Column(
            "pinned_badge_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
            server_default="{}",
        ),
    )


def downgrade() -> None:
    op.drop_column("member_stats", "pinned_badge_ids")
