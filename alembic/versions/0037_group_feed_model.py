"""group→feed model: per-member surfacing + community announcements

Revision ID: 0037
Revises: 0036
Create Date: 2026-06-25

Replaces the group-wide `groups.surface_in_main_feed` flag with a finer model:
- `group_members.feed_muted` — a member can hide one group's posts from their
  own main feed (default = shown).
- `posts.is_announcement` — an owner-posted broadcast that reaches the whole
  community's main feed, not just the group's members.
"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "posts",
        sa.Column("is_announcement", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "group_members",
        sa.Column("feed_muted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.drop_column("groups", "surface_in_main_feed")


def downgrade() -> None:
    op.add_column(
        "groups",
        sa.Column("surface_in_main_feed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.drop_column("group_members", "feed_muted")
    op.drop_column("posts", "is_announcement")
