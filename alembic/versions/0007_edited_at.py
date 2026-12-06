"""edited_at on posts and comments

Revision ID: 0007
Revises: 0006
Create Date: 2026-06-18

Explicit edit marker, set only on a post-grace-window edit. Decoupled from
updated_at, which bumps on any row write (including comment-bump).
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("comments", sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("comments", "edited_at")
    op.drop_column("posts", "edited_at")
