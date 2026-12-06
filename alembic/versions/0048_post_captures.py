"""captures: posts.source_kind + post_captures

Revision ID: 0048
Revises: 0047
Create Date: 2026-07-31

A capture turns a lively stretch of chat into a durable, titled thread in the
stream. It is stored AS A POST (inheriting identity, tags, group scoping,
moderation, revisions, search and content_scores) with `source_kind='capture'`,
plus this side table naming the room slice it points at.

The bounds are timestamps, not message-id endpoints: the transcript is read
live from `messages`, and a soft-deleted endpoint would otherwise corrupt the
range. `ends_at` NULL means the session is still live and the capture is still
growing; it is written once when a gap first closes the session.

source_kind lands behind a CHECK whitelist in this same change.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "posts",
        sa.Column("source_kind", sa.Text(), nullable=False, server_default="authored"),
    )
    op.create_check_constraint(
        "ck_posts_source_kind", "posts", "source_kind IN ('authored', 'capture')"
    )

    op.create_table(
        "post_captures",
        sa.Column(
            "post_id",
            UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "room_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rooms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "anchor_message_id",
            UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_post_captures_room", "post_captures", ["room_id"])


def downgrade() -> None:
    op.drop_index("ix_post_captures_room", table_name="post_captures")
    op.drop_table("post_captures")
    op.drop_constraint("ck_posts_source_kind", "posts", type_="check")
    op.drop_column("posts", "source_kind")
