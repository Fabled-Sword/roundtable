"""post tags (hashtag-style): tags + post_tags

Revision ID: 0040
Revises: 0039
Create Date: 2026-06-27

Freeform, member-minted tags on posts. `tags` holds the normalized vocabulary
(unique label) feeding autocomplete + trending; `post_tags` links posts to tags
many-to-many, its created_at driving trending-by-recency.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tags",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("label", name="uq_tags_label"),
    )
    op.create_table(
        "post_tags",
        sa.Column(
            "post_id", UUID(as_uuid=True), sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "tag_id", UUID(as_uuid=True), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_post_tags_tag", "post_tags", ["tag_id"])
    op.create_index("ix_post_tags_created", "post_tags", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_post_tags_created", table_name="post_tags")
    op.drop_index("ix_post_tags_tag", table_name="post_tags")
    op.drop_table("post_tags")
    op.drop_table("tags")
