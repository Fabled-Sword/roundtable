"""remove forum (boards/threads/posts) + narrow polymorphic whitelists

Revision ID: 0039
Revises: 0038
Create Date: 2026-06-27

The forum surface (boards → threads → posts) is removed — to be replaced later
by a collaborative docs/wiki surface. Drop its four tables and narrow the shared
polymorphic CHECK whitelists back to their non-forum sets:
- reactions / mentions / reports / content_revisions: drop 'forum_post'
- content_scores: drop 'forum_thread'

Orphaned polymorphic side-rows (no FK to the dropped tables) are deleted first
so the narrowed CHECKs hold, along with any forum-linked notifications and the
now-dead 'manage_boards' capability grants. (the CHECK is dropped and re-added in this same change).
"""
from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Purge orphaned polymorphic rows pointing at forum content before narrowing.
    op.execute("DELETE FROM reactions WHERE target_type = 'forum_post'")
    op.execute("DELETE FROM mentions WHERE source_type = 'forum_post'")
    op.execute("DELETE FROM reports WHERE target_type = 'forum_post'")
    op.execute("DELETE FROM content_revisions WHERE target_type = 'forum_post'")
    op.execute("DELETE FROM content_scores WHERE target_type = 'forum_thread'")
    op.execute("DELETE FROM notifications WHERE source_type = 'forum_post'")
    op.execute("DELETE FROM role_capabilities WHERE capability = 'manage_boards'")

    # Narrow the whitelists (keeps 'message' from 0038).
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint(
        "ck_reactions_target_type", "reactions", "target_type IN ('post', 'comment', 'message')"
    )
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint(
        "ck_mentions_source_type", "mentions", "source_type IN ('post', 'comment', 'message')"
    )
    op.drop_constraint("ck_reports_target_type", "reports", type_="check")
    op.create_check_constraint(
        "ck_reports_target_type", "reports", "target_type IN ('post', 'comment', 'message')"
    )
    op.drop_constraint("ck_content_revisions_target_type", "content_revisions", type_="check")
    op.create_check_constraint(
        "ck_content_revisions_target_type",
        "content_revisions",
        "target_type IN ('post', 'comment', 'message')",
    )
    op.drop_constraint("ck_content_scores_target_type", "content_scores", type_="check")
    op.create_check_constraint(
        "ck_content_scores_target_type", "content_scores", "target_type IN ('post')"
    )

    # Drop the forum tables (children first; the rest cascade within the set).
    op.drop_table("forum_thread_reads")
    op.drop_table("forum_posts")
    op.drop_table("forum_threads")
    op.drop_table("boards")


def downgrade() -> None:
    # One-way removal (nothing old is kept). The boards/threads/posts
    # tables are not recreated; recover from a pre-0039 backup if ever needed.
    raise NotImplementedError("Forum removal (0039) is irreversible.")
