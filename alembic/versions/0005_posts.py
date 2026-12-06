"""posts

Revision ID: 0005
Revises: 0004
Create Date: 2026-06-18

Phase 1 social data model: posts + media, threaded comments, reactions,
mentions, notifications, the link-unwrap (pebbling) cache, and push
subscriptions. body_search is a STORED generated tsvector over HTML-stripped
prose; the feed index is partial on the soft-delete flag.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

# Immutable expression for the generated tsvector columns — strips HTML tags so
# the index covers visible prose, not markup. Mirrors post.BODY_SEARCH_EXPR.
_BODY_SEARCH = "to_tsvector('english', regexp_replace(coalesce(body_html, ''), '<[^>]+>', ' ', 'g'))"


def upgrade() -> None:
    # link_unwrap_cache first — post_media references it.
    op.create_table(
        "link_unwrap_cache",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("original_url", sa.Text(), nullable=False, unique=True),
        sa.Column("cleaned_url", sa.Text(), nullable=True),
        sa.Column("oembed_provider", sa.Text(), nullable=True),
        sa.Column("embed_html", sa.Text(), nullable=True),
        sa.Column("og_title", sa.Text(), nullable=True),
        sa.Column("og_description", sa.Text(), nullable=True),
        sa.Column("og_image_url", sa.Text(), nullable=True),
        sa.Column("og_site_name", sa.Text(), nullable=True),
        sa.Column("thumbnail_path", sa.Text(), nullable=True),
        sa.Column("failed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_link_cache_fetched", "link_unwrap_cache", ["fetched_at"])

    op.create_table(
        "posts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("author_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("body_json", JSONB(), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("body_search", TSVECTOR(), sa.Computed(_BODY_SEARCH, persisted=True)),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # Feed query: live posts by recency. Partial on deleted_at so soft-deleted
    # rows never enter the index; DESC matches the ORDER BY.
    op.create_index(
        "ix_posts_feed",
        "posts",
        [sa.text("last_activity_at DESC")],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_posts_body_search", "posts", ["body_search"], postgresql_using="gin")

    op.create_table(
        "post_media",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("post_id", UUID(as_uuid=True), sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("data", JSONB(), nullable=True),
        sa.Column(
            "link_cache_id",
            UUID(as_uuid=True),
            sa.ForeignKey("link_unwrap_cache.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('image', 'oembed_video', 'og_link')", name="ck_post_media_kind"),
        sa.UniqueConstraint("post_id", "ordinal", name="uq_post_media_post_ordinal"),
    )

    op.create_table(
        "comments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("post_id", UUID(as_uuid=True), sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "parent_comment_id",
            UUID(as_uuid=True),
            sa.ForeignKey("comments.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("author_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("body_json", JSONB(), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("body_search", TSVECTOR(), sa.Computed(_BODY_SEARCH, persisted=True)),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_comments_post", "comments", ["post_id", "created_at"])
    op.create_index("ix_comments_body_search", "comments", ["body_search"], postgresql_using="gin")

    op.create_table(
        "reactions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("emoji", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("target_type IN ('post', 'comment')", name="ck_reactions_target_type"),
        sa.UniqueConstraint("target_type", "target_id", "user_id", "emoji", name="uq_reactions_unique"),
    )
    op.create_index("ix_reactions_target", "reactions", ["target_type", "target_id"])

    op.create_table(
        "mentions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "mentioned_user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("source_type IN ('post', 'comment')", name="ck_mentions_source_type"),
    )
    op.create_index("ix_mentions_user", "mentions", ["mentioned_user_id"])
    op.create_index("ix_mentions_source", "mentions", ["source_type", "source_id"])

    op.create_table(
        "notifications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_id", UUID(as_uuid=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('mention', 'comment_on_post', 'reply')", name="ck_notifications_kind"),
    )
    op.create_index("ix_notifications_inbox", "notifications", ["user_id", "read_at", "created_at"])

    op.create_table(
        "push_subscriptions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=True),
        sa.Column("auth_key", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("channel IN ('webpush', 'fcm')", name="ck_push_channel"),
        sa.UniqueConstraint("user_id", "endpoint", name="uq_push_user_endpoint"),
    )
    op.create_index("ix_push_user", "push_subscriptions", ["user_id"])


def downgrade() -> None:
    op.drop_table("push_subscriptions")
    op.drop_table("notifications")
    op.drop_table("mentions")
    op.drop_table("reactions")
    op.drop_table("comments")
    op.drop_table("post_media")
    op.drop_table("posts")
    op.drop_table("link_unwrap_cache")
