"""Polls attached to posts (feed-embedded)

Revision ID: 0034
Revises: 0033
Create Date: 2026-06-23

A poll hangs off a post (one-to-one), so it inherits the post's audience /
group scoping, pagination, comments, and reactions. Votes are counted; who
voted for what is not exposed.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "polls",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("post_id", UUID(as_uuid=True), sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("multiple_choice", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("closes_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("post_id", name="uq_polls_post"),
    )

    op.create_table(
        "poll_options",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("poll_id", UUID(as_uuid=True), sa.ForeignKey("polls.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_poll_options_poll", "poll_options", ["poll_id"])

    op.create_table(
        "poll_votes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("poll_id", UUID(as_uuid=True), sa.ForeignKey("polls.id", ondelete="CASCADE"), nullable=False),
        sa.Column("option_id", UUID(as_uuid=True), sa.ForeignKey("poll_options.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("option_id", "user_id", name="uq_poll_votes_option_user"),
    )
    op.create_index("ix_poll_votes_poll", "poll_votes", ["poll_id"])
    op.create_index("ix_poll_votes_poll_user", "poll_votes", ["poll_id", "user_id"])


def downgrade() -> None:
    op.drop_index("ix_poll_votes_poll_user", table_name="poll_votes")
    op.drop_index("ix_poll_votes_poll", table_name="poll_votes")
    op.drop_table("poll_votes")
    op.drop_index("ix_poll_options_poll", table_name="poll_options")
    op.drop_table("poll_options")
    op.drop_table("polls")
