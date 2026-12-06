"""custom emoji for reactions

Revision ID: 0019
Revises: 0018
Create Date: 2026-06-20

Admin-added reaction emoji (incl. animated, stored as animated WebP). Reactions
keep storing a plain string column; a custom emoji is the token ':shortcode:'.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "custom_emoji",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("shortcode", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("image_path", sa.Text(), nullable=False),
        sa.Column("animated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("custom_emoji")
