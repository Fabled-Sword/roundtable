"""forum: boards, threads, posts, per-user read markers

Revision ID: 0018
Revises: 0017
Create Date: 2026-06-20

Admin-curated boards → member threads → flat replies (quote-reply via self-FK).
The OP is the thread's first forum_post (is_op). Generated tsvector columns +
GIN indexes feed unified search. Also extends the polymorphic reaction/mention
CHECK whitelists with 'forum_post' (the CHECK is dropped and re-added in this same change).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_TITLE_SEARCH = "to_tsvector('english', coalesce(title, ''))"
_BODY_SEARCH = "to_tsvector('english', regexp_replace(coalesce(body_html, ''), '<[^>]+>', ' ', 'g'))"


def upgrade() -> None:
    op.create_table(
        "boards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "forum_threads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "board_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("boards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "author_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("title_search", postgresql.TSVECTOR, sa.Computed(_TITLE_SEARCH, persisted=True), nullable=True),
        sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_forum_threads_board", "forum_threads", ["board_id", "last_activity_at"])
    op.create_index("ix_forum_threads_title_search", "forum_threads", ["title_search"], postgresql_using="gin")

    op.create_table(
        "forum_posts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "thread_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("forum_threads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "author_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reply_to_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("forum_posts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_op", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("body_json", postgresql.JSONB, nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("body_search", postgresql.TSVECTOR, sa.Computed(_BODY_SEARCH, persisted=True), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_forum_posts_thread", "forum_posts", ["thread_id", "created_at"])
    op.create_index("ix_forum_posts_body_search", "forum_posts", ["body_search"], postgresql_using="gin")

    op.create_table(
        "forum_thread_reads",
        sa.Column(
            "thread_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("forum_threads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("thread_id", "user_id", name="pk_forum_thread_reads"),
    )

    # Extend the polymorphic whitelists for the new 'forum_post' target/source
    # (the CHECK is dropped and re-added in this same change).
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint(
        "ck_reactions_target_type", "reactions", "target_type IN ('post', 'comment', 'forum_post')"
    )
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint(
        "ck_mentions_source_type", "mentions", "source_type IN ('post', 'comment', 'forum_post')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint(
        "ck_mentions_source_type", "mentions", "source_type IN ('post', 'comment')"
    )
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint(
        "ck_reactions_target_type", "reactions", "target_type IN ('post', 'comment')"
    )
    op.drop_table("forum_thread_reads")
    op.drop_index("ix_forum_posts_body_search", table_name="forum_posts")
    op.drop_index("ix_forum_posts_thread", table_name="forum_posts")
    op.drop_table("forum_posts")
    op.drop_index("ix_forum_threads_title_search", table_name="forum_threads")
    op.drop_index("ix_forum_threads_board", table_name="forum_threads")
    op.drop_table("forum_threads")
    op.drop_table("boards")
