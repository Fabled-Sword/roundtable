"""Replies live on the post: a message can belong to a promoted post's thread

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-05

    messages.thread_post_id  — set on a reply to a promoted post

The reply keeps its room, so everything that works for a message works for it;
the channel's reads leave such messages out. Existing messages are all in their
channels, so nothing is backfilled.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0109"
down_revision = "0108"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column(
            "thread_post_id",
            UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_messages_thread_post",
        "messages",
        ["thread_post_id", "created_at"],
        postgresql_where=sa.text("thread_post_id IS NOT NULL"),
    )


def downgrade() -> None:
    # A reply has no place in a channel it was never part of, so going back
    # removes the replies rather than pouring them into their rooms.
    op.execute("DELETE FROM messages WHERE thread_post_id IS NOT NULL")
    op.drop_index("ix_messages_thread_post", table_name="messages")
    op.drop_column("messages", "thread_post_id")
